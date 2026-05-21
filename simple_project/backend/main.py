# main.py
from fastapi import FastAPI, status
from schemas import ItemCreate, ItemResponse
from services import item_service

app = FastAPI(title="Refactored Item API")


@app.get(
    "/items/{item_id}", response_model=ItemResponse, status_code=status.HTTP_200_OK
)
async def read_item(item_id: int):
    return item_service.get_item(item_id)


@app.post("/items", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
async def create_item(item_data: ItemCreate):
    return item_service.create_item(item_data)


@app.delete("/items/{item_id}", status_code=status.HTTP_200_OK)
async def delete_item(item_id: int):
    return item_service.delete_item(item_id)
