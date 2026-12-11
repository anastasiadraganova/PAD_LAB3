"""gRPC kitchen reservation API tested through a real grpc.aio server/channel."""

import uuid

import grpc
import pytest

from app.grpc_server import start_grpc_server
from common.protos import restaurant_pb2, restaurant_pb2_grpc


@pytest.fixture
async def stub(app):
    server, port = await start_grpc_server(app.state.db, "127.0.0.1:0")
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    yield restaurant_pb2_grpc.KitchenReservationStub(channel)
    await channel.close()
    await server.stop(grace=None)


def reserve(stub, data, items, order_id=None):
    return stub.ReserveItems(restaurant_pb2.ReserveItemsRequest(
        order_id=order_id or str(uuid.uuid4()),
        restaurant_id=data["restaurant"]["id"],
        items=[restaurant_pb2.ItemRequest(menu_item_id=data[k]["id"], quantity=q) for k, q in items],
    ))


async def stock(client, data, key):
    menu = (await client.get(f"/api/restaurants/{data['restaurant']['id']}")).json()["menu_items"]
    return next(m["stock"] for m in menu if m["id"] == data[key]["id"])


async def test_reserve_confirm_release(stub, client, restaurant):
    order_id = str(uuid.uuid4())
    reply = await reserve(stub, restaurant, [("pizza", 3)], order_id)
    assert reply.subtotal == "300.00" and reply.restaurant_name == "Napoli"
    assert await stock(client, restaurant, "pizza") == 7

    await reserve(stub, restaurant, [("pizza", 3)], order_id)  # idempotent
    assert await stock(client, restaurant, "pizza") == 7

    assert (await stub.ConfirmReservation(restaurant_pb2.ReservationRef(order_id=order_id))).status == "confirmed"
    await stub.ReleaseItems(restaurant_pb2.ReservationRef(order_id=order_id))
    assert await stock(client, restaurant, "pizza") == 10


async def test_all_or_nothing(stub, client, restaurant):
    with pytest.raises(grpc.aio.AioRpcError) as exc:
        await reserve(stub, restaurant, [("pizza", 2), ("truffle", 2)])
    assert exc.value.code() == grpc.StatusCode.FAILED_PRECONDITION
    assert dict(exc.value.trailing_metadata())["error-code"] == "out_of_stock"
    assert await stock(client, restaurant, "pizza") == 10  # pizza was rolled back too
