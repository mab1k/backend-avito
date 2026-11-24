from fastapi import APIRouter, Depends, HTTPException, Query, status

from dependencies import get_predict_service, get_simple_predict_service
from exceptions import ItemNotFoundError, PredictionError
from schemas.predict import PredictRequest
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
    service: PredictService = Depends(get_predict_service),
) -> bool:
    try:
        return service.predict(payload)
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
    item_id: int = Query(..., gt=0),
    service: PredictService = Depends(get_simple_predict_service),
) -> bool:
    try:
        return await service.simple_predict(item_id)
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
