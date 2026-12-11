import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, Numeric, String, UniqueConstraint, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from common.db import utcnow
from common.outbox import OutboxMixin, ProcessedEventMixin

PENDING_PAYMENT = "PENDING_PAYMENT"
CONFIRMED = "CONFIRMED"              # paid, kitchen is cooking
COURIER_ASSIGNED = "COURIER_ASSIGNED"
DELIVERING = "DELIVERING"            # courier picked the order up
DELIVERED = "DELIVERED"
CANCELLED = "CANCELLED"

CANCELLABLE = {PENDING_PAYMENT, CONFIRMED}


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_orders_user_idempotency_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    restaurant_name: Mapped[str] = mapped_column(String(200))
    delivery_address: Mapped[str] = mapped_column(String(300))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # snapshot: name, quantity, unit_price
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    prep_time_minutes: Mapped[int] = mapped_column(Integer, default=25)
    status: Mapped[str] = mapped_column(String(20), default=PENDING_PAYMENT, index=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    courier_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    eta_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OutboxEvent(OutboxMixin, Base):
    pass


class ProcessedEvent(ProcessedEventMixin, Base):
    pass
