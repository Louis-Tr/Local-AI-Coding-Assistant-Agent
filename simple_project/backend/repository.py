# repository.py
from typing import Dict, Optional
from schemas import ItemCreate


class ItemRepository:
    def __init__(self):
        # Initializing with your mock data
        self._db: Dict[int, dict] = {
            1: {"name": "Laptop", "price": 999.99},
            2: {"name": "Smartphone", "price": 499.99},
            3: {"name": "Apple", "price": 1199.99},
            4: {"name": "Mouse", "price": 294.99},
            5: {"name": "Keyboard", "price": 192.99},
        }
        self._next_id = 6

    def get_by_id(self, item_id: int) -> Optional[dict]:
        return self._db.get(item_id)

    def create(self, item_data: ItemCreate) -> dict:
        new_id = self._next_id
        # Convert Pydantic model to dict
        self._db[new_id] = item_data.model_dump()
        self._next_id += 1
        return {"item_id": new_id, **self._db[new_id]}

    def delete(self, item_id: int) -> bool:
        if item_id in self._db:
            del self._db[item_id]
            return True
        return False


# Instantiate a single global instance of the repository to preserve in-memory state
item_repo = ItemRepository()
