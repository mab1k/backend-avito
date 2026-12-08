import pytest
from fastapi import status


@pytest.mark.smoke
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
def test_moderation_result_completed(client, clean_item, db_pool, db_loop):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]
    db_loop.run_until_complete(
        db_pool.execute(
            """
            UPDATE moderation_results
            SET status = 'completed', is_violation = false, processed_at = now()
            WHERE id = $1
            """,
            task_id,
        )
    )

    response = client.get(f"/moderation_result/{task_id}")
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["status"] == "completed"
    assert body["is_violation"] is False
    assert body["error_message"] is None


@pytest.mark.integration
def test_moderation_result_failed(client, clean_item, db_pool, db_loop):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    task_id = created.json()["task_id"]
    db_loop.run_until_complete(
        db_pool.execute(
            """
            UPDATE moderation_results
            SET status = 'failed', error_message = 'boom', processed_at = now()
            WHERE id = $1
            """,
            task_id,
        )
    )

    response = client.get(f"/moderation_result/{task_id}")
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_message"] == "boom"


@pytest.mark.smoke
def test_moderation_result_not_found(client):
    assert client.get("/moderation_result/999999").status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.smoke
def test_moderation_result_validation(client):
    assert client.get("/moderation_result/0").status_code == status.HTTP_400_BAD_REQUEST
    assert client.get("/moderation_result/-1").status_code == status.HTTP_400_BAD_REQUEST
    assert client.get("/moderation_result/abc").status_code == status.HTTP_400_BAD_REQUEST
