import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "predictions.jsonl"


def write_prediction_audit(item_id: int, result: bool, endpoint: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "item_id": item_id,
            "result": result,
            "endpoint": endpoint,
        }
        with LOG_PATH.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        logger.exception("Не удалось записать аудит-лог предсказания")
