import uuid

from conftest import wait_for


def create_menu_item(api, admin, *, price):
    restaurant = api.post(
        "/api/restaurants",
        headers=admin,
        json={"name": "E2E Kitchen", "city": "Chisinau", "address": "Test 1", "prep_time_minutes": 20},
    )
    assert restaurant.status_code == 201, restaurant.text
    restaurant_id = restaurant.json()["id"]
    item = api.post(
        f"/api/restaurants/{restaurant_id}/menu",
        headers=admin,
        json={"name": "Test pizza", "price": price, "stock": 5},
    )
    assert item.status_code == 201, item.text
    return restaurant_id, item.json()["id"]


def place_order(api, admin, user, price):
    headers, _ = user
    restaurant_id, item_id = create_menu_item(api, admin, price=price)
    body = {
        "restaurant_id": restaurant_id,
        "delivery_address": "Test Street 12",
        "items": [{"menu_item_id": item_id, "quantity": 2}],
    }
    retry_headers = {**headers, "Idempotency-Key": uuid.uuid4().hex}
    first = api.post("/api/orders", json=body, headers=retry_headers)
    assert first.status_code == 201, first.text
    return first.json(), item_id, body, retry_headers


def stock(api, item_id):
    response = api.get(f"/api/menu-items/{item_id}")
    assert response.status_code == 200, response.text
    return response.json()["stock"]


def get_order(api, headers, order_id):
    response = api.get(f"/api/orders/{order_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_order_reaches_delivery(api, admin, user):
    headers, account = user
    assert api.get("/openapi/delivery.json").json()["info"]["title"] == "Delivery Service"
    assert api.get("/api/couriers", headers=headers).status_code == 403
    order, item_id, body, retry_headers = place_order(api, admin, user, "120.00")
    order_id = order["id"]
    assert order["status"] == "PENDING_PAYMENT"
    assert order["total"] == "270.00"

    replay = api.post("/api/orders", json=body, headers=retry_headers)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == order_id
    assert stock(api, item_id) == 3

    delivered = wait_for(
        lambda: (order := get_order(api, headers, order_id))["status"] == "DELIVERED" and order,
        timeout=75,
    )
    payment = api.get(f"/api/payments/order/{order_id}", headers=headers).json()
    delivery = api.get(f"/api/deliveries/order/{order_id}", headers=headers).json()
    assert payment["status"] == "SUCCEEDED"
    assert delivery["status"] == "DELIVERED"
    assert delivery["courier_name"] == delivered["courier_name"]
    wait_for(
        lambda: any(
            notice["event_type"] == "delivery.completed"
            for notice in api.get("/api/notifications", headers=headers).json()["items"]
        )
    )

    dashboard = api.get("/api/dashboard", headers=headers).json()
    assert dashboard["degraded"] == []
    assert dashboard["profile"]["user_id"] == account["id"]
    assert dashboard["recent_orders"][0]["id"] == order_id


def test_payment_decline_restores_stock(api, admin, user):
    headers, _ = user
    order, item_id, _, _ = place_order(api, admin, user, "1800.00")
    cancelled = wait_for(
        lambda: (current := get_order(api, headers, order["id"]))["status"] == "CANCELLED" and current,
    )
    assert cancelled["cancel_reason"].startswith("payment_failed")
    assert wait_for(lambda: stock(api, item_id) == 5)
    assert api.get(f"/api/deliveries/order/{order['id']}", headers=headers).status_code == 404
