from unittest.mock import AsyncMock

import pytest
from fastapi import status

from repositories.outbox import OutboxRepository


@pytest.mark.integration
def test_async_predict_rolls_back_when_outbox_fails(client, clean_item, db_pool, db_loop, monkeypatch):
    monkeypatch.setattr(
        OutboxRepository,
        "insert",
        AsyncMock(side_effect=RuntimeError("outbox unavailable")),
    )

    response = client.post("/async_predict", json={"item_id": clean_item.id})

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    tasks = db_loop.run_until_complete(db_pool.fetchval("SELECT COUNT(*) FROM moderation_results"))
    outbox = db_loop.run_until_complete(db_pool.fetchval("SELECT COUNT(*) FROM outbox"))
    assert tasks == 0
    assert outbox == 0
