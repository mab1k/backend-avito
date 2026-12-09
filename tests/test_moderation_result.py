import pytest
from fastapi import status

from repositories.moderation import ModerationRepository
from storages.prediction_cache import PredictionCacheStorage


@pytest.mark.integration
def test_moderation_result_pending(client, clean_item):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]

    response = client.get(f"/moderation_result/{task_id}")
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "task_id": task_id,
        "status": "pending",
        "is_violation": None,
        "error_message": None,
    }


@pytest.mark.integration
def test_moderation_result_completed(client, clean_item, db_pool, db_loop, redis_client):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]
    repo = ModerationRepository(cache=PredictionCacheStorage(redis_client))

    async def complete() -> None:
        async with db_pool.acquire() as conn:
            await repo.mark_completed(conn, task_id, False)

    db_loop.run_until_complete(complete())

    response = client.get(f"/moderation_result/{task_id}")
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["status"] == "completed"
    assert body["is_violation"] is False
    assert body["error_message"] is None


@pytest.mark.integration
def test_moderation_result_failed(client, clean_item, db_pool, db_loop, redis_client):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]
    repo = ModerationRepository(cache=PredictionCacheStorage(redis_client))

    async def fail() -> None:
        async with db_pool.acquire() as conn:
            await repo.mark_failed(conn, task_id, "boom")

    db_loop.run_until_complete(fail())

    response = client.get(f"/moderation_result/{task_id}")
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_message"] == "boom"


@pytest.mark.integration
def test_moderation_result_not_found(client):
    assert client.get("/moderation_result/999999").status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.integration
def test_moderation_result_validation(client):
    assert client.get("/moderation_result/0").status_code == status.HTTP_400_BAD_REQUEST
    assert client.get("/moderation_result/-1").status_code == status.HTTP_400_BAD_REQUEST
    assert client.get("/moderation_result/abc").status_code == status.HTTP_400_BAD_REQUEST
