import json
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from exceptions import PermanentModerationError, TemporaryModerationError
from jobs.moderation_worker import (
    BACKOFF_BASE_S,
    BACKOFF_JITTER_S,
    BACKOFF_MAX_S,
    MAX_ATTEMPTS,
    backoff_delay,
    handle_event,
    handle_with_retry,
    process_message,
)
from repositories.items import ItemRepository
from repositories.moderation import ModerationRepository
from schemas.items import ItemForPredict


@pytest.mark.parametrize("attempt", [1, 2, 3, 4, 5])
def test_backoff_delay_grows_and_respects_cap(attempt):
    samples = [backoff_delay(attempt) for _ in range(20)]
    expected_base = min(BACKOFF_BASE_S * (2**attempt), BACKOFF_MAX_S)
    for delay in samples:
        assert expected_base <= delay <= expected_base + BACKOFF_JITTER_S + 1e-9
        assert delay <= BACKOFF_MAX_S + BACKOFF_JITTER_S + 1e-9

    if attempt < 5:
        next_base = min(BACKOFF_BASE_S * (2 ** (attempt + 1)), BACKOFF_MAX_S)
        if expected_base < BACKOFF_MAX_S and next_base > expected_base:
            assert min(samples) < next_base + BACKOFF_JITTER_S


def _make_msg(event: dict, key: str = "1") -> MagicMock:
    msg = MagicMock()
    msg.value = json.dumps(event).encode("utf-8")
    msg.key = key.encode("utf-8")
    msg.topic = "moderation.requests"
    msg.partition = 0
    msg.offset = 7
    return msg


@pytest.mark.integration
def test_worker_idempotent_same_event_once(db_pool, db_loop, clean_item):
    repo = ModerationRepository()

    async def run() -> tuple[bool, bool, str]:
        async with db_pool.acquire() as conn:
            task = await repo.create_pending(conn, clean_item.id)
            event = {
                "event_id": str(uuid4()),
                "task_id": task.id,
                "item_id": clean_item.id,
            }
            first = await handle_event(conn, event, repo)
            second = await handle_event(conn, event, repo)
            row = await conn.fetchrow(
                "SELECT status FROM moderation_results WHERE id = $1",
                task.id,
            )
            return first, second, row["status"]

    first, second, status = db_loop.run_until_complete(run())
    assert first is True
    assert second is False
    assert status == "completed"


@pytest.mark.integration
def test_worker_retries_temporary_then_succeeds(db_pool, db_loop, clean_item, monkeypatch):
    repo = ModerationRepository()
    calls = {"n": 0}

    async def flaky(_conn, item_id: int):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TemporaryModerationError("temporary")
        return ItemForPredict(
            item_id=item_id,
            seller_id=1,
            is_verified_seller=True,
            name="x",
            description="y",
            category=1,
            images_qty=1,
        )

    monkeypatch.setattr(ItemRepository, "get_for_predict_on_connection", staticmethod(flaky))
    monkeypatch.setattr("jobs.moderation_worker.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("jobs.moderation_worker.athink_delay", AsyncMock())

    async def run() -> str:
        async with db_pool.acquire() as conn:
            task = await repo.create_pending(conn, clean_item.id)
            event = {
                "event_id": str(uuid4()),
                "task_id": task.id,
                "item_id": clean_item.id,
            }
            assert await handle_with_retry(conn, event, repo) is True
            row = await conn.fetchrow(
                "SELECT status FROM moderation_results WHERE id = $1",
                task.id,
            )
            return row["status"]

    assert db_loop.run_until_complete(run()) == "completed"
    assert calls["n"] == 3


@pytest.mark.integration
def test_worker_permanent_error_goes_to_dlq_without_retries(
    db_pool,
    db_loop,
    clean_item,
    monkeypatch,
):
    repo = ModerationRepository()
    sleep = AsyncMock()
    monkeypatch.setattr("jobs.moderation_worker.asyncio.sleep", sleep)
    monkeypatch.setattr("jobs.moderation_worker.athink_delay", AsyncMock())

    async def run() -> None:
        async with db_pool.acquire() as conn:
            task = await repo.create_pending(conn, clean_item.id)
            event = {
                "event_id": str(uuid4()),
                "task_id": task.id,
                "item_id": 999_999,
            }
            dlq = MagicMock()
            dlq.send_and_wait = AsyncMock()
            await process_message(conn, dlq, _make_msg(event), repo)
            row = await conn.fetchrow(
                "SELECT status, error_message FROM moderation_results WHERE id = $1",
                task.id,
            )
            assert row["status"] == "failed"
            assert row["error_message"]
            assert dlq.send_and_wait.await_count == 1
            assert sleep.await_count == 0

    db_loop.run_until_complete(run())


@pytest.mark.integration
def test_worker_exhausted_retries_go_to_dlq(db_pool, db_loop, clean_item, monkeypatch):
    repo = ModerationRepository()

    async def always_temp(_conn, _item_id: int):
        raise TemporaryModerationError("still down")

    monkeypatch.setattr(
        ItemRepository,
        "get_for_predict_on_connection",
        staticmethod(always_temp),
    )
    monkeypatch.setattr("jobs.moderation_worker.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("jobs.moderation_worker.athink_delay", AsyncMock())

    async def run() -> None:
        async with db_pool.acquire() as conn:
            task = await repo.create_pending(conn, clean_item.id)
            event = {
                "event_id": str(uuid4()),
                "task_id": task.id,
                "item_id": clean_item.id,
            }
            dlq = MagicMock()
            dlq.send_and_wait = AsyncMock()
            await process_message(conn, dlq, _make_msg(event), repo)
            row = await conn.fetchrow(
                "SELECT status FROM moderation_results WHERE id = $1",
                task.id,
            )
            assert row["status"] == "failed"
            assert dlq.send_and_wait.await_count == 1
            kwargs = dlq.send_and_wait.await_args.kwargs
            assert kwargs["value"]["attempts"] == MAX_ATTEMPTS

    db_loop.run_until_complete(run())


def test_parse_invalid_event_is_permanent():
    with pytest.raises(PermanentModerationError):
        from jobs.moderation_worker import parse_event

        parse_event(b"not-json")
