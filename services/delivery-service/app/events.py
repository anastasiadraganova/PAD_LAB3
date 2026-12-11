from common.db import Database
from common.messaging import EventEnvelope, EventRouter
from common.outbox import claim_event

from .config import Settings
from .dispatcher import on_order_cancelled, on_order_confirmed
from .models import ProcessedEvent


def build_event_router(db: Database, settings: Settings) -> EventRouter:
    async def confirmed(event: EventEnvelope) -> None:
        async with db.sessionmaker() as session:
            if await claim_event(session, ProcessedEvent, event):
                await on_order_confirmed(session, event.payload, settings)
                await session.commit()

    async def cancelled(event: EventEnvelope) -> None:
        async with db.sessionmaker() as session:
            if await claim_event(session, ProcessedEvent, event):
                await on_order_cancelled(session, event.payload)
                await session.commit()

    router = EventRouter()
    router.on("order.confirmed", confirmed)
    router.on("order.cancelled", cancelled)
    return router
