import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.db import get_session
from common.errors import AUTH_RESPONSES, ErrorResponse, NotFoundError
from common.schemas import Page, Pagination
from common.security import Principal, get_current_user, require_admin

from .models import Courier, Delivery

router = APIRouter(tags=["delivery"])

NOT_FOUND = {404: {"model": ErrorResponse}}


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    user_id: uuid.UUID
    restaurant_name: str
    address: str
    courier_name: str | None
    status: str
    eta_minutes: int
    assigned_at: datetime | None
    picked_up_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime


class CourierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str
    vehicle: str
    status: str
    completed_deliveries: int


@router.get("/api/deliveries", response_model=Page[DeliveryOut], summary="My deliveries (admin: all)", responses=AUTH_RESPONSES)
async def list_deliveries(
    page: Pagination = Depends(), user: Principal = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> Page[DeliveryOut]:
    query = select(Delivery)
    if not user.is_admin:
        query = query.where(Delivery.user_id == user.user_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(query.order_by(Delivery.created_at.desc()).limit(page.limit).offset(page.offset))
    return Page(items=[DeliveryOut.model_validate(d) for d in rows], total=total, limit=page.limit, offset=page.offset)


@router.get("/api/deliveries/order/{order_id}", response_model=DeliveryOut, summary="Delivery tracking for an order",
            responses={**AUTH_RESPONSES, **NOT_FOUND})
async def delivery_for_order(
    order_id: uuid.UUID, user: Principal = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    delivery = await session.scalar(select(Delivery).where(Delivery.order_id == order_id))
    if delivery is None or (delivery.user_id != user.user_id and not user.is_admin):
        raise NotFoundError("Delivery not found (the order may not be paid yet)")
    return delivery


@router.get("/api/couriers", response_model=list[CourierOut], summary="Couriers and their state (admin)", responses=AUTH_RESPONSES)
async def list_couriers(_: Principal = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(Courier).order_by(Courier.name))).all())
