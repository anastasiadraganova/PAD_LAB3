import uuid


async def test_public_listing_and_menu(client, restaurant):
    page = (await client.get("/api/restaurants", params={"cuisine": "italian"})).json()
    assert page["total"] == 1
    detail = (await client.get(f"/api/restaurants/{restaurant['restaurant']['id']}")).json()
    assert {m["name"] for m in detail["menu_items"]} == {"Pizza", "Truffle"}


async def test_admin_only_and_validation(client, tokens, admin, restaurant):
    body = {"name": "X", "city": "Y", "address": "Z"}
    assert (await client.post("/api/restaurants", json=body)).status_code == 401
    assert (await client.post("/api/restaurants", json=body, headers=tokens.headers())).status_code == 403
    bad = await client.post(f"/api/restaurants/{restaurant['restaurant']['id']}/menu", json={"name": "A", "price": "-1", "stock": 1}, headers=admin)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"


async def test_not_found(client):
    response = await client.get(f"/api/restaurants/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "restaurant_not_found"
