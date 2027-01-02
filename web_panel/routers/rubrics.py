from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from grader.score_processor_v2 import GradingError
from .. import dependencies, schemas
from ..services.rubric_service import Conflict, NotFoundError, RubricService, badges


router = APIRouter(
    tags=["Rubrics"], dependencies=[Depends(dependencies.get_current_user)]
)
PATH = "/assignments/{assignment_id}/rubric"
admin = [Depends(dependencies.require_admin)]


def service(assignment_id: str, db: Session = Depends(dependencies.get_db)):
    try:
        yield RubricService(db, assignment_id)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except GradingError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/assignments/rubric-statuses")
def statuses(
    assignment_ids: list[str] = Query(min_length=1, max_length=500),
    db: Session = Depends(dependencies.get_db),
) -> dict[str, schemas.RubricBadge]:
    return badges(db, assignment_ids)


@router.get(
    PATH, response_model=schemas.RubricResponse, response_model_exclude_unset=True
)
def show(rubrics=Depends(service)):
    return rubrics.show()


@router.post(
    PATH + "/prepare",
    dependencies=admin,
    response_model=schemas.RubricResponse,
    response_model_exclude_unset=True,
)
def prepare(
    body: schemas.RubricPrepare = schemas.RubricPrepare(), rubrics=Depends(service)
):
    return rubrics.prepare(body)


@router.put(
    PATH,
    dependencies=admin,
    response_model=schemas.RubricResponse,
    response_model_exclude_unset=True,
)
def update(body: schemas.RubricUpdate, rubrics=Depends(service)):
    return rubrics.update(body)


@router.post(
    PATH + "/lock",
    dependencies=admin,
    response_model=schemas.RubricResponse,
    response_model_exclude_unset=True,
)
def lock(
    body: schemas.RubricTransition = schemas.RubricTransition(),
    rubrics=Depends(service),
):
    return rubrics.transition("locked", body.expected_updated_at)


@router.post(
    PATH + "/unlock",
    dependencies=admin,
    response_model=schemas.RubricResponse,
    response_model_exclude_unset=True,
)
def unlock(
    body: schemas.RubricTransition = schemas.RubricTransition(),
    rubrics=Depends(service),
):
    return rubrics.transition("draft", body.expected_updated_at)
