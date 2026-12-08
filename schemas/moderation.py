from pydantic import BaseModel, Field


class AsyncPredictRequest(BaseModel):
    item_id: int = Field(..., gt=0)


class AsyncPredictResponse(BaseModel):
    task_id: int
    status: str


class ModerationResultResponse(BaseModel):
    task_id: int
    status: str
    is_violation: bool | None
    error_message: str | None
