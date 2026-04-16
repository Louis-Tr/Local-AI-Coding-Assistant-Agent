from src.services.user_service import UserService


def get_user_payload(user_id: str) -> dict:
    service = UserService()
    return service.format_user(user_id)
