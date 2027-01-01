from fastapi.testclient import TestClient
from web_panel.main import app
from web_panel import crud, schemas, database, models
import json
import pytest
from datetime import datetime, timedelta

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

def test_task_lifecycle(client):
    db = database.SessionLocal()
    
    # 1. Login
    test_user = "taskadmin"
    test_pass = "taskpass"
    existing = crud.get_user(db, test_user)
    if not existing:
        crud.create_user(db, schemas.UserCreate(username=test_user, password=test_pass))
    
    login_res = client.post("/token", data={"username": test_user, "password": test_pass})
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    # 2. Start Task
    res = client.post("/tasks/", headers=headers, json={"type": "crawl"})
    assert res.status_code == 202
    task = res.json()
    assert task["type"] == "crawl"
    assert task["status"] == "running"
    task_id = task["id"]
    
    # 3. Try to start another (should fail)
    res = client.post("/tasks/", headers=headers, json={"type": "grade"})
    assert res.status_code == 409
    
    # 4. List Tasks
    res = client.get("/tasks/", headers=headers)
    assert res.status_code == 200
    tasks = res.json()
    assert len(tasks) > 0
    found = any(t["id"] == task_id for t in tasks)
    assert found
    
    # 5. Stream Logs (Mock test - just check connection)
    # StreamingResponse is hard to test fully with TestClient but we can check if it returns
    with client.stream("GET", f"/tasks/{task_id}/logs", headers=headers) as response:
        assert response.status_code == 200
        # Just read a bit
        for line in response.iter_lines():
            if line:
                break
    
    db.close()
