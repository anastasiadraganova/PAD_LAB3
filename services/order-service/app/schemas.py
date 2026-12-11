import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OrderItemIn(BaseModel):
    menu_item_id: uuid.UUID
    quantity: int = Field(ge=1, le=20)


class OrderCreate(BaseModel):
    restaurant_id: uuid.UUID
    items: list[OrderItemIn] = Field(min_length=1, max_length=30)
    delivery_address: str = Field(min_length=5, max_length=300, examples=["str. Stefan cel Mare 1, ap. 5"])


class OrderLine(BaseModel):
    menu_item_id: uuid.UUID
    name: str
    quantity: int
    unit_price: Decimal


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: uuid.UUID
    restaurant_name: str
    delivery_address: str
    items: list[OrderLine]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    currency: str
    status: str = Field(description="PENDING_PAYMENT -> CONFIRMED -> COURIER_ASSIGNED -> DELIVERING -> DELIVERED | CANCELLED")
    cancel_reason: str | None
    payment_id: uuid.UUID | None
    courier_name: str | None
    eta_minutes: int | None
    created_at: datetime
    updated_at: datetime
