# schemas.py
from pydantic import BaseModel, Field


# Schema for creating an item (Request Body)
class ItemCreate(BaseModel):
    name: str = Field(..., example="Wireless Mouse")
    price: float = Field(..., gt=0, example=49.99)


# Schema for returning an item (Response Body)
class ItemResponse(BaseModel):
    item_id: int
    name: str
    price: float

    class Config:
        from_attributes = True
