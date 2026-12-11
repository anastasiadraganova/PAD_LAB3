"""Courier dispatching and the delivery simulation (assign -> pick up -> deliver)."""

import asyncio
import contextlib
import logging
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.db import Database, utcnow
from common.outbox import add_outbox_event

from .config import Settings
from .models import (
    ASSIGNED,
    AVAILABLE,
    BUSY,
    CANCELLED,
    DELIVERED,
    PICKED_UP,
    WAITING_COURIER,
    Courier,
    Delivery,
    OutboxEvent,
)

logger = logging.getLogger(__name__)

DEMO_COURIERS = [
    ("Ion Rusu", "+37369000001", "scooter"),
    ("Maria Ceban", "+37369000002", "bike"),
    ("Andrei Popa", "+37369000003", "car"),
]


def delivery_event(d: Delivery, **extra: object) -> dict:
    return {
        "delivery_id": str(d.id),
        "order_id": str(d.order_id),
        "user_id": str(d.user_id),
        "restaurant_name": d.restaurant_name,
        "address": d.address,
        "courier_name": d.courier_name,
        "eta_minutes": d.eta_minutes,
        "status": d.status,
        **extra,
    }


async def try_assign(session: AsyncSession, delivery: Delivery) -> bool:
    """Takes the first free courier (row lock, SKIP LOCKED so parallel dispatchers never grab the same courier)."""
    courier = await session.scalar(
        select(Courier).where(Courier.status == AVAILABLE).order_by(Courier.completed_deliveries, Courier.name)
        .limit(1).with_for_update(skip_locked=True)
    )
    if courier is None:
        return False
    courier.status = BUSY
    delivery.courier_id = courier.id
    delivery.courier_name = courier.name
    delivery.status = ASSIGNED
    delivery.assigned_at = utcnow()
    delivery.updated_at = utcnow()
    add_outbox_event(session, OutboxEvent, "delivery.assigned", delivery_event(delivery))
    logger.info("Courier assigned", extra={"order_id": str(delivery.order_id), "courier": courier.name})
    return True


async def release_courier(session: AsyncSession, delivery: Delivery, completed: bool) -> None:
    if delivery.courier_id is None:
        return
    courier = await session.get(Courier, delivery.courier_id)
    if courier is not None:
        courier.status = AVAILABLE
        if completed:
            courier.completed_deliveries += 1


class DeliverySimulator:
    """Background loop that moves deliveries forward in time, like a real courier app would report."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self._task: asyncio.Task | None = None

    async def tick(self) -> None:
        now = utcnow()
        async with self.db.sessionmaker() as session, session.begin():
            waiting = (await session.scalars(
                select(Delivery).where(Delivery.status == WAITING_COURIER).order_by(Delivery.created_at)
                .limit(20).with_for_update(skip_locked=True)
            )).all()
            for delivery in waiting:
                if not await try_assign(session, delivery):
                    break

            to_pick = (await session.scalars(
                select(Delivery).where(
                    Delivery.status == ASSIGNED,
                    Delivery.assigned_at <= now - timedelta(seconds=self.settings.pickup_after_seconds),
                ).with_for_update(skip_locked=True)
            )).all()
            for delivery in to_pick:
                delivery.status = PICKED_UP
                delivery.picked_up_at = now
                delivery.updated_at = now
                add_outbox_event(session, OutboxEvent, "delivery.picked_up", delivery_event(delivery))
                logger.info("Order picked up", extra={"order_id": str(delivery.order_id)})

            to_deliver = (await session.scalars(
                select(Delivery).where(
                    Delivery.status == PICKED_UP,
                    Delivery.picked_up_at <= now - timedelta(seconds=self.settings.deliver_after_seconds),
                ).with_for_update(skip_locked=True)
            )).all()
            for delivery in to_deliver:
                delivery.status = DELIVERED
                delivery.delivered_at = now
                delivery.updated_at = now
                await release_courier(session, delivery, completed=True)
                add_outbox_event(session, OutboxEvent, "delivery.completed", delivery_event(delivery))
                logger.info("Order delivered", extra={"order_id": str(delivery.order_id)})

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Delivery simulation tick failed", extra={"error": repr(exc)})
            await asyncio.sleep(self.settings.simulation_tick_seconds)

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="delivery-simulator")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task


async def on_order_confirmed(session: AsyncSession, payload: dict, settings: Settings) -> None:
    order_id = uuid.UUID(payload["order_id"])
    if await session.scalar(select(Delivery.id).where(Delivery.order_id == order_id)):
        return
    delivery = Delivery(
        id=uuid.uuid4(),
        order_id=order_id,
        user_id=uuid.UUID(payload["user_id"]),
        restaurant_name=payload.get("restaurant_name", ""),
        address=payload.get("delivery_address", ""),
        status=WAITING_COURIER,
        eta_minutes=int(payload.get("prep_time_minutes", 25)) + settings.travel_minutes,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(delivery)
    await session.flush()
    if not await try_assign(session, delivery):
        logger.info("No free courier, order waits in the queue", extra={"order_id": str(order_id)})


async def on_order_cancelled(session: AsyncSession, payload: dict) -> None:
    delivery = await session.scalar(select(Delivery).where(Delivery.order_id == uuid.UUID(payload["order_id"])))
    if delivery is None or delivery.status in {DELIVERED, CANCELLED}:
        return
    await release_courier(session, delivery, completed=False)
    delivery.status = CANCELLED
    delivery.updated_at = utcnow()
    logger.info("Delivery cancelled", extra={"order_id": str(delivery.order_id)})


async def seed_couriers(db: Database) -> None:
    async with db.sessionmaker() as session:
        if await session.scalar(select(func.count()).select_from(Courier)):
            return
        session.add_all(Courier(id=uuid.uuid4(), name=n, phone=p, vehicle=v, status=AVAILABLE, completed_deliveries=0)
                        for n, p, v in DEMO_COURIERS)
        await session.commit()
        logger.info("Demo couriers seeded")
