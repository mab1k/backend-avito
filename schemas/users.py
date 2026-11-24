from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    first_name: str = Field(..., min_length=1)
    last_name: str = Field(..., min_length=1)
    is_verified: bool = False
    violations_qty: int = Field(0, ge=0)


class User(BaseModel):
    id: int
    first_name: str
    last_name: str
    is_verified: bool
    violations_qty: int
