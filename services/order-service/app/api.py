import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from common.db import get_session
from common.errors import AUTH_RESPONSES, ErrorResponse
from common.schemas import Page, Pagination
from common.security import Principal, get_current_user

from .schemas import OrderCreate, OrderOut
from .service import OrderService

router = APIRouter(prefix="/api/orders", tags=["orders"])

NOT_FOUND = {404: {"model": ErrorResponse}}
Status = Literal["PENDING_PAYMENT", "CONFIRMED", "COURIER_ASSIGNED", "DELIVERING", "DELIVERED", "CANCELLED"]


def get_service(request: Request, session: AsyncSession = Depends(get_session)) -> OrderService:
    return OrderService(session, request.app.state.kitchen, request.app.state.settings)


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order",
    description=(
        "Reserves portions in restaurant-service (gRPC) and creates an order in status `PENDING_PAYMENT`. "
        "Payment and delivery happen asynchronously (RabbitMQ saga); poll `GET /api/orders/{id}`.\n\n"
        "Send an `Idempotency-Key` header to make retries safe: the same key returns the same order (200)."
    ),
    responses={
        **AUTH_RESPONSES,
        200: {"model": OrderOut, "description": "Idempotent replay"},
        404: {"model": ErrorResponse, "description": "Restaurant or dish not found"},
        409: {"model": ErrorResponse, "description": "Out of stock / restaurant closed"},
        503: {"model": ErrorResponse, "description": "Restaurant service unavailable"},
    },
)
async def create_order(
    data: OrderCreate,
    response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key", max_length=100),
    user: Principal = Depends(get_current_user),
    service: OrderService = Depends(get_service),
):
    order, created = await service.create(user, data, idempotency_key)
    if not created:
        response.status_code = status.HTTP_200_OK
    return order


@router.get("", response_model=Page[OrderOut], summary="My orders (admin: all)", responses=AUTH_RESPONSES)
async def list_orders(
    status_filter: Status | None = Query(None, alias="status"),
    page: Pagination = Depends(),
    user: Principal = Depends(get_current_user),
    service: OrderService = Depends(get_service),
) -> Page[OrderOut]:
    items, total = await service.list(user, status=status_filter, limit=page.limit, offset=page.offset)
    return Page(items=[OrderOut.model_validate(o) for o in items], total=total, limit=page.limit, offset=page.offset)


@router.get("/{order_id}", response_model=OrderOut, summary="Order details and status", responses={**AUTH_RESPONSES, **NOT_FOUND})
async def get_order(order_id: uuid.UUID, user: Principal = Depends(get_current_user), service: OrderService = Depends(get_service)):
    return await service.get_for_user(order_id, user)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    summary="Cancel order before a courier is assigned (portions released, payment refunded)",
    responses={**AUTH_RESPONSES, **NOT_FOUND, 409: {"model": ErrorResponse}},
)
async def cancel_order(order_id: uuid.UUID, user: Principal = Depends(get_current_user), service: OrderService = Depends(get_service)):
    return await service.cancel(order_id, user)
