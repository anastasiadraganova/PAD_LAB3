import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from common.app import create_base_app
from common.db import Database
from common.log import setup_logging
from common.messaging import EventBus
from common.outbox import OutboxRelay
from common.security import JWTVerifier

from .api import router
from .config import Settings
from .dispatcher import DeliverySimulator, seed_couriers
from .events import build_event_router
from .models import OutboxEvent

logger = logging.getLogger(__name__)

DESCRIPTION = """
**Delivery Service** — курьеры и доставка.

* Слушает `order.confirmed` → назначает свободного курьера (`SELECT ... FOR UPDATE SKIP LOCKED`) → `delivery.assigned`.
  Если свободных нет, заказ ждёт в очереди `WAITING_COURIER` и назначается, как только курьер освободится.
* Симуляция: через несколько секунд курьер забирает заказ (`delivery.picked_up`), потом доставляет (`delivery.completed`).
* Слушает `order.cancelled` → отменяет доставку и освобождает курьера.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.service_name, settings.log_level)

    db = Database(settings.database_url)
    bus = EventBus(settings.rabbitmq_url, settings.service_name)
    relay = OutboxRelay(db, OutboxEvent, bus, interval=settings.outbox_poll_interval)
    simulator = DeliverySimulator(db, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.seed_couriers:
            await seed_couriers(db)
        await bus.connect()
        events = build_event_router(db, settings)
        await bus.subscribe(settings.events_queue, events.routing_keys, events)
        relay.start()
        simulator.start()
        logger.info("Service started")
        yield
        await simulator.stop()
        await relay.stop()
        await bus.close()
        await db.dispose()

    app = create_base_app(
        service_name=settings.service_name,
        title="Delivery Service",
        description=DESCRIPTION,
        version=settings.service_version,
        lifespan=lifespan,
        readiness_checks={"database": db.ping, "rabbitmq": bus.ping},
    )
    app.state.settings = settings
    app.state.db = db
    app.state.bus = bus
    app.state.simulator = simulator
    app.state.verifier = JWTVerifier(settings.jwks_url)
    app.include_router(router)
    return app
