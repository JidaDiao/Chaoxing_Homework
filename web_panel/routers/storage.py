from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import dependencies, schemas
from ..services.storage_manager import inspect_storage

router = APIRouter(prefix="/storage", tags=["Storage"])


@router.get("/stats", dependencies=[Depends(dependencies.get_current_user)])
def stats(db: Session = Depends(dependencies.get_db)) -> schemas.StorageStats:
    return inspect_storage(db)


@router.post("/cleanup", dependencies=[Depends(dependencies.require_admin)])
def cleanup(
    body: schemas.StorageCleanupRequest, db: Session = Depends(dependencies.get_db)
) -> schemas.StorageCleanupResult:
    try:
        return inspect_storage(db, body)
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "清理中断，请刷新存储统计并重新预览") from exc
