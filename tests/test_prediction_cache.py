import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from repositories.moderation import ModerationRepository, ModerationResult
from storages.prediction_cache import PREDICTION_CACHE_TTL_SECONDS, PredictionCacheStorage


def _sample_result(task_id: int = 11) -> ModerationResult:
    return ModerationResult(
        id=task_id,
        item_id=42,
        status="completed",
        is_violation=False,
        error_message=None,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        processed_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
    )


def test_repository_returns_cached_result_without_db():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.get = AsyncMock(return_value=_sample_result().model_dump(mode="json"))
    connection = AsyncMock()
    connection.fetchrow = AsyncMock()
    repo = ModerationRepository(cache=cache)

    result = asyncio.run(repo.get_by_id(connection, 11))

    assert result is not None
    assert result.id == 11
    assert result.status == "completed"
    cache.get.assert_awaited_once_with(11)
    connection.fetchrow.assert_not_awaited()


def test_repository_writes_to_cache_on_db_miss():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.get = AsyncMock(return_value=None)
    cache.set = AsyncMock()
    sample = _sample_result(7)
    connection = AsyncMock()
    connection.fetchrow = AsyncMock(
        return_value={
            "id": sample.id,
            "item_id": sample.item_id,
            "status": sample.status,
            "is_violation": sample.is_violation,
            "error_message": sample.error_message,
            "created_at": sample.created_at,
            "processed_at": sample.processed_at,
        }
    )
    repo = ModerationRepository(cache=cache)

    result = asyncio.run(repo.get_by_id(connection, 7))

    assert result.id == 7
    cache.set.assert_awaited_once()
    assert cache.set.await_args.args[0] == 7


def test_repository_invalidates_cache_on_mark_completed():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.delete = AsyncMock()
    connection = AsyncMock()
    connection.execute = AsyncMock()
    repo = ModerationRepository(cache=cache)

    asyncio.run(repo.mark_completed(connection, 5, False))

    cache.delete.assert_awaited_once_with(5)


def test_repository_delete_by_item_does_not_touch_cache():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.delete_many = AsyncMock()
    connection = AsyncMock()
    connection.fetch = AsyncMock(return_value=[{"id": 1}, {"id": 2}])
    connection.execute = AsyncMock()
    repo = ModerationRepository(cache=cache)

    deleted = asyncio.run(repo.delete_by_item(connection, 99))

    assert deleted == [1, 2]
    cache.delete_many.assert_not_awaited()


def test_repository_invalidate_cached_results():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.delete_many = AsyncMock()
    repo = ModerationRepository(cache=cache)

    asyncio.run(repo.invalidate_cached_results([1, 2]))

    cache.delete_many.assert_awaited_once_with([1, 2])


def test_close_item_invalidates_cache_after_commit():
    cache = AsyncMock(spec=PredictionCacheStorage)
    cache.delete_many = AsyncMock()
    repo = ModerationRepository(cache=cache)

    connection = AsyncMock()
    connection.fetchrow = AsyncMock(
        return_value={
            "id": 7,
            "user_id": 1,
            "name": "x",
            "description": "y",
            "category": 1,
            "images_qty": 0,
            "is_closed": True,
        }
    )
    transaction = AsyncMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    connection.transaction = MagicMock(return_value=transaction)

    pool = MagicMock()
    acquire = AsyncMock()
    acquire.__aenter__ = AsyncMock(return_value=connection)
    acquire.__aexit__ = AsyncMock(return_value=None)
    pool.acquire = MagicMock(return_value=acquire)

    repo.list_ids_by_item = AsyncMock(return_value=[10, 11])
    repo.delete_by_item = AsyncMock(return_value=[10, 11])

    from services.moderation import ModerationService

    service = ModerationService(pool=pool, moderation_repository=repo)
    item = asyncio.run(service.close_item(7))

    assert item.is_closed is True
    assert cache.delete_many.await_count == 2
    assert cache.delete_many.await_args_list[0].args[0] == [10, 11]
    assert cache.delete_many.await_args_list[1].args[0] == [10, 11]


def test_prediction_cache_ttl_constant():
    assert PREDICTION_CACHE_TTL_SECONDS == 3600


@pytest.mark.integration
def test_prediction_cache_storage_roundtrip(redis_client, db_loop):
    storage = PredictionCacheStorage(redis_client, ttl_seconds=30)
    payload = _sample_result(101).model_dump(mode="json")

    async def run() -> None:
        assert await storage.get(101) is None
        await storage.set(101, payload)
        cached = await storage.get(101)
        assert cached is not None
        assert cached["id"] == 101
        assert cached["status"] == "completed"
        ttl = await redis_client.ttl(storage._key(101))
        assert 0 < ttl <= 30
        await storage.delete(101)
        assert await storage.get(101) is None

    db_loop.run_until_complete(run())


@pytest.mark.integration
def test_moderation_repository_uses_real_cache(db_pool, db_loop, redis_client, clean_item):
    storage = PredictionCacheStorage(redis_client)
    repo = ModerationRepository(cache=storage)

    async def run() -> None:
        async with db_pool.acquire() as conn:
            created = await repo.create_pending(conn, clean_item.id)
            cached = await storage.get(created.id)
            assert cached is not None
            assert cached["status"] == "pending"

            from_cache = await repo.get_by_id(conn, created.id)
            assert from_cache is not None
            assert from_cache.id == created.id

            await repo.mark_completed(conn, created.id, False)
            assert await storage.get(created.id) is None

            again = await repo.get_by_id(conn, created.id)
            assert again is not None
            assert again.status == "completed"
            assert await storage.get(created.id) is not None

    db_loop.run_until_complete(run())


@pytest.mark.integration
def test_close_invalidates_prediction_cache(client, clean_item, redis_client, db_loop, db_pool):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]
    assert client.get(f"/moderation_result/{task_id}").status_code == 200

    key = f"moderation_result:{task_id}"
    assert db_loop.run_until_complete(redis_client.exists(key)) == 1

    closed = client.post("/close", params={"item_id": clean_item.id})
    assert closed.status_code == 200
    assert closed.json()["is_closed"] is True
    assert db_loop.run_until_complete(redis_client.exists(key)) == 0
    assert client.get(f"/moderation_result/{task_id}").status_code == 404

    left = db_loop.run_until_complete(
        db_pool.fetchval(
            "SELECT COUNT(*)::INT FROM moderation_results WHERE item_id = $1",
            clean_item.id,
        )
    )
    assert left == 0
