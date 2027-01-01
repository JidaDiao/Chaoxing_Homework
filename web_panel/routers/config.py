from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Dict, Any
from .. import crud, schemas, dependencies
import json

router = APIRouter(
    prefix="/configs",
    tags=["Configs"],
    dependencies=[Depends(dependencies.get_current_user)]
)

@router.get("/", response_model=Dict[str, List[schemas.Config]])
def read_configs(skip: int = 0, limit: int = 100, db: Session = Depends(dependencies.get_db)):
    configs = crud.get_configs(db, skip=skip, limit=limit)
    
    # Group by 'group'
    grouped_configs = {}
    for config in configs:
        # Deserialize value for response
        try:
            config.value = json.loads(config.value)
        except:
            pass # Keep as is if not valid JSON
            
        group = config.group
        if group not in grouped_configs:
            grouped_configs[group] = []
        grouped_configs[group].append(config)
        
    return grouped_configs

@router.put("/", response_model=List[schemas.Config])
def update_configs(updates: List[schemas.ConfigUpdate], db: Session = Depends(dependencies.get_db)):
    updated = crud.update_configs(db, updates)
    for config in updated:
        try:
            config.value = json.loads(config.value)
        except:
            pass
    return updated
