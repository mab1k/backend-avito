import asyncio
from collections.abc import Iterator

import asyncpg
import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from main import app
from repositories.items import ItemRepository
from repositories.users import UserRepository
from schemas.items import ItemCreate
from schemas.users import UserCreate
from services.predict import PredictService
from settings import settings


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "integration: интеграционные сценарии")


@pytest.fixture(autouse=True)
def _disable_model_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.predict.think_delay", lambda: None)

    async def _noop() -> None:
        return None

    monkeypatch.setattr("services.predict.athink_delay", _noop)
    monkeypatch.setattr("jobs.moderation_worker.athink_delay", _noop)


@pytest.fixture(scope="session")
def db_loop() -> Iterator[asyncio.AbstractEventLoop]:
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def db_pool(db_loop: asyncio.AbstractEventLoop) -> Iterator[asyncpg.Pool]:
    async def _create() -> asyncpg.Pool:
        return await asyncpg.create_pool(dsn=settings.database_dsn, min_size=1, max_size=5)

    pool = db_loop.run_until_complete(_create())
    yield pool
    db_loop.run_until_complete(pool.close())


@pytest.fixture(scope="session")
def redis_client(db_loop: asyncio.AbstractEventLoop) -> Iterator[Redis]:
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    db_loop.run_until_complete(client.ping())
    yield client
    db_loop.run_until_complete(client.aclose())


@pytest.fixture(autouse=True)
def clean_tables(request: pytest.FixtureRequest) -> Iterator[None]:
    if not request.node.get_closest_marker("integration"):
        yield
        return

    db_pool: asyncpg.Pool = request.getfixturevalue("db_pool")
    db_loop: asyncio.AbstractEventLoop = request.getfixturevalue("db_loop")
    redis_client: Redis = request.getfixturevalue("redis_client")

    db_loop.run_until_complete(
        db_pool.execute(
            "TRUNCATE TABLE processed_events, outbox, moderation_results, items, users "
            "RESTART IDENTITY CASCADE"
        )
    )
    db_loop.run_until_complete(redis_client.flushdb())
    yield
    db_loop.run_until_complete(
        db_pool.execute(
            "TRUNCATE TABLE processed_events, outbox, moderation_results, items, users "
            "RESTART IDENTITY CASCADE"
        )
    )
    db_loop.run_until_complete(redis_client.flushdb())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def valid_payload() -> dict:
    return {
        "seller_id": 1,
        "is_verified_seller": True,
        "item_id": 100,
        "name": "Велосипед горный",
        "description": "Отличное состояние, почти не использовался, полный комплект",
        "category": 1,
        "images_qty": 3,
    }


@pytest.fixture
def predict_service() -> PredictService:
    return PredictService()


@pytest.fixture
def user_repository(db_pool: asyncpg.Pool) -> UserRepository:
    return UserRepository(db_pool)


@pytest.fixture
def item_repository(db_pool: asyncpg.Pool) -> ItemRepository:
    return ItemRepository(db_pool)


@pytest.fixture
def verified_user(user_repository: UserRepository, db_loop: asyncio.AbstractEventLoop):
    return db_loop.run_until_complete(
        user_repository.create(
            UserCreate(
                first_name="Анна",
                last_name="Иванова",
                is_verified=True,
                violations_qty=0,
            )
        )
    )


@pytest.fixture
def unverified_user(user_repository: UserRepository, db_loop: asyncio.AbstractEventLoop):
    return db_loop.run_until_complete(
        user_repository.create(
            UserCreate(
                first_name="Борис",
                last_name="Петров",
                is_verified=False,
                violations_qty=1,
            )
        )
    )


@pytest.fixture
def clean_item(
    item_repository: ItemRepository,
    verified_user,
    db_loop: asyncio.AbstractEventLoop,
):
    return db_loop.run_until_complete(
        item_repository.create(
            ItemCreate(
                user_id=verified_user.id,
                name="Стол письменный",
                description="Деревянный стол в хорошем состоянии",
                category=2,
                images_qty=2,
            )
        )
    )


@pytest.fixture
def violation_item(
    item_repository: ItemRepository,
    unverified_user,
    db_loop: asyncio.AbstractEventLoop,
):
    return db_loop.run_until_complete(
        item_repository.create(
            ItemCreate(
                user_id=unverified_user.id,
                name="Кресло",
                description="Офисное кресло",
                category=2,
                images_qty=0,
            )
        )
    )
