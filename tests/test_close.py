import pytest
from fastapi import status


@pytest.mark.integration
def test_close_item_marks_closed_and_deletes_results(client, clean_item, db_pool, db_loop):
    created = client.post("/async_predict", json={"item_id": clean_item.id})
    assert created.status_code == status.HTTP_200_OK
    task_id = created.json()["task_id"]

    response = client.post("/close", params={"item_id": clean_item.id})
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["id"] == clean_item.id
    assert body["is_closed"] is True

    assert client.get(f"/moderation_result/{task_id}").status_code == status.HTTP_404_NOT_FOUND
    assert (
        client.get("/simple_predict", params={"item_id": clean_item.id}).status_code
        == status.HTTP_400_BAD_REQUEST
    )
    assert (
        client.post("/async_predict", json={"item_id": clean_item.id}).status_code
        == status.HTTP_404_NOT_FOUND
    )

    is_closed = db_loop.run_until_complete(
        db_pool.fetchval("SELECT is_closed FROM items WHERE id = $1", clean_item.id)
    )
    assert is_closed is True


@pytest.mark.integration
def test_close_item_not_found(client):
    response = client.post("/close", params={"item_id": 999_999})
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.integration
def test_close_item_validation(client):
    assert client.post("/close", params={"item_id": 0}).status_code == status.HTTP_400_BAD_REQUEST
    assert client.post("/close").status_code == status.HTTP_400_BAD_REQUEST
