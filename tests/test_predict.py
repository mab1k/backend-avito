from unittest.mock import MagicMock

import pytest
from fastapi import status

from dependencies import get_predict_service
from exceptions import PredictionError
from main import app
from schemas.predict import PredictRequest
from services.predict import PredictService


POSITIVE_CASES = [
    pytest.param(
        {
            "seller_id": 1,
            "is_verified_seller": True,
            "item_id": 101,
            "name": "Стол письменный",
            "description": "Деревянный стол в хорошем состоянии, самовывоз",
            "category": 2,
            "images_qty": 2,
        },
        False,
        id="verified-with-photos",
    ),
    pytest.param(
        {
            "seller_id": 2,
            "is_verified_seller": True,
            "item_id": 102,
            "name": "Ноутбук",
            "description": "Рабочий ноутбук без фото",
            "category": 1,
            "images_qty": 0,
        },
        False,
        id="verified-without-photos",
    ),
    pytest.param(
        {
            "seller_id": 3,
            "is_verified_seller": False,
            "item_id": 103,
            "name": "Кресло офисное",
            "description": "Удобное кресло с регулировкой",
            "category": 2,
            "images_qty": 1,
        },
        False,
        id="unverified-with-photos",
    ),
]

NEGATIVE_CASES = [
    pytest.param(
        {
            "seller_id": 4,
            "is_verified_seller": False,
            "item_id": 201,
            "name": "Телефон",
            "description": "Смартфон б/у",
            "category": 1,
            "images_qty": 0,
        },
        True,
        id="unverified-without-photos",
    ),
]


@pytest.mark.parametrize("payload, expected", POSITIVE_CASES + NEGATIVE_CASES)
@pytest.mark.smoke
def test_predict_results(client, payload, expected):
    response = client.post("/predict", json=payload)

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is expected


@pytest.mark.parametrize(
    "override, missing_field",
    [
        ({"seller_id": "not-int"}, "seller_id"),
        ({"is_verified_seller": "not-a-bool"}, "is_verified_seller"),
        ({"item_id": "abc"}, "item_id"),
        ({"category": "home"}, "category"),
        ({"images_qty": "many"}, "images_qty"),
        ({"seller_id": 0}, "seller_id"),
        ({"item_id": -1}, "item_id"),
        ({"images_qty": -5}, "images_qty"),
        ({"name": ""}, "name"),
        ({"description": ""}, "description"),
    ],
)
@pytest.mark.integration
def test_predict_validation_types_and_constraints(client, valid_payload, override, missing_field):
    payload = {**valid_payload, **override}

    response = client.post("/predict", json=payload)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert any(err["loc"][-1] == missing_field for err in response.json()["detail"])


@pytest.mark.parametrize(
    "field",
    [
        "seller_id",
        "is_verified_seller",
        "item_id",
        "name",
        "description",
        "category",
        "images_qty",
    ],
)
@pytest.mark.integration
def test_predict_missing_required_fields(client, valid_payload, field):
    payload = {**valid_payload}
    del payload[field]

    response = client.post("/predict", json=payload)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert any(err["loc"][-1] == field for err in response.json()["detail"])


@pytest.mark.integration
def test_predict_business_logic_error_returns_500(client, valid_payload):
    failing_service = MagicMock(spec=PredictService)
    failing_service.predict.side_effect = PredictionError("сбой бизнес-логики")
    app.dependency_overrides[get_predict_service] = lambda: failing_service
    try:
        response = client.post("/predict", json=valid_payload)
    finally:
        app.dependency_overrides.pop(get_predict_service, None)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "сбой бизнес-логики" in response.json()["detail"]


@pytest.mark.smoke
def test_predict_runtime_error_returns_500(client, valid_payload):
    failing_service = MagicMock(spec=PredictService)
    failing_service.predict.side_effect = RuntimeError("неожиданный сбой")
    app.dependency_overrides[get_predict_service] = lambda: failing_service
    try:
        response = client.post("/predict", json=valid_payload)
    finally:
        app.dependency_overrides.pop(get_predict_service, None)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "неожиданный сбой" in response.json()["detail"]


@pytest.mark.smoke
@pytest.mark.no_db
def test_service_naive_rule(predict_service):
    assert predict_service.has_violation(True, 0) is False
    assert predict_service.has_violation(True, 2) is False
    assert predict_service.has_violation(False, 1) is False
    assert predict_service.has_violation(False, 0) is True


@pytest.mark.smoke
@pytest.mark.no_db
def test_service_wraps_unknown_errors():
    service = PredictService()

    def boom(*_args, **_kwargs):
        raise ValueError("unexpected")

    service.has_violation = boom  # type: ignore[method-assign]
    payload = PredictRequest(
        seller_id=1,
        is_verified_seller=True,
        item_id=10,
        name="Тест",
        description="Нормальное описание",
        category=1,
        images_qty=1,
    )

    with pytest.raises(PredictionError, match="unexpected"):
        service.predict(payload)


@pytest.mark.smoke
def test_root(client):
    response = client.get("/")

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"message": "Hello World"}


@pytest.mark.smoke
def test_predict_writes_audit_log(client, valid_payload, tmp_path, monkeypatch):
    audit_path = tmp_path / "predictions.jsonl"
    monkeypatch.setattr("services.audit.LOG_PATH", audit_path)

    response = client.post("/predict", json=valid_payload)

    assert response.status_code == status.HTTP_200_OK
    assert audit_path.exists()
    lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = __import__("json").loads(lines[0])
    assert record["item_id"] == valid_payload["item_id"]
    assert record["result"] is False
    assert record["endpoint"] == "/predict"
    assert "time" in record
