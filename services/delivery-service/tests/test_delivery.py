import uuid

from sqlalchemy import select

from app.events import build_event_router
from app.models import OutboxEvent
from common.testing import make_envelope


def confirmed(user_id):
    return make_envelope("order.confirmed", {"order_id": str(uuid.uuid4()), "user_id": str(user_id), "restaurant_name": "Napoli",
                                             "delivery_address": "Main 1", "prep_time_minutes": 20})


async def events_of(app):
    async with app.state.db.sessionmaker() as session:
        return [e.event_type for e in (await session.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at))).all()]


async def test_assign_pickup_deliver(app, client, tokens):
    user_id = uuid.uuid4()
    event = confirmed(user_id)
    router = build_event_router(app.state.db, app.state.settings)
    await router(event)
    await router(event)  # duplicate ignored

    headers = tokens.headers(user_id)
    tracking = (await client.get(f"/api/deliveries/order/{event.payload['order_id']}", headers=headers)).json()
    assert tracking["status"] == "ASSIGNED" and tracking["eta_minutes"] == 35

    await app.state.simulator.tick()  # -> picked up
    await app.state.simulator.tick()  # -> delivered
    tracking = (await client.get(f"/api/deliveries/order/{event.payload['order_id']}", headers=headers)).json()
    assert tracking["status"] == "DELIVERED"
    assert await events_of(app) == ["delivery.assigned", "delivery.picked_up", "delivery.completed"]


async def test_queue_when_no_free_courier(app, client, tokens):
    router = build_event_router(app.state.db, app.state.settings)
    orders = [confirmed(uuid.uuid4()) for _ in range(4)]  # 3 demo couriers
    for e in orders:
        await router(e)
    statuses = [(await client.get(f"/api/deliveries/order/{e.payload['order_id']}", headers=tokens.headers(role="admin"))).json()["status"]
                for e in orders]
    assert statuses.count("ASSIGNED") == 3 and statuses.count("WAITING_COURIER") == 1


async def test_couriers_admin_only(client, tokens):
    assert (await client.get("/api/couriers", headers=tokens.headers())).status_code == 403
    assert len((await client.get("/api/couriers", headers=tokens.headers(role="admin"))).json()) == 3
