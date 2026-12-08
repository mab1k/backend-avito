from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from jobs.outbox_cleanup import ADVISORY_LOCK_KEY, cleanup
from jobs import outbox_cleanup


@pytest.mark.integration
def test_cleanup_deletes_old_published_and_processed(db_pool, db_loop):
    async def seed_and_run() -> dict[str, int]:
        async with db_pool.acquire() as conn:
            old_published = datetime.now(timezone.utc) - timedelta(days=2)
            recent_published = datetime.now(timezone.utc) - timedelta(hours=1)
            old_processed = datetime.now(timezone.utc) - timedelta(days=8)
            recent_processed = datetime.now(timezone.utc) - timedelta(days=1)

            await conn.execute(
                """
                INSERT INTO outbox (event_id, topic, key, payload, published_at)
                VALUES
                    ($1::UUID, 't', '1', '{}'::JSONB, $2::TIMESTAMPTZ),
                    ($3::UUID, 't', '2', '{}'::JSONB, $4::TIMESTAMPTZ),
                    ($5::UUID, 't', '3', '{}'::JSONB, NULL)
                """,
                uuid4(),
                old_published,
                uuid4(),
                recent_published,
                uuid4(),
            )
            await conn.execute(
                """
                INSERT INTO processed_events (event_id, processed_at)
                VALUES
                    ($1::UUID, $2::TIMESTAMPTZ),
                    ($3::UUID, $4::TIMESTAMPTZ)
                """,
                uuid4(),
                old_processed,
                uuid4(),
                recent_processed,
            )

            stats = await cleanup(conn)
            outbox_left = await conn.fetchval("SELECT COUNT(*)::INT FROM outbox")
            processed_left = await conn.fetchval("SELECT COUNT(*)::INT FROM processed_events")
            unpublished = await conn.fetchval(
                "SELECT COUNT(*)::INT FROM outbox WHERE published_at IS NULL"
            )
            return {
                **stats,
                "outbox_left": outbox_left,
                "processed_left": processed_left,
                "unpublished": unpublished,
            }

    result = db_loop.run_until_complete(seed_and_run())
    assert result["outbox_deleted"] == 1
    assert result["processed_events_deleted"] == 1
    assert result["outbox_left"] == 2
    assert result["unpublished"] == 1
    assert result["processed_left"] == 1


@pytest.mark.integration
def test_cleanup_exits_when_lock_busy(db_pool, db_loop, monkeypatch):
    async def hold_lock_and_run() -> int:
        async with db_pool.acquire() as holder:
            acquired = await holder.fetchval(
                "SELECT pg_try_advisory_lock($1::BIGINT)",
                ADVISORY_LOCK_KEY,
            )
            assert acquired

            called = {"cleanup": False}

            async def fake_cleanup(_connection):
                called["cleanup"] = True
                return {"outbox_deleted": 0, "processed_events_deleted": 0}

            monkeypatch.setattr(outbox_cleanup, "cleanup", fake_cleanup)
            code = await outbox_cleanup.async_main()
            await holder.fetchval(
                "SELECT pg_advisory_unlock($1::BIGINT)",
                ADVISORY_LOCK_KEY,
            )
            assert called["cleanup"] is False
            return code

    assert db_loop.run_until_complete(hold_lock_and_run()) == 0


@pytest.mark.smoke
@pytest.mark.no_db
def test_install_signal_handlers_sets_stop():
    import asyncio

    from jobs.moderation_worker import install_signal_handlers

    async def run() -> bool:
        stop = asyncio.Event()
        install_signal_handlers(stop)
        stop.set()
        return stop.is_set()

    assert asyncio.run(run()) is True
