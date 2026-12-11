import uuid

from conftest import PIZZA, RESTAURANT, SOLD_OUT

from app.events import build_event_router
from common.testing import make_envelope

ADDRESS = "str. Stefan cel Mare 1"


async def place(client, headers, item=PIZZA, qty=2, **extra):
    body = {"restaurant_id": str(RESTAURANT), "items": [{"menu_item_id": str(item), "quantity": qty}], "delivery_address": ADDRESS}
    return await client.post("/api/orders", json=body, headers={**headers, **extra})


async def test_full_saga(app, client, tokens, kitchen, outbox):
    headers = tokens.headers(uuid.uuid4())
    order = (await place(client, headers)).json()
    assert order["status"] == "PENDING_PAYMENT"
    assert order["total"] == "230.00"  # 200 + 30 delivery fee

    router = build_event_router(app.state.db, kitchen)
    oid = order["id"]
    await router(make_envelope("payment.succeeded", {"order_id": oid, "payment_id": str(uuid.uuid4())}))
    await router(make_envelope("delivery.assigned", {"order_id": oid, "courier_name": "Ion", "eta_minutes": 35}))
    await router(make_envelope("delivery.picked_up", {"order_id": oid}))
    await router(make_envelope("delivery.completed", {"order_id": oid}))

    final = (await client.get(f"/api/orders/{oid}", headers=headers)).json()
    assert final["status"] == "DELIVERED" and final["courier_name"] == "Ion"
    assert await outbox() == ["order.created", "order.confirmed"]


async def test_payment_failed_releases_portions(app, client, tokens, kitchen):
    headers = tokens.headers(uuid.uuid4())
    order = (await place(client, headers)).json()
    await build_event_router(app.state.db, kitchen)(make_envelope("payment.failed", {"order_id": order["id"], "reason": "insufficient_funds"}))
    final = (await client.get(f"/api/orders/{order['id']}", headers=headers)).json()
    assert final["status"] == "CANCELLED"
    assert uuid.UUID(order["id"]) in kitchen.released


async def test_errors(client, tokens):
    assert (await client.get("/api/orders")).status_code == 401
    out = await place(client, tokens.headers(), item=SOLD_OUT)
    assert out.status_code == 409 and out.json()["error"]["code"] == "out_of_stock"
    bad = await client.post("/api/orders", json={"restaurant_id": str(RESTAURANT), "items": [], "delivery_address": "x"},
                            headers=tokens.headers())
    assert bad.status_code == 422


async def test_idempotency_and_ownership(client, tokens):
    alice = tokens.headers(uuid.uuid4())
    first = await place(client, alice, **{"Idempotency-Key": "k1"})
    second = await place(client, alice, **{"Idempotency-Key": "k1"})
    assert (first.status_code, second.status_code) == (201, 200)
    assert (await client.get(f"/api/orders/{first.json()['id']}", headers=tokens.headers())).status_code == 404
