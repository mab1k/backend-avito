from datetime import datetime

import asyncpg
from pydantic import BaseModel

from storages.prediction_cache import PredictionCacheStorage


class ModerationResult(BaseModel):
    id: int
    item_id: int
    status: str
    is_violation: bool | None = None
    error_message: str | None = None
    created_at: datetime
    processed_at: datetime | None = None


class ModerationRepository:
    def __init__(self, cache: PredictionCacheStorage | None = None) -> None:
        self._cache = cache

    async def create_pending(
        self,
        connection: asyncpg.Connection,
        item_id: int,
    ) -> ModerationResult:
        row = await connection.fetchrow(
            """
            INSERT INTO moderation_results (item_id, status)
            VALUES ($1, 'pending')
            RETURNING id, item_id, status, is_violation, error_message, created_at, processed_at
            """,
            item_id,
        )
        result = ModerationResult.model_validate(dict(row))
        if self._cache is not None:
            await self._cache.set(result.id, result.model_dump(mode="json"))
        return result

    async def get_by_id(
        self,
        connection: asyncpg.Connection,
        task_id: int,
    ) -> ModerationResult | None:
        if self._cache is not None:
            cached = await self._cache.get(task_id)
            if cached is not None:
                return ModerationResult.model_validate(cached)

        row = await connection.fetchrow(
            """
            SELECT id, item_id, status, is_violation, error_message, created_at, processed_at
            FROM moderation_results
            WHERE id = $1
            """,
            task_id,
        )
        if row is None:
            return None

        result = ModerationResult.model_validate(dict(row))
        if self._cache is not None:
            await self._cache.set(result.id, result.model_dump(mode="json"))
        return result

    async def mark_completed(
        self,
        connection: asyncpg.Connection,
        task_id: int,
        is_violation: bool,
    ) -> None:
        await connection.execute(
            """
            UPDATE moderation_results
            SET status = 'completed',
                is_violation = $2,
                error_message = NULL,
                processed_at = now()
            WHERE id = $1
            """,
            task_id,
            is_violation,
        )
        if self._cache is not None:
            await self._cache.delete(task_id)

    async def mark_failed(
        self,
        connection: asyncpg.Connection,
        task_id: int,
        error_message: str,
    ) -> None:
        await connection.execute(
            """
            UPDATE moderation_results
            SET status = 'failed',
                error_message = $2,
                processed_at = now()
            WHERE id = $1
            """,
            task_id,
            error_message,
        )
        if self._cache is not None:
            await self._cache.delete(task_id)

    async def list_ids_by_item(
        self,
        connection: asyncpg.Connection,
        item_id: int,
    ) -> list[int]:
        rows = await connection.fetch(
            """
            SELECT id
            FROM moderation_results
            WHERE item_id = $1
            """,
            item_id,
        )
        return [int(row["id"]) for row in rows]

    async def delete_by_item(
        self,
        connection: asyncpg.Connection,
        item_id: int,
    ) -> list[int]:
        task_ids = await self.list_ids_by_item(connection, item_id)
        await connection.execute(
            """
            DELETE FROM moderation_results
            WHERE item_id = $1
            """,
            item_id,
        )
        return task_ids

    async def invalidate_cached_results(self, task_ids: list[int]) -> None:
        if self._cache is not None and task_ids:
            await self._cache.delete_many(task_ids)

    async def try_mark_event_processed(
        self,
        connection: asyncpg.Connection,
        event_id: str,
    ) -> bool:
        row = await connection.fetchrow(
            """
            INSERT INTO processed_events (event_id)
            VALUES ($1::UUID)
            ON CONFLICT (event_id) DO NOTHING
            RETURNING event_id
            """,
            event_id,
        )
        return row is not None
