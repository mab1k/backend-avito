import json
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID, uuid4

import asyncpg


class OutboxRepository:
    async def insert(
        self,
        connection: asyncpg.Connection,
        topic: str,
        key: str,
        payload: Mapping[str, Any],
        event_id: UUID | None = None,
    ) -> UUID:
        event_id = event_id or uuid4()
        await connection.execute(
            """
            INSERT INTO outbox (event_id, topic, key, payload)
            VALUES ($1::UUID, $2::TEXT, $3::TEXT, $4::JSONB)
            """,
            event_id,
            topic,
            key,
            json.dumps(payload, ensure_ascii=False, default=str),
        )
        return event_id

    async def select_unpublished_for_update(
        self,
        connection: asyncpg.Connection,
        limit: int,
    ) -> Sequence[Mapping[str, Any]]:
        rows = await connection.fetch(
            """
            SELECT id, event_id, topic, key, payload
            FROM outbox
            WHERE published_at IS NULL
            ORDER BY id
            LIMIT $1::INTEGER
            FOR UPDATE SKIP LOCKED
            """,
            limit,
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            payload = row["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            result.append({**dict(row), "payload": payload})
        return result

    async def mark_published(
        self,
        connection: asyncpg.Connection,
        ids: Sequence[int],
    ) -> None:
        await connection.execute(
            """
            UPDATE outbox
            SET published_at = now()
            WHERE id = ANY($1::BIGINT[])
            """,
            list(ids),
        )
