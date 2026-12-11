from common.db import Database
from common.messaging import EventEnvelope, EventRouter
from common.outbox import claim_event

from .models import ProcessedEvent
from .restaurant_client import KitchenGateway
from .service import SagaHandlers

HANDLERS = {
    "payment.succeeded": "payment_succeeded",
    "payment.failed": "payment_failed",
    "delivery.assigned": "delivery_assigned",
    "delivery.picked_up": "delivery_picked_up",
    "delivery.completed": "delivery_completed",
}


def build_event_router(db: Database, kitchen: KitchenGateway) -> EventRouter:
    async def handle(event: EventEnvelope) -> None:
        async with db.sessionmaker() as session:
            if not await claim_event(session, ProcessedEvent, event):
                return
            await getattr(SagaHandlers(session, kitchen), HANDLERS[event.event_type])(event.payload)
            await session.commit()  # status change + outbox event + processed marker in ONE transaction

    router = EventRouter()
    for event_type in HANDLERS:
        router.on(event_type, handle)
    return router
