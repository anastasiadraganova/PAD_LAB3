import contextlib
import logging
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from common.db import utcnow
from common.errors import ConflictError, NotFoundError
from common.outbox import add_outbox_event
from common.security import Principal

from .config import Settings
from .models import (
    CANCELLABLE,
    CANCELLED,
    CONFIRMED,
    COURIER_ASSIGNED,
    DELIVERED,
    DELIVERING,
    PENDING_PAYMENT,
    Order,
    OutboxEvent,
)
from .restaurant_client import KitchenGateway
from .schemas import OrderCreate

logger = logging.getLogger(__name__)


def order_event(order: Order, **extra: object) -> dict:
    return {
        "order_id": str(order.id),
        "user_id": str(order.user_id),
        "user_email": order.user_email,
        "restaurant_id": str(order.restaurant_id),
        "restaurant_name": order.restaurant_name,
        "delivery_address": order.delivery_address,
        "items_count": sum(int(i["quantity"]) for i in order.items),
        "amount": f"{order.total:.2f}",
        "currency": order.currency,
        "prep_time_minutes": order.prep_time_minutes,
        "status": order.status,
        **extra,
    }


class OrderService:
    def __init__(self, session: AsyncSession, kitchen: KitchenGateway, settings: Settings) -> None:
        self.session = session
        self.kitchen = kitchen
        self.settings = settings

    async def _by_idempotency_key(self, user_id: uuid.UUID, key: str) -> Order | None:
        return await self.session.scalar(select(Order).where(Order.user_id == user_id, Order.idempotency_key == key))

    async def create(self, user: Principal, data: OrderCreate, idempotency_key: str | None) -> tuple[Order, bool]:
        """Saga step 1: reserve portions in the kitchen (gRPC) -> PENDING_PAYMENT + order.created."""
        if idempotency_key:
            existing = await self._by_idempotency_key(user.user_id, idempotency_key)
            if existing is not None:
                return existing, False

        order_id = uuid.uuid4()
        reservation = await self.kitchen.reserve(order_id, data.restaurant_id, [(i.menu_item_id, i.quantity) for i in data.items])

        fee = Decimal("0.00") if reservation.subtotal >= self.settings.free_delivery_from else self.settings.delivery_fee
        order = Order(
            id=order_id,
            user_id=user.user_id,
            user_email=user.email,
            restaurant_id=reservation.restaurant_id,
            restaurant_name=reservation.restaurant_name,
            delivery_address=data.delivery_address.strip(),
            items=reservation.lines,
            subtotal=reservation.subtotal,
            delivery_fee=fee,
            total=reservation.subtotal + fee,
            currency=self.settings.currency,
            prep_time_minutes=reservation.prep_time_minutes,
            status=PENDING_PAYMENT,
            idempotency_key=idempotency_key,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.session.add(order)
        add_outbox_event(self.session, OutboxEvent, "order.created", order_event(order))
        try:
            await self.session.commit()
        except Exception as exc:
            await self.session.rollback()
            with contextlib.suppress(Exception):  # compensation: do not keep portions for an order that was never stored
                await self.kitchen.release(order_id)
            if isinstance(exc, IntegrityError) and idempotency_key:
                existing = await self._by_idempotency_key(user.user_id, idempotency_key)
                if existing is not None:
                    return existing, False
            raise
        logger.info("Order created", extra={"order_id": str(order.id), "amount": str(order.total)})
        return order, True

    async def get_for_user(self, order_id: uuid.UUID, user: Principal) -> Order:
        order = await self.session.get(Order, order_id)
        if order is None or (order.user_id != user.user_id and not user.is_admin):
            raise NotFoundError("Order not found")
        return order

    async def list(self, user: Principal, *, status: str | None, limit: int, offset: int) -> tuple[list[Order], int]:
        query = select(Order)
        if not user.is_admin:
            query = query.where(Order.user_id == user.user_id)
        if status:
            query = query.where(Order.status == status)
        total = await self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = await self.session.scalars(query.order_by(Order.created_at.desc()).limit(limit).offset(offset))
        return list(rows.all()), total

    async def cancel(self, order_id: uuid.UUID, user: Principal) -> Order:
        order = await self.get_for_user(order_id, user)
        if order.status not in CANCELLABLE:
            raise ConflictError(f"Order in status {order.status} can not be cancelled", code="not_cancellable")
        await self.kitchen.release(order.id)
        order.status = CANCELLED
        order.cancel_reason = "cancelled_by_user"
        order.updated_at = utcnow()
        add_outbox_event(self.session, OutboxEvent, "order.cancelled", order_event(order, reason="cancelled_by_user"))
        await self.session.commit()
        logger.info("Order cancelled by user", extra={"order_id": str(order.id)})
        return order


class SagaHandlers:
    """Reactions to payment and delivery events (choreography saga)."""

    def __init__(self, session: AsyncSession, kitchen: KitchenGateway) -> None:
        self.session = session
        self.kitchen = kitchen

    async def _order(self, payload: dict) -> Order | None:
        order = await self.session.get(Order, uuid.UUID(payload["order_id"]))
        if order is None:
            logger.error("Event for unknown order", extra={"order_id": payload.get("order_id")})
        return order

    async def payment_succeeded(self, payload: dict) -> None:
        order = await self._order(payload)
        if order is None or order.status != PENDING_PAYMENT:
            return  # e.g. cancelled before payment arrived: payment-service refunds on order.cancelled
        await self.kitchen.confirm(order.id)
        order.status = CONFIRMED
        order.payment_id = uuid.UUID(payload["payment_id"])
        order.updated_at = utcnow()
        add_outbox_event(self.session, OutboxEvent, "order.confirmed", order_event(order, payment_id=payload["payment_id"]))
        logger.info("Order confirmed, kitchen is cooking", extra={"order_id": str(order.id)})

    async def payment_failed(self, payload: dict) -> None:
        order = await self._order(payload)
        if order is None or order.status != PENDING_PAYMENT:
            return
        await self.kitchen.release(order.id)  # compensation: portions back to stock
        reason = f"payment_failed: {payload.get('reason', 'unknown')}"
        order.status = CANCELLED
        order.cancel_reason = reason[:200]
        order.updated_at = utcnow()
        add_outbox_event(self.session, OutboxEvent, "order.cancelled", order_event(order, reason=reason))
        logger.info("Order cancelled after failed payment", extra={"order_id": str(order.id)})

    async def delivery_assigned(self, payload: dict) -> None:
        order = await self._order(payload)
        if order is None or order.status != CONFIRMED:
            return
        order.status = COURIER_ASSIGNED
        order.courier_name = payload.get("courier_name")
        order.eta_minutes = payload.get("eta_minutes")
        order.updated_at = utcnow()

    async def delivery_picked_up(self, payload: dict) -> None:
        order = await self._order(payload)
        if order is None or order.status not in {CONFIRMED, COURIER_ASSIGNED}:
            return
        order.status = DELIVERING
        order.courier_name = payload.get("courier_name") or order.courier_name
        order.updated_at = utcnow()

    async def delivery_completed(self, payload: dict) -> None:
        order = await self._order(payload)
        if order is None or order.status in {DELIVERED, CANCELLED}:
            return
        order.status = DELIVERED
        order.updated_at = utcnow()
        logger.info("Order delivered", extra={"order_id": str(order.id)})
