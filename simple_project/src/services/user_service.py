from src.core.base import BaseProcessor


class UserService(BaseProcessor):
    def get_user_name(self, user_id: str) -> str:
        return self.normalize(user_id)

    def format_user(self, user_id: str) -> dict:
        name = self.get_user_name(user_id)
        return {"id": user_id, "name": name}
