"""gRPC server: internal kitchen reservation API consumed by order-service."""

import functools
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import grpc

from common.db import Database
from common.errors import AppError, BadRequestError
from common.log import request_id_ctx
from common.protos import restaurant_pb2, restaurant_pb2_grpc

from .service import KitchenService, ReservationInfo

logger = logging.getLogger(__name__)

_STATUS_BY_HTTP = {
    400: grpc.StatusCode.INVALID_ARGUMENT,
    404: grpc.StatusCode.NOT_FOUND,
    409: grpc.StatusCode.FAILED_PRECONDITION,
}


def to_reply(info: ReservationInfo) -> restaurant_pb2.ReservationReply:
    return restaurant_pb2.ReservationReply(
        order_id=str(info.order_id),
        restaurant_id=str(info.restaurant_id),
        restaurant_name=info.restaurant_name,
        lines=[
            restaurant_pb2.ReservedLine(
                menu_item_id=str(line.menu_item_id), name=line.name, quantity=line.quantity, unit_price=f"{line.unit_price:.2f}"
            )
            for line in info.lines
        ],
        subtotal=f"{info.subtotal:.2f}",
        status=info.status,
        prep_time_minutes=info.prep_time_minutes,
    )


def parse_uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise BadRequestError(f"{field} must be a UUID", code="invalid_argument") from exc


def grpc_endpoint(func: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Sets request-id from metadata, logs the call and maps AppError -> gRPC status (+ `error-code` trailer)."""

    @functools.wraps(func)
    async def wrapper(self: "KitchenServicer", request: Any, context: grpc.aio.ServicerContext) -> Any:
        metadata = dict(context.invocation_metadata() or ())
        token = request_id_ctx.set(str(metadata.get("x-request-id") or uuid.uuid4().hex))
        try:
            reply = await func(self, request, context)
            logger.info("gRPC %s ok", func.__name__, extra={"rpc": func.__name__, "order_id": request.order_id})
            return reply
        except AppError as exc:
            logger.info("gRPC %s rejected: %s", func.__name__, exc.message, extra={"rpc": func.__name__, "error_code": exc.code})
            context.set_trailing_metadata((("error-code", exc.code),))
            await context.abort(_STATUS_BY_HTTP.get(exc.status_code, grpc.StatusCode.INTERNAL), exc.message)
        except Exception:
            logger.exception("gRPC %s failed", func.__name__)
            await context.abort(grpc.StatusCode.INTERNAL, "Internal error")
        finally:
            request_id_ctx.reset(token)

    return wrapper


class KitchenServicer(restaurant_pb2_grpc.KitchenReservationServicer):
    def __init__(self, db: Database) -> None:
        self.db = db

    @grpc_endpoint
    async def ReserveItems(self, request, context):  # noqa: N802 - gRPC naming
        order_id = parse_uuid(request.order_id, "order_id")
        restaurant_id = parse_uuid(request.restaurant_id, "restaurant_id")
        items = [(parse_uuid(i.menu_item_id, "menu_item_id"), i.quantity) for i in request.items]
        async with self.db.sessionmaker() as session:
            return to_reply(await KitchenService(session).reserve(order_id, restaurant_id, items))

    @grpc_endpoint
    async def ConfirmReservation(self, request, context):  # noqa: N802
        async with self.db.sessionmaker() as session:
            return to_reply(await KitchenService(session).confirm(parse_uuid(request.order_id, "order_id")))

    @grpc_endpoint
    async def ReleaseItems(self, request, context):  # noqa: N802
        order_id = parse_uuid(request.order_id, "order_id")
        async with self.db.sessionmaker() as session:
            info = await KitchenService(session).release(order_id)
        if info is None:  # nothing was reserved -> nothing to release (idempotent success)
            return restaurant_pb2.ReservationReply(order_id=str(order_id), status="released")
        return to_reply(info)


async def start_grpc_server(db: Database, address: str) -> tuple[grpc.aio.Server, int]:
    server = grpc.aio.server()
    restaurant_pb2_grpc.add_KitchenReservationServicer_to_server(KitchenServicer(db), server)
    port = server.add_insecure_port(address)
    await server.start()
    logger.info("gRPC server started", extra={"address": address, "port": port})
    return server, port
