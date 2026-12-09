import json
from collections.abc import Mapping, Sequence
from typing import Any

from redis.asyncio import Redis

# TTL 1 час: completed/failed результаты стабильны, pending живёт недолго.
# При любом изменении данных кэш инвалидируем явно, TTL, это только страховка.
PREDICTION_CACHE_TTL_SECONDS = 60 * 60


class PredictionCacheStorage:
    KEY_PREFIX = "moderation_result:"

    def __init__(self, redis: Redis, ttl_seconds: int = PREDICTION_CACHE_TTL_SECONDS) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds

    def _key(self, task_id: int) -> str:
        return f"{self.KEY_PREFIX}{task_id}"

    async def get(self, task_id: int) -> dict[str, Any] | None:
        raw = await self._redis.get(self._key(task_id))
        if raw is None:
            return None
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return None
        return payload

    async def set(self, task_id: int, payload: Mapping[str, Any]) -> None:
        await self._redis.set(
            self._key(task_id),
            json.dumps(payload, ensure_ascii=False, default=str),
            ex=self._ttl_seconds,
        )

    async def delete(self, task_id: int) -> None:
        await self._redis.delete(self._key(task_id))

    async def delete_many(self, task_ids: Sequence[int]) -> None:
        if not task_ids:
            return
        await self._redis.delete(*(self._key(task_id) for task_id in task_ids))
