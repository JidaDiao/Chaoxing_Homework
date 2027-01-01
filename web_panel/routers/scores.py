from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .. import dependencies, models, schemas
from ..services.scores import ScoreBook
from ..services.workspaces import workspace_lock


router = APIRouter(tags=["Scores"])
PATH = "/assignments/{assignment_id}/scores"


def _assignment(db, assignment_id):
    assignment = db.get(models.Assignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "作业不存在")
    return assignment


@router.get(PATH, dependencies=[Depends(dependencies.get_current_user)])
def read_scores(
    assignment_id: str, db: Session = Depends(dependencies.get_db)
) -> schemas.AssignmentScoresResponse:
    with workspace_lock:
        assignment = _assignment(db, assignment_id)
        try:
            return ScoreBook(db, assignment_id).response(assignment)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "无法读取成绩，请检查批改目录和答卷格式") from exc


@router.put(PATH, dependencies=[Depends(dependencies.require_admin)])
def update_scores(
    assignment_id: str,
    body: schemas.ScoreUpdate,
    db: Session = Depends(dependencies.get_db),
) -> schemas.AssignmentScoresResponse:
    with workspace_lock:
        try:
            if db.get_bind().dialect.name == "sqlite":
                db.execute(text("BEGIN IMMEDIATE"))
            assignment = _assignment(db, assignment_id)
            book = ScoreBook(db, assignment_id)
            if not book.directory:
                raise HTTPException(400, "没有成功批改的工作目录")
            names = {item.name for item in body.overrides}
            if len(names) != len(body.overrides) or names.difference(book.names):
                raise HTTPException(422, "学生不存在或姓名重复")
            return book.save(db, body.overrides, assignment)
        except HTTPException:
            raise
        except (ValueError, OSError, SQLAlchemyError) as exc:
            raise HTTPException(409, "成绩保存失败，请检查答卷、文件及模板匹配情况") from exc
        finally:
            db.rollback()
