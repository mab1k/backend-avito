from uuid import uuid4

import asyncpg

from exceptions import ItemNotFoundError, TaskNotFoundError
from repositories.items import ItemRepository
from repositories.moderation import ModerationRepository
from repositories.outbox import OutboxRepository
from schemas.items import Item
from schemas.moderation import AsyncPredictResponse, ModerationResultResponse
from settings import settings


class ModerationService:
    def __init__(
        self,
        pool: asyncpg.Pool,
        moderation_repository: ModerationRepository | None = None,
        outbox_repository: OutboxRepository | None = None,
        item_repository: ItemRepository | None = None,
    ) -> None:
        self._pool = pool
        self._moderation_repository = moderation_repository or ModerationRepository()
        self._outbox_repository = outbox_repository or OutboxRepository()
        self._item_repository = item_repository or ItemRepository(pool)

    async def async_predict(self, item_id: int) -> AsyncPredictResponse:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    SELECT id, is_closed
                    FROM items
                    WHERE id = $1
                    """,
                    item_id,
                )
                if row is None:
                    raise ItemNotFoundError(f"Объявление {item_id} не найдено")
                if row["is_closed"]:
                    raise ItemNotFoundError(f"Объявление {item_id} закрыто")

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

    async def close_item(self, item_id: int) -> Item:
        task_ids: list[int] = []
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    UPDATE items
                    SET is_closed = TRUE
                    WHERE id = $1
                    RETURNING id, user_id, name, description, category, images_qty, is_closed
                    """,
                    item_id,
                )
                if row is None:
                    raise ItemNotFoundError(f"Объявление {item_id} не найдено")

                # Сбрасываем кэш до DELETE, чтобы не отдавать уже удаляемые результаты.
                task_ids = await self._moderation_repository.list_ids_by_item(
                    connection,
                    item_id,
                )
                await self._moderation_repository.invalidate_cached_results(task_ids)
                await self._moderation_repository.delete_by_item(connection, item_id)
                item = Item.model_validate(dict(row))

        # После commit ещё раз: параллельный get мог перезаписать кэш до коммита.
        await self._moderation_repository.invalidate_cached_results(task_ids)
        return item
