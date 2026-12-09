import json

import pytest
from fastapi import status


@pytest.mark.integration
def test_async_predict_creates_task_and_outbox(client, clean_item, db_pool, db_loop):
    response = client.post("/async_predict", json={"item_id": clean_item.id})

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["status"] == "pending"
    assert isinstance(body["task_id"], int)

    task = db_loop.run_until_complete(
        db_pool.fetchrow(
            "SELECT id, item_id, status, is_violation FROM moderation_results WHERE id = $1",
            body["task_id"],
        )
    )
    assert task is not None
    assert task["item_id"] == clean_item.id
    assert task["status"] == "pending"
    assert task["is_violation"] is None

    outbox = db_loop.run_until_complete(
        db_pool.fetchrow(
            "SELECT topic, key, payload, published_at FROM outbox ORDER BY id DESC LIMIT 1"
        )
    )
    assert outbox is not None
    assert outbox["topic"] == "moderation.requests"
    assert outbox["key"] == str(clean_item.id)
    assert outbox["published_at"] is None

    payload = outbox["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["task_id"] == body["task_id"]
    assert payload["item_id"] == clean_item.id
    assert "event_id" in payload
    assert "created_at" in payload


@pytest.mark.integration
def test_async_predict_item_not_found(client):
    response = client.post("/async_predict", json={"item_id": 999_999})
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.integration
def test_async_predict_validation(client):
    assert client.post("/async_predict", json={"item_id": 0}).status_code == status.HTTP_400_BAD_REQUEST
    assert client.post("/async_predict", json={"item_id": "abc"}).status_code == status.HTTP_400_BAD_REQUEST
    assert client.post("/async_predict", json={}).status_code == status.HTTP_400_BAD_REQUEST
