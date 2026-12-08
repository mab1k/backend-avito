from uuid import uuid4

import asyncpg

from exceptions import ItemNotFoundError, TaskNotFoundError
from repositories.moderation import ModerationRepository
from repositories.outbox import OutboxRepository
from schemas.moderation import AsyncPredictResponse, ModerationResultResponse
from settings import settings


class ModerationService:
    def __init__(
        self,
        pool: asyncpg.Pool,
        moderation_repository: ModerationRepository | None = None,
        outbox_repository: OutboxRepository | None = None,
    ) -> None:
        self._pool = pool
        self._moderation_repository = moderation_repository or ModerationRepository()
        self._outbox_repository = outbox_repository or OutboxRepository()

    async def async_predict(self, item_id: int) -> AsyncPredictResponse:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                exists = await connection.fetchval(
                    "SELECT 1 FROM items WHERE id = $1",
                    item_id,
                )
                if exists is None:
                    raise ItemNotFoundError(f"Объявление {item_id} не найдено")

                task = await self._moderation_repository.create_pending(connection, item_id)
                event_id = uuid4()
                payload = {
                    "event_id": str(event_id),
                    "task_id": task.id,
                    "item_id": item_id,
                    "created_at": task.created_at.isoformat(),
                }
                await self._outbox_repository.insert(
                    connection,
                    topic=settings.moderation_requests_topic,
                    key=str(item_id),
                    payload=payload,
                    event_id=event_id,
                )

        return AsyncPredictResponse(task_id=task.id, status="pending")

    async def get_result(self, task_id: int) -> ModerationResultResponse:
        async with self._pool.acquire() as connection:
            task = await self._moderation_repository.get_by_id(connection, task_id)

        if task is None:
            raise TaskNotFoundError(f"Задача {task_id} не найдена")

        return ModerationResultResponse(
            task_id=task.id,
            status=task.status,
            is_violation=task.is_violation,
            error_message=task.error_message,
        )
