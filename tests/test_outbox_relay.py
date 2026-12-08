from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from jobs.outbox_relay import publish_batch
from repositories.outbox import OutboxRepository


@pytest.mark.integration
def test_relay_publishes_unpublished_and_skips_published(db_pool, db_loop):
    outbox = OutboxRepository()

    async def seed() -> None:
        async with db_pool.acquire() as conn:
            await outbox.insert(
                conn,
                topic="moderation.requests",
                key="1",
                payload={"event_id": str(uuid4()), "task_id": 1, "item_id": 1},
            )
            published_id = await outbox.insert(
                conn,
                topic="moderation.requests",
                key="2",
                payload={"event_id": str(uuid4()), "task_id": 2, "item_id": 2},
            )
            await conn.execute(
                "UPDATE outbox SET published_at = now() WHERE event_id = $1",
                published_id,
            )

    db_loop.run_until_complete(seed())

    producer = MagicMock()
    producer.send_and_wait = AsyncMock()

    published = db_loop.run_until_complete(publish_batch(producer))
    assert published == 1
    assert producer.send_and_wait.await_count == 1

    unpublished = db_loop.run_until_complete(
        db_pool.fetchval("SELECT COUNT(*) FROM outbox WHERE published_at IS NULL")
    )
    assert unpublished == 0

    published_again = db_loop.run_until_complete(publish_batch(producer))
    assert published_again == 0
    assert producer.send_and_wait.await_count == 1
