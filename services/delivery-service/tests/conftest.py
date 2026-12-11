import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.dispatcher import seed_couriers
from app.main import create_app
from app.models import Base
from common.testing import InMemoryBus, TokenFactory


@pytest.fixture
def tokens() -> TokenFactory:
    return TokenFactory()


@pytest.fixture
async def app(tmp_path, tokens):
    settings = Settings(database_url=f"sqlite+aiosqlite:///{(tmp_path / 'delivery.db').as_posix()}",
                        pickup_after_seconds=0, deliver_after_seconds=0)
    application = create_app(settings)
    await application.state.db.create_all(Base.metadata)
    await seed_couriers(application.state.db)
    application.state.bus = InMemoryBus()
    application.state.verifier = tokens.verifier()
    yield application
    await application.state.db.dispose()


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
