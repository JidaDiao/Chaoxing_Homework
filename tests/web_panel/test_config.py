from fastapi.testclient import TestClient
from web_panel.main import app
from web_panel import crud, schemas, database, models
import json

def test_config_workflow():
    # Use context manager to trigger startup events
    with TestClient(app) as client:
        db = database.SessionLocal()
        
        # 1. Login to get token
        test_user = "configadmin"
        test_pass = "configpass"
        existing = crud.get_user(db, test_user)
        if not existing:
            crud.create_user(db, schemas.UserCreate(username=test_user, password=test_pass))
        
        login_res = client.post("/token", data={"username": test_user, "password": test_pass})
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        # 2. Get Configs (Should be seeded on startup)
        res = client.get("/configs/", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert "LLM" in data
        assert len(data["LLM"]) > 0
        
        # Find a specific config key
        llm_configs = data["LLM"]
        api_key_conf = next((c for c in llm_configs if c["key"] == "api_key"), None)
        assert api_key_conf is not None
        
        # 3. Update Config
        update_data = [{"key": "api_key", "value": "new_secret_key"}]
        res = client.put("/configs/", headers=headers, json=update_data)
        assert res.status_code == 200
        updated_list = res.json()
        updated_item = next((c for c in updated_list if c["key"] == "api_key"), None)
        assert updated_item["value"] == "new_secret_key"
        
        # Verify in DB
        db_conf = crud.get_config(db, "api_key")
        assert json.loads(db_conf.value) == "new_secret_key"
        
        db.close()