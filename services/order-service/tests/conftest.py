import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import Base, OutboxEvent
from app.restaurant_client import KitchenReservation
from common.errors import ConflictError
from common.testing import InMemoryBus, TokenFactory

RESTAURANT = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
PIZZA = uuid.UUID("00000000-0000-0000-0000-0000000000b1")
SOLD_OUT = uuid.UUID("00000000-0000-0000-0000-0000000000b2")


class FakeKitchen:
    def __init__(self) -> None:
        self.reserved: set[uuid.UUID] = set()
        self.confirmed: set[uuid.UUID] = set()
        self.released: set[uuid.UUID] = set()

    async def reserve(self, order_id, restaurant_id, items):
        if any(i == SOLD_OUT for i, _ in items):
            raise ConflictError("Not enough portions of Truffle", code="out_of_stock")
        self.reserved.add(order_id)
        qty = sum(q for _, q in items)
        return KitchenReservation(order_id, RESTAURANT, "Napoli", Decimal("100.00") * qty, 20,
                                  [{"menu_item_id": str(PIZZA), "name": "Pizza", "quantity": qty, "unit_price": "100.00"}])

    async def confirm(self, order_id):
        self.confirmed.add(order_id)

    async def release(self, order_id):
        self.released.add(order_id)

    async def close(self):
        pass


@pytest.fixture
def tokens() -> TokenFactory:
    return TokenFactory()


@pytest.fixture
def kitchen() -> FakeKitchen:
    return FakeKitchen()


@pytest.fixture
async def app(tmp_path, tokens, kitchen):
    application = create_app(Settings(database_url=f"sqlite+aiosqlite:///{(tmp_path / 'orders.db').as_posix()}"))
    await application.state.db.create_all(Base.metadata)
    application.state.bus = InMemoryBus()
    application.state.verifier = tokens.verifier()
    application.state.kitchen = kitchen
    yield application
    await application.state.db.dispose()


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def outbox(app):
    async def _read() -> list[str]:
        async with app.state.db.sessionmaker() as session:
            return [e.event_type for e in (await session.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at))).all()]

    return _read
