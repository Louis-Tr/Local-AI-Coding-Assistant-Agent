# test_main.py
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.repository import item_repo


# 1. Define a fixture to provide a clean test client for every test function
@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


# 2. Define a fixture to reset the database state before each test.
# This prevents data mutation from leaking across tests (e.g., deleting an item in one test breaking another).
@pytest.fixture(autouse=True)
def reset_db():
    # Reset repo to its initial state
    item_repo._db = {
        1: {"name": "Laptop", "price": 999.99},
        2: {"name": "Smartphone", "price": 499.99},
        3: {"name": "Apple", "price": 1199.99},
        4: {"name": "Mouse", "price": 294.99},
        5: {"name": "Keyboard", "price": 192.99},
    }
    item_repo._next_id = 6


# ==============================================================================
# READ (GET) ROUTE TESTS
# ==============================================================================


def test_read_item_success(client):
    """Test retrieving an existing item successfully."""
    response = client.get("/items/1")

    assert response.status_code == 200
    assert response.json() == {"item_id": 1, "name": "Laptop", "price": 999.99}


def test_read_item_not_found(client):
    """Test retrieving an item that doesn't exist returns a 404."""
    response = client.get("/items/99")

    assert response.status_code == 404
    assert response.json()["detail"] == "Item not found"


# ==============================================================================
# CREATE (POST) ROUTE TESTS
# ==============================================================================


def test_create_item_success(client):
    """Test successfully creating a new item with valid data."""
    new_item_payload = {"name": "Bluetooth Speaker", "price": 79.99}
    response = client.post("/items", json=new_item_payload)

    assert response.status_code == 201

    # Verify response body structure and data
    data = response.json()
    assert data["item_id"] == 6  # Expecting the auto-incremented ID
    assert data["name"] == "Bluetooth Speaker"
    assert data["price"] == 79.99


def test_create_item_invalid_data(client):
    """Test that Pydantic validation catches bad payloads (e.g., negative price)."""
    invalid_payload = {
        "name": "Broken Speaker",
        "price": -10.00,  # Our schema requires 'gt=0'
    }
    response = client.post("/items", json=invalid_payload)

    # 422 Unprocessable Entity is raised automatically by Pydantic/FastAPI
    assert response.status_code == 422


# ==============================================================================
# DELETE (DELETE) ROUTE TESTS
# ==============================================================================


def test_delete_item_success(client):
    """Test successfully deleting an existing item."""
    # First, delete the item
    delete_response = client.delete("/items/3")
    assert delete_response.status_code == 200
    assert delete_response.json() == {"detail": "Item 3 successfully deleted"}

    # Second, verify that trying to GET the item now returns a 404
    get_response = client.get("/items/3")
    assert get_response.status_code == 404


def test_delete_item_not_found(client):
    """Test that trying to delete a non-existent item returns a 404."""
    response = client.delete("/items/99")

    assert response.status_code == 404
    assert response.json()["detail"] == "Item not found or already deleted"
