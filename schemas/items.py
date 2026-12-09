from pydantic import BaseModel, Field


class ItemCreate(BaseModel):
    user_id: int = Field(..., gt=0)
    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    category: int = Field(..., ge=0)
    images_qty: int = Field(..., ge=0)


class Item(BaseModel):
    id: int
    user_id: int
    name: str
    description: str
    category: int
    images_qty: int
    is_closed: bool = False


class ItemForPredict(BaseModel):
    item_id: int
    seller_id: int
    is_verified_seller: bool
    name: str
    description: str
    category: int
    images_qty: int
