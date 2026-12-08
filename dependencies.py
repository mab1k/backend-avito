from fastapi import Depends

from database import get_pool
from repositories.items import ItemRepository
from repositories.users import UserRepository
from services.moderation import ModerationService
from services.predict import PredictService


def get_user_repository(pool=Depends(get_pool)) -> UserRepository:
    return UserRepository(pool)


def get_item_repository(pool=Depends(get_pool)) -> ItemRepository:
    return ItemRepository(pool)


def get_predict_service() -> PredictService:
    return PredictService()


def get_simple_predict_service(
    item_repository: ItemRepository = Depends(get_item_repository),
) -> PredictService:
    return PredictService(item_repository=item_repository)


def get_moderation_service(pool=Depends(get_pool)) -> ModerationService:
    return ModerationService(pool=pool)
