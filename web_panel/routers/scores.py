from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import dependencies, schemas
from ..services import scores


router = APIRouter(tags=["Scores"])
PATH = "/assignments/{assignment_id}/scores"


@router.get(PATH, dependencies=[Depends(dependencies.get_current_user)])
def read_scores(
    assignment_id: str, db: Session = Depends(dependencies.get_db)
) -> schemas.AssignmentScoresResponse:
    return scores.read_scores(db, assignment_id)


@router.put(PATH, dependencies=[Depends(dependencies.require_admin)])
def update_scores(
    assignment_id: str,
    body: schemas.ScoreUpdate,
    db: Session = Depends(dependencies.get_db),
) -> schemas.AssignmentScoresResponse:
    return scores.update_scores(db, assignment_id, body)
