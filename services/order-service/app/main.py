import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from common.app import create_base_app
from common.db import Database
from common.log import setup_logging
from common.messaging import EventBus
from common.outbox import OutboxRelay
from common.resilience import CircuitBreaker
from common.security import JWTVerifier

from .api import router
from .config import Settings
from .events import build_event_router
from .models import OutboxEvent
from .restaurant_client import KitchenGrpcClient

logger = logging.getLogger(__name__)

DESCRIPTION = """
**Order Service** — заказы и оркестрация процесса покупки.

1. `POST /api/orders` → gRPC `ReserveItems` в restaurant-service → заказ `PENDING_PAYMENT` + событие `order.created`.
2. payment-service списывает деньги → `payment.succeeded` / `payment.failed`.
3. order-service: `ConfirmReservation` → `CONFIRMED` + `order.confirmed`, или `ReleaseItems` → `CANCELLED` + `order.cancelled`.
4. delivery-service назначает курьера → `delivery.assigned` / `delivery.picked_up` / `delivery.completed` →
   статусы `COURIER_ASSIGNED` → `DELIVERING` → `DELIVERED`.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.service_name, settings.log_level)

    db = Database(settings.database_url)
    bus = EventBus(settings.rabbitmq_url, settings.service_name)
    kitchen = KitchenGrpcClient(
        settings.restaurant_grpc_target,
        settings.restaurant_grpc_timeout_seconds,
        CircuitBreaker("restaurant-grpc", settings.restaurant_circuit_failure_threshold, settings.restaurant_circuit_reset_seconds),
    )
    relay = OutboxRelay(db, OutboxEvent, bus, interval=settings.outbox_poll_interval)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await bus.connect()
        events = build_event_router(db, app.state.kitchen)
        await bus.subscribe(settings.events_queue, events.routing_keys, events)
        relay.start()
        logger.info("Service started")
        yield
        await relay.stop()
        await bus.close()
        await app.state.kitchen.close()
        await db.dispose()

    app = create_base_app(
        service_name=settings.service_name,
        title="Order Service",
        description=DESCRIPTION,
        version=settings.service_version,
        lifespan=lifespan,
        readiness_checks={"database": db.ping, "rabbitmq": bus.ping},
    )
    app.state.settings = settings
    app.state.db = db
    app.state.bus = bus
    app.state.kitchen = kitchen
    app.state.verifier = JWTVerifier(settings.jwks_url)
    app.include_router(router)
    return app
