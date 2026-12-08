import pytest

from jobs.moderation_monitor import collect_metrics, write_log


@pytest.mark.integration
def test_monitor_metrics_ok(db_pool, db_loop, clean_item, tmp_path, monkeypatch):
    async def seed() -> None:
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO moderation_results (item_id, status)
                VALUES ($1, 'pending')
                """,
                clean_item.id,
            )
            await conn.execute(
                """
                INSERT INTO outbox (event_id, topic, key, payload)
                VALUES (gen_random_uuid(), 'moderation.requests', '1', '{}'::jsonb)
                """
            )

    db_loop.run_until_complete(seed())
    record = db_loop.run_until_complete(collect_metrics())
    assert record["ok"] is True
    assert record["pending_count"] >= 1
    assert record["outbox_unpublished_count"] >= 1
    assert record["failed_last_hour"] == 0
    assert "alert" in record

    log_path = tmp_path / "moderation_monitor.log"
    monkeypatch.setattr("jobs.moderation_monitor.LOG_FILE", log_path)
    write_log(record)
    assert log_path.exists()


@pytest.mark.smoke
@pytest.mark.no_db
def test_monitor_db_error_returns_ok_false(monkeypatch, db_loop):
    class Boom:
        async def __aenter__(self):
            raise RuntimeError("db down")

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr("jobs.moderation_monitor.get_pg_connection", lambda: Boom())
    record = db_loop.run_until_complete(collect_metrics())
    assert record["ok"] is False
    assert "db down" in record["error"]
