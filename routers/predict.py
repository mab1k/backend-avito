from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, status

from dependencies import (
    get_moderation_service,
    get_predict_service,
    get_simple_predict_service,
)
from exceptions import ItemNotFoundError, PredictionError, TaskNotFoundError
from schemas.items import Item
from schemas.moderation import (
    AsyncPredictRequest,
    AsyncPredictResponse,
    ModerationResultResponse,
)
from schemas.predict import PredictRequest
from services.audit import write_prediction_audit
from services.moderation import ModerationService
from services.predict import PredictService

router = APIRouter(tags=["predict"])


@router.post(
    "/predict",
    response_model=bool,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Некорректные входные данные"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"description": "Ошибка бизнес-логики"},
    },
)
async def predict(
    payload: PredictRequest,
    background_tasks: BackgroundTasks,
    service: PredictService = Depends(get_predict_service),
) -> bool:
    try:
        result = service.predict(payload)
    except ItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except (PredictionError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    background_tasks.add_task(
        write_prediction_audit,
        payload.item_id,
        result,
        "/predict",
    )
    return result


@router.get(
    "/simple_predict",
    response_model=bool,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Некорректные входные данные / объявление не найдено"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"description": "Ошибка бизнес-логики"},
    },
)
async def simple_predict(
    background_tasks: BackgroundTasks,
    item_id: int = Query(..., gt=0),
    service: PredictService = Depends(get_simple_predict_service),
) -> bool:
    try:
        result = await service.simple_predict(item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except (PredictionError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    background_tasks.add_task(
        write_prediction_audit,
        item_id,
        result,
        "/simple_predict",
    )
    return result


@router.post(
    "/async_predict",
    response_model=AsyncPredictResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Некорректные входные данные"},
        status.HTTP_404_NOT_FOUND: {"description": "Объявление не найдено"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"description": "Ошибка бизнес-логики"},
    },
)
async def async_predict(
    payload: AsyncPredictRequest,
    service: ModerationService = Depends(get_moderation_service),
) -> AsyncPredictResponse:
    try:
        return await service.async_predict(payload.item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (PredictionError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/moderation_result/{task_id}",
    response_model=ModerationResultResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Некорректные входные данные"},
        status.HTTP_404_NOT_FOUND: {"description": "Задача не найдена"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"description": "Ошибка бизнес-логики"},
    },
)
async def moderation_result(
    task_id: int = Path(..., gt=0),
    service: ModerationService = Depends(get_moderation_service),
) -> ModerationResultResponse:
    try:
        return await service.get_result(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (PredictionError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post(
    "/close",
    response_model=Item,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Некорректные входные данные"},
        status.HTTP_404_NOT_FOUND: {"description": "Объявление не найдено"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"description": "Ошибка бизнес-логики"},
    },
)
async def close_item(
    item_id: int = Query(..., gt=0),
    service: ModerationService = Depends(get_moderation_service),
) -> Item:
    try:
        return await service.close_item(item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (PredictionError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
