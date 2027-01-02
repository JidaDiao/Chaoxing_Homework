from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List
from .. import crud, schemas, dependencies, models, database
from ..services.rubric_service import Conflict, NotFoundError
from ..services.task_manager import task_manager
from ..services.logger import task_logger
import asyncio
import io
import json
import os
import zipfile
from pathlib import Path
from ..config_provider import config_provider

router = APIRouter(
    prefix="/tasks",
    tags=["Tasks"],
    dependencies=[Depends(dependencies.get_current_user)]
)

@router.get("/", response_model=List[schemas.Task])
def list_tasks(skip: int = 0, limit: int = 20, db: Session = Depends(dependencies.get_db)):
    return db.query(models.Task).order_by(models.Task.start_time.desc()).offset(skip).limit(limit).all()


async def _start_task(db: Session, task_type: str, assignment_id: str | None, **options):
    try:
        return await task_manager.start_task(
            task_type, db, assignment_id=assignment_id, **options
        )
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/", response_model=schemas.Task, status_code=status.HTTP_202_ACCEPTED)
async def create_task(task: schemas.TaskCreate, db: Session = Depends(dependencies.get_db),
                      current_user=Depends(dependencies.get_current_user)):
    if task.type == "grade" and task.assignment_id:
        dependencies.require_admin(current_user)
    if task.auto_accept_oral and not task.auto_approve:
        raise HTTPException(422, "auto_accept_oral 需要 auto_approve")
    if (task.rubric_id or task.auto_approve) and (task.type != "grade" or not task.assignment_id):
        raise HTTPException(422, "评分标准参数仅限指定作业的批改任务")
    return await _start_task(
        db, task.type, task.assignment_id,
        auto_approve=task.auto_approve,
        auto_accept_oral=task.auto_accept_oral,
        rubric_id=task.rubric_id,
    )

@router.post("/{task_id}/cancel", response_model=schemas.Task)
async def cancel_task(task_id: str, db: Session = Depends(dependencies.get_db)):
    try:
        return await task_manager.cancel_task(task_id, db)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

@router.post("/{task_id}/resume", response_model=schemas.Task)
async def resume_task(task_id: str, db: Session = Depends(dependencies.get_db)):
    try:
        return await task_manager.resume_task(task_id, db)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

