from datetime import datetime

import asyncpg
from pydantic import BaseModel


class ModerationResult(BaseModel):
    id: int
    item_id: int
    status: str
    is_violation: bool | None = None
    error_message: str | None = None
    created_at: datetime
    processed_at: datetime | None = None


class ModerationRepository:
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
        return ModerationResult.model_validate(dict(row))

    async def get_by_id(
        self,
        connection: asyncpg.Connection,
        task_id: int,
    ) -> ModerationResult | None:
        row = await connection.fetchrow(
            """
            SELECT id, item_id, status, is_violation, error_message, created_at, processed_at
            FROM moderation_results
            WHERE id = $1
            """,
            task_id,
        )
        return ModerationResult.model_validate(dict(row)) if row else None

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
