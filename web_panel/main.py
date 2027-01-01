from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import glob
import os
from . import models, database, crud, schemas, dependencies
from .routers import auth, config, tasks, course_crawl, autograde, data_admin
from .database import engine
from .services import config_loader
from sqlalchemy import inspect, text
import hashlib
import json
from datetime import datetime, timezone

# Create tables
models.Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    startup_event()
    yield


app = FastAPI(title="Chaoxing Homework Control Panel", lifespan=lifespan)


class AutogradeStaticFiles(StaticFiles):
    def __init__(self, *args, autograde_assets_dir: str, **kwargs):
        super().__init__(*args, **kwargs)
        self._autograde_assets_dir = autograde_assets_dir

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code != 404:
            return response
        if path.startswith("autograde-pro/assets/") and path.endswith(".js"):
            fallback = self._find_latest_asset("index-*.js")
            if fallback:
                return FileResponse(fallback, media_type="application/javascript")
        return response

    def _find_latest_asset(self, pattern: str) -> str | None:
        candidates = glob.glob(os.path.join(self._autograde_assets_dir, pattern))
        if not candidates:
            return None
        return max(candidates, key=os.path.getmtime)

# Static files (new frontend)
STATIC_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src", "static"))
AUTOGRADE_INDEX = os.path.join(STATIC_ROOT, "autograde-pro", "index.html")
AUTOGRADE_ASSETS = os.path.join(STATIC_ROOT, "autograde-pro", "assets")
app.mount(
    "/static",
    AutogradeStaticFiles(directory=STATIC_ROOT, autograde_assets_dir=AUTOGRADE_ASSETS),
    name="static",
)

# Include routers
app.include_router(auth.router)
app.include_router(config.router) 
app.include_router(tasks.router)
app.include_router(course_crawl.router)
app.include_router(autograde.router)
app.include_router(data_admin.router)
# app.include_router(views.router) # Future

def startup_event():
    db = database.SessionLocal()
    try:
        message = "服务重启导致任务中断"
        for model in (models.Task, models.CrawlJob):
            db.query(model).filter_by(status="running").update(
                {"status": "failed", "error_message": message, "end_time": datetime.now(timezone.utc)}
            )
        db.query(models.CrawlJobItem).filter_by(status="running").update(
            {"status": "failed", "last_error": message}
        )
        db.commit()

        # Create initial admin user
        admin_user = os.getenv("ADMIN_USER", "admin")
        admin_pass = os.getenv("ADMIN_PASSWORD", "admin")
        
        user = crud.get_user(db, admin_user)
        if not user:
            print(f"Creating initial admin user: {admin_user}")
            crud.create_user(db, schemas.UserCreate(username=admin_user, password=admin_pass))
        else:
            print(f"Admin user {admin_user} already exists.")
            
        # Seed configurations
        print("Seeding configurations...")
        config_loader.seed_configs(db)

        with engine.connect() as conn:
            columns = {column["name"] for column in inspect(conn).get_columns("assignments")}
            if "pending_count" not in columns:
                conn.execute(text("ALTER TABLE assignments ADD COLUMN pending_count INTEGER"))
                conn.commit()
            if "upload_status" not in columns:
                conn.execute(text("ALTER TABLE assignments ADD COLUMN upload_status TEXT"))
                conn.execute(text("UPDATE assignments SET upload_status = '未上传' WHERE upload_status IS NULL"))
                conn.commit()
            if "uploaded_at" not in columns:
                conn.execute(text("ALTER TABLE assignments ADD COLUMN uploaded_at DATETIME"))
                conn.commit()
            if "upload_error" not in columns:
                conn.execute(text("ALTER TABLE assignments ADD COLUMN upload_error TEXT"))
                conn.commit()

        results = db.query(models.CrawlResult).all()
        for result in results:
            try:
                payload = json.loads(result.payload_json)
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            if "graded" in payload:
                continue
            assignment = db.query(models.Assignment).filter(models.Assignment.id == result.assignment_id).first()
            payload["graded"] = bool(assignment and assignment.status == "graded")
            result.payload_json = json.dumps(payload, ensure_ascii=False)
            result.content_hash = hashlib.sha1(result.payload_json.encode("utf-8")).hexdigest()
        db.commit()
            
    finally:
        db.close()

@app.get("/")
async def root(request: Request):
    return FileResponse(AUTOGRADE_INDEX, media_type="text/html")

@app.get("/dashboard", dependencies=[Depends(dependencies.get_current_user)])
async def dashboard(request: Request):
    return FileResponse(AUTOGRADE_INDEX, media_type="text/html")
