from src.app import main


def test_main():
    payload = main()
    assert payload["name"] == "alice"
