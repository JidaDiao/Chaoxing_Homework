from fastapi import APIRouter, Depends, Request
from ..dependencies import get_current_user
from fastapi.responses import FileResponse
import os

router = APIRouter(tags=["Autograde"])

STATIC_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "src", "static", "autograde-pro")
)


@router.get("/autograde")
async def autograde_index(request: Request):
    index_path = os.path.join(STATIC_DIR, "index.html")
    return FileResponse(index_path, media_type="text/html")


@router.get("/tasks/{task_id}", dependencies=[Depends(get_current_user)])
async def autograde_task_detail(request: Request, task_id: str):
    index_path = os.path.join(STATIC_DIR, "index.html")
    return FileResponse(index_path, media_type="text/html")
