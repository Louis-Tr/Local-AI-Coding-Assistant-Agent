from src.api.user_api import get_user_payload


def main() -> dict:
    return get_user_payload("Alice")