@router.post("/{task_id}/retry", response_model=schemas.Task)
async def retry_task(
    task_id: str,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    if task.type == "grade":
        dependencies.require_admin(current_user)
    if task.status == "running":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务正在运行中")
    meta = crud.get_task_meta(db, task_id)
    assignment_id = meta.assignment_id if meta else None
    options = {}
    saved = db.get(models.GradeRequest, task_id) if task.type == "grade" else None
    if saved:
        if not assignment_id:
            raise HTTPException(409, "原批改任务缺少作业信息")
        try:
            original = json.loads(saved.options_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(409, "原批改选项无效") from exc
        if not isinstance(original, dict):
            raise HTTPException(409, "原批改选项无效")
        # Revalidate the rubric on enqueue instead of copying an old version or fingerprint.
        keys = (
            "auto_approve", "auto_accept_oral", "rubric_id",
            "note", "batch_size", "concurrency",
        )
        options = {key: original[key] for key in keys if key in original}
    return await _start_task(db, task.type, assignment_id, **options)

@router.delete("/{task_id}")
def delete_task(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    if task.status == "running":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务运行中，无法删除")
    db.query(models.GradeRequest).filter_by(task_id=task_id).delete()
    db.query(models.TaskMeta).filter_by(task_id=task_id).delete()
    db.delete(task)
    db.commit()
    task_logger.remove_queue(task_id)
    return {"ok": True}

@router.get("/{task_id}/logs")
async def stream_logs(task_id: str):
    queue = task_logger.get_queue(task_id)
    if not queue:
        async def finished_generator():
            db = database.SessionLocal()
            try:
                task = db.query(models.Task).filter(models.Task.id == task_id).first()
                if task and task.log_path and Path(task.log_path).exists():
                    with open(task.log_path, "r", encoding="utf-8") as handle:
                        for line in handle:
                            yield f"data: {line.rstrip()}\n\n"
                else:
                    yield "data: [Task finished or not found]\n\n"
            finally:
                db.close()
        return StreamingResponse(finished_generator(), media_type="text/event-stream")

    async def event_generator():
        while True:
            # Check if task is still running/queue exists
            if not task_logger.get_queue(task_id):
                yield "data: [Task finished]\n\n"
                break
            
            try:
                # Wait for new log line with timeout to allow checking active status
                line = await asyncio.wait_for(queue.get(), timeout=1.0)
                yield f"data: {line}\n\n"
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
            except Exception as e:
                yield f"data: [Error reading logs: {e}]\n\n"
                break

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/{task_id}/logs/download")
def download_logs(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task or not task.log_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志不存在")
    log_path = Path(task.log_path)
    if not log_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志不存在")
    content = log_path.read_bytes()
    headers = {"Content-Disposition": f'attachment; filename="task-{task_id}.log"'}
    return StreamingResponse(io.BytesIO(content), media_type="text/plain", headers=headers)


@router.delete("/{task_id}/logs")
def clear_logs(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task or not task.log_path:
        task_logger.remove_queue(task_id)
        return {"ok": True}
    log_path = Path(task.log_path)
    if log_path.exists():
        log_path.write_text("", encoding="utf-8")
    task_logger.remove_queue(task_id)
    return {"ok": True}


def _resolve_grade_root(task_id: str) -> str:
    data_root = str(config_provider.get("data_root_dir", "./homework") or "./homework")
    task_root = os.path.join(data_root, "_tasks", task_id)
    if os.path.isdir(task_root):
        return task_root
    return data_root


def _collect_grade_files(root_dir: str) -> List[str]:
    allowed_ext = {".json", ".md", ".xls", ".xlsx"}
    files: List[str] = []
    if not os.path.isdir(root_dir):
        return files
    for dirpath, _dirnames, filenames in os.walk(root_dir):
        for filename in filenames:
            if Path(filename).suffix.lower() in allowed_ext:
                full_path = os.path.join(dirpath, filename)
                rel_path = os.path.relpath(full_path, root_dir)
                files.append(rel_path)
    return sorted(files)


@router.get("/{task_id}/results", response_model=schemas.TaskResult)
def get_task_results(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    job = crud.get_crawl_job(db, task_id)
    if job:
        templates = crud.list_import_templates_by_job(db, task_id)
        files = ["crawl_results.json"] + [template.filename for template in templates]
        return schemas.TaskResult(
            task_id=task_id,
            result_path=f"db://crawl_results/{task_id}",
            files=files,
        )
    data_root = _resolve_grade_root(task_id)
    files = _collect_grade_files(data_root)
    if not files:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="结果不存在")
    return schemas.TaskResult(task_id=task_id, result_path=data_root, files=files)


@router.get("/{task_id}/results/download")
def download_task_results(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    job = crud.get_crawl_job(db, task_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        if job:
            results = crud.list_crawl_results(db, task_id)
            payloads = []
            for result in results:
                try:
                    payload = json.loads(result.payload_json)
                except Exception:
                    payload = result.payload_json
                payloads.append(
                    {
                        "assignment_id": result.assignment_id,
                        "summary": result.summary,
                        "payload": payload,
                    }
                )
            archive.writestr(
                "crawl_results.json",
                json.dumps(payloads, ensure_ascii=False, indent=2),
            )
            templates = crud.list_import_templates_by_job(db, task_id)
            for template in templates:
                filename = template.filename or f"{template.assignment_id}.xls"
                archive.writestr(filename, bytes(template.content))
        else:
            data_root = _resolve_grade_root(task_id)
            files = _collect_grade_files(data_root)
            if not files:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="结果不存在")
            for rel_path in files:
                full_path = os.path.join(data_root, rel_path)
                archive.write(full_path, rel_path)
    buffer.seek(0)
    headers = {"Content-Disposition": f'attachment; filename=\"task-{task_id}-results.zip\"'}
    return StreamingResponse(buffer, media_type="application/zip", headers=headers)


@router.get("/{task_id}/progress", response_model=schemas.TaskProgress)
def get_task_progress(task_id: str, db: Session = Depends(dependencies.get_db)):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    job = crud.get_crawl_job(db, task_id)
    if job:
        items = crud.list_crawl_job_items(db, task_id)
        total = len(items)
        completed = sum(1 for item in items if item.status == "success")
        failed = sum(1 for item in items if item.status == "failed")
        done = completed + failed
        percent = (done / total * 100) if total else 0.0
        return schemas.TaskProgress(
            task_id=task_id,
            status=job.status,
            total=total,
            completed=done,
            percent=round(percent, 2),
            message=job.error_message,
        )
    progress = task_manager.get_progress(task_id)
    return schemas.TaskProgress(**progress)
