import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app
from app.models import Base
from common.testing import TokenFactory


@pytest.fixture
def tokens() -> TokenFactory:
    return TokenFactory()


@pytest.fixture
async def app(tmp_path, tokens):
    settings = Settings(database_url=f"sqlite+aiosqlite:///{(tmp_path / 'restaurant.db').as_posix()}", seed_demo_data=False)
    application = create_app(settings)
    await application.state.db.create_all(Base.metadata)
    application.state.verifier = tokens.verifier()
    yield application
    await application.state.db.dispose()


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def admin(tokens):
    return tokens.headers(uuid.uuid4(), role="admin")


@pytest.fixture
async def restaurant(client, admin):
    """Restaurant with two dishes: Pizza (stock 10) and Truffle (stock 1)."""
    r = (await client.post("/api/restaurants", json={"name": "Napoli", "cuisine": "italian", "city": "Chisinau", "address": "Main 1"},
                           headers=admin)).json()
    pizza = (await client.post(f"/api/restaurants/{r['id']}/menu", json={"name": "Pizza", "category": "pizza", "price": "100.00", "stock": 10},
                               headers=admin)).json()
    truffle = (await client.post(f"/api/restaurants/{r['id']}/menu", json={"name": "Truffle", "price": "300.00", "stock": 1},
                                 headers=admin)).json()
    return {"restaurant": r, "pizza": pizza, "truffle": truffle}
