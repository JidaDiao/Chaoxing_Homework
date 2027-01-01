from fastapi.testclient import TestClient
from web_panel.main import app
from web_panel import crud, schemas, database
import os

client = TestClient(app)

def test_login_and_token():
    # Setup - Ensure admin user exists (it should be created on startup, but for test isolation let's use a known one)
    db = database.SessionLocal()
    test_user = "testadmin"
    test_pass = "testpass"
    
    existing = crud.get_user(db, test_user)
    if not existing:
        crud.create_user(db, schemas.UserCreate(username=test_user, password=test_pass))
    db.close()

    # Test login
    response = client.post("/token", data={"username": test_user, "password": test_pass})
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"

    # Test invalid login
    response = client.post("/token", data={"username": test_user, "password": "wrongpassword"})
    assert response.status_code == 401
