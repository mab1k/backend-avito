import json

import pytest
from fastapi import status


@pytest.mark.integration
def test_simple_predict_writes_audit_log(client, clean_item, tmp_path, monkeypatch):
    audit_path = tmp_path / "predictions.jsonl"
    monkeypatch.setattr("services.audit.LOG_PATH", audit_path)

    response = client.get("/simple_predict", params={"item_id": clean_item.id})

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is False
    assert audit_path.exists()
    record = json.loads(audit_path.read_text(encoding="utf-8").strip().splitlines()[0])
    assert record["item_id"] == clean_item.id
    assert record["result"] is False
    assert record["endpoint"] == "/simple_predict"
    assert "time" in record
