from fastapi import Depends
from redis.asyncio import Redis

from clients.redis import get_redis
from database import get_pool
from repositories.items import ItemRepository
from repositories.moderation import ModerationRepository
from repositories.users import UserRepository
from services.moderation import ModerationService
from services.predict import PredictService
from storages.prediction_cache import PredictionCacheStorage


def get_user_repository(pool=Depends(get_pool)) -> UserRepository:
    return UserRepository(pool)


def get_item_repository(pool=Depends(get_pool)) -> ItemRepository:
    return ItemRepository(pool)


def get_prediction_cache(redis: Redis = Depends(get_redis)) -> PredictionCacheStorage:
    return PredictionCacheStorage(redis)


def get_moderation_repository(
    cache: PredictionCacheStorage = Depends(get_prediction_cache),
) -> ModerationRepository:
    return ModerationRepository(cache=cache)


def get_predict_service() -> PredictService:
    return PredictService()


def get_simple_predict_service(
    item_repository: ItemRepository = Depends(get_item_repository),
) -> PredictService:
    return PredictService(item_repository=item_repository)


def get_moderation_service(
    pool=Depends(get_pool),
    moderation_repository: ModerationRepository = Depends(get_moderation_repository),
    item_repository: ItemRepository = Depends(get_item_repository),
) -> ModerationService:
    return ModerationService(
        pool=pool,
        moderation_repository=moderation_repository,
        item_repository=item_repository,
    )
