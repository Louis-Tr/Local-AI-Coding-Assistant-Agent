# services.py
from fastapi import HTTPException, status
from repository import item_repo, ItemRepository
from schemas import ItemCreate, ItemResponse


class ItemService:
    def __init__(self, repo: ItemRepository = item_repo):
        self.repo = repo

    def get_item(self, item_id: int) -> ItemResponse:
        item = self.repo.get_by_id(item_id)
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
            )
        return ItemResponse(item_id=item_id, **item)

    def create_item(self, item_data: ItemCreate) -> ItemResponse:
        created_item = self.repo.create(item_data)
        return ItemResponse(**created_item)

    def delete_item(self, item_id: int) -> dict:
        success = self.repo.delete(item_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Item not found or already deleted",
            )
        return {"detail": f"Item {item_id} successfully deleted"}


# Instantiate the service
item_service = ItemService()
