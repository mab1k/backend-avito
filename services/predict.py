import asyncio
import random
import time

from exceptions import ItemNotFoundError, PredictionError
from repositories.items import ItemRepository
from schemas.predict import PredictRequest

# Имитация модели: наглядная разница hit/miss кэша.
THINK_DELAY_RANGE_S = (0.1, 6.0)


def think_delay() -> None:
    time.sleep(random.uniform(*THINK_DELAY_RANGE_S))


async def athink_delay() -> None:
    await asyncio.sleep(random.uniform(*THINK_DELAY_RANGE_S))


class PredictService:
    def __init__(self, item_repository: ItemRepository | None = None) -> None:
        self._item_repository = item_repository

    def has_violation(self, is_verified_seller: bool, images_qty: int) -> bool:
        if is_verified_seller:
            return False
        return images_qty == 0

    def predict(self, payload: PredictRequest) -> bool:
        try:
            think_delay()
            return self.has_violation(payload.is_verified_seller, payload.images_qty)
        except Exception as exc:
            if isinstance(exc, (PredictionError, RuntimeError, ItemNotFoundError)):
                raise
            raise PredictionError(str(exc)) from exc

    async def simple_predict(self, item_id: int) -> bool:
        if self._item_repository is None:
            raise RuntimeError("Репозиторий объявлений не сконфигурирован")

        try:
            data = await self._item_repository.get_for_predict(item_id)
        except Exception as exc:
            if isinstance(exc, (PredictionError, RuntimeError, ItemNotFoundError)):
                raise
            raise PredictionError(str(exc)) from exc

        if data is None:
            raise ItemNotFoundError(f"Объявление {item_id} не найдено")

        await athink_delay()
        return self.has_violation(data.is_verified_seller, data.images_qty)
