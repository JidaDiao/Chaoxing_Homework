from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import crud, schemas, dependencies

router = APIRouter(prefix="/configs", tags=["Configs"], dependencies=[Depends(dependencies.get_current_user)])


def _public(config) -> schemas.Config:
    item = schemas.Config.model_validate(config)
    value = crud.config_value(config)
    item.is_secret = config.key in crud.SECRET_KEYS
    item.configured = item.is_secret and bool(value)
    item.value = (crud.MASK if item.configured else "") if item.is_secret else value
    return item


@router.get("/")
def read_configs(
    skip: int = 0, limit: int = 100, db: Session = Depends(dependencies.get_db)
) -> dict[str, list[schemas.Config]]:
    groups = {}
    for config in crud.get_configs(db, skip=skip, limit=limit):
        groups.setdefault(config.group, []).append(_public(config))
    return groups


@router.put("/")
def update_configs(
    updates: list[schemas.ConfigUpdate], db: Session = Depends(dependencies.get_db)
) -> list[schemas.Config]:
    for item in updates:
        if item.key in crud.SECRET_KEYS and not isinstance(item.value, str):
            raise HTTPException(422, "Secret must be a string")
        if item.key == "write_grading_comments" and not isinstance(item.value, bool):
            raise HTTPException(422, "Expected a boolean")
    return [_public(config) for config in crud.update_configs(db, updates)]
