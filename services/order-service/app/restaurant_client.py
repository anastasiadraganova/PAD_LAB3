"""gRPC client for restaurant-service (kitchen) with deadline, circuit breaker and error mapping."""

import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

import grpc

from common.errors import (
    AppError,
    BadRequestError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    UpstreamError,
    UpstreamTimeoutError,
)
from common.log import request_id_ctx
from common.metrics import UPSTREAM_REQUESTS
from common.protos import restaurant_pb2, restaurant_pb2_grpc
from common.resilience import CircuitBreaker

logger = logging.getLogger(__name__)


@dataclass
class KitchenReservation:
    order_id: uuid.UUID
    restaurant_id: uuid.UUID
    restaurant_name: str
    subtotal: Decimal
    prep_time_minutes: int
    lines: list[dict] = field(default_factory=list)  # {menu_item_id, name, quantity, unit_price}


class KitchenGateway(Protocol):
    async def reserve(self, order_id: uuid.UUID, restaurant_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> KitchenReservation: ...

    async def confirm(self, order_id: uuid.UUID) -> None: ...

    async def release(self, order_id: uuid.UUID) -> None: ...

    async def close(self) -> None: ...


class KitchenGrpcClient:
    def __init__(self, target: str, timeout: float, breaker: CircuitBreaker) -> None:
        self.target = target
        self.timeout = timeout
        self.breaker = breaker
        self._channel: grpc.aio.Channel | None = None
        self._stub: restaurant_pb2_grpc.KitchenReservationStub | None = None

    def _get_stub(self) -> restaurant_pb2_grpc.KitchenReservationStub:
        # The channel is created lazily inside the running event loop.
        if self._stub is None:
            self._channel = grpc.aio.insecure_channel(self.target)
            self._stub = restaurant_pb2_grpc.KitchenReservationStub(self._channel)
        return self._stub

    async def _call(self, method_name: str, request) -> restaurant_pb2.ReservationReply:
        if not self.breaker.allow_request():
            UPSTREAM_REQUESTS.labels("restaurant-grpc", "circuit_open").inc()
            raise ServiceUnavailableError("Restaurant service is temporarily unavailable", code="circuit_open")
        try:
            reply = await getattr(self._get_stub(), method_name)(
                request, timeout=self.timeout, metadata=(("x-request-id", request_id_ctx.get()),)
            )
        except grpc.aio.AioRpcError as exc:
            raise self._map_error(method_name, exc) from exc
        self.breaker.record_success()
        UPSTREAM_REQUESTS.labels("restaurant-grpc", "ok").inc()
        return reply

    def _map_error(self, method_name: str, exc: grpc.aio.AioRpcError) -> AppError:
        code = exc.code()
        error_code = dict(exc.trailing_metadata() or ()).get("error-code")
        details = exc.details() or "Restaurant error"
        business = {
            grpc.StatusCode.NOT_FOUND: NotFoundError,
            grpc.StatusCode.FAILED_PRECONDITION: ConflictError,
            grpc.StatusCode.INVALID_ARGUMENT: BadRequestError,
        }
        if code in business:
            self.breaker.record_success()  # the service is healthy, the request was just rejected
            UPSTREAM_REQUESTS.labels("restaurant-grpc", "rejected").inc()
            return business[code](details, code=error_code)

        self.breaker.record_failure()
        logger.warning("Restaurant gRPC call failed", extra={"rpc": method_name, "grpc_status": code.name, "details": details})
        if code == grpc.StatusCode.DEADLINE_EXCEEDED:
            UPSTREAM_REQUESTS.labels("restaurant-grpc", "timeout").inc()
            return UpstreamTimeoutError("Restaurant service did not respond in time")
        if code == grpc.StatusCode.UNAVAILABLE:
            UPSTREAM_REQUESTS.labels("restaurant-grpc", "unavailable").inc()
            return ServiceUnavailableError("Restaurant service is unavailable")
        UPSTREAM_REQUESTS.labels("restaurant-grpc", "error").inc()
        return UpstreamError("Restaurant service error")

    async def reserve(self, order_id: uuid.UUID, restaurant_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> KitchenReservation:
        reply = await self._call(
            "ReserveItems",
            restaurant_pb2.ReserveItemsRequest(
                order_id=str(order_id),
                restaurant_id=str(restaurant_id),
                items=[restaurant_pb2.ItemRequest(menu_item_id=str(i), quantity=q) for i, q in items],
            ),
        )
        return KitchenReservation(
            order_id=uuid.UUID(reply.order_id),
            restaurant_id=uuid.UUID(reply.restaurant_id),
            restaurant_name=reply.restaurant_name,
            subtotal=Decimal(reply.subtotal),
            prep_time_minutes=reply.prep_time_minutes,
            lines=[
                {"menu_item_id": line.menu_item_id, "name": line.name, "quantity": line.quantity, "unit_price": line.unit_price}
                for line in reply.lines
            ],
        )

    async def confirm(self, order_id: uuid.UUID) -> None:
        await self._call("ConfirmReservation", restaurant_pb2.ReservationRef(order_id=str(order_id)))

    async def release(self, order_id: uuid.UUID) -> None:
        await self._call("ReleaseItems", restaurant_pb2.ReservationRef(order_id=str(order_id)))

    async def close(self) -> None:
        if self._channel is not None:
            await self._channel.close()
