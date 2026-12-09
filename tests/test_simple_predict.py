from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import status

from dependencies import get_simple_predict_service
from exceptions import PredictionError
from main import app
from services.predict import PredictService


@pytest.mark.integration
def test_simple_predict_positive(client, clean_item):
    response = client.get("/simple_predict", params={"item_id": clean_item.id})

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is False


@pytest.mark.integration
def test_simple_predict_negative(client, violation_item):
    response = client.get("/simple_predict", params={"item_id": violation_item.id})

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is True


@pytest.mark.parametrize(
    "item_id",
    [0, -1, "abc"],
)
@pytest.mark.integration
def test_simple_predict_invalid_item_id(client, item_id):
    response = client.get("/simple_predict", params={"item_id": item_id})

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.integration
def test_simple_predict_missing_item_id(client):
    response = client.get("/simple_predict")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.integration
def test_simple_predict_item_not_found(client):
    response = client.get("/simple_predict", params={"item_id": 999_999})

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "не найдено" in response.json()["detail"]


@pytest.mark.integration
def test_simple_predict_runtime_error_returns_500(client, clean_item):
    failing_service = MagicMock(spec=PredictService)
    failing_service.simple_predict = AsyncMock(side_effect=RuntimeError("random failure"))
    app.dependency_overrides[get_simple_predict_service] = lambda: failing_service
    try:
        response = client.get("/simple_predict", params={"item_id": clean_item.id})
    finally:
        app.dependency_overrides.pop(get_simple_predict_service, None)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "random failure" in response.json()["detail"]


@pytest.mark.integration
def test_simple_predict_prediction_error_returns_500(client, clean_item):
    failing_service = MagicMock(spec=PredictService)
    failing_service.simple_predict = AsyncMock(side_effect=PredictionError("model down"))
    app.dependency_overrides[get_simple_predict_service] = lambda: failing_service
    try:
        response = client.get("/simple_predict", params={"item_id": clean_item.id})
    finally:
        app.dependency_overrides.pop(get_simple_predict_service, None)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "model down" in response.json()["detail"]
