"""One score snapshot for the panel, Excel writer and plagiarism review."""

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
from statistics import mean, median
import tempfile
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from fastapi import HTTPException
from .workspaces import workspace_lock
from .. import models
from grader.file_manager import FileManager
from core.homework import student_info
from .. import crud, schemas
from ..config_provider import config_provider
from .workspaces import child, latest_workspace


MANUAL = "manual_score_overrides.json"
BUCKETS = ("0-59", "60-69", "70-79", "80-89", "90-100")


def read_mapping(directory, filename):
    path = child(directory, filename)
    if not path.exists():
        return {}
    value = FileManager.import_json_file(str(path))
    if not isinstance(value, dict):
        raise ValueError("成绩数据格式异常")
    return value


def points(value):
    raw = value.get("score") if isinstance(value, dict) else value
    if isinstance(raw, bool):
        return None
    try:
        score = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return score if math.isfinite(score) else None


def summarize(students):
    values = [item.final_score for item in students if item.final_score is not None]
    histogram = [schemas.HistogramBucket(bucket=label) for label in BUCKETS]
    for value in values:
        histogram[sum(value >= start for start in (60, 70, 80, 90))].count += 1
    return schemas.AssignmentScoreSummary(
        scored_count=len(values),
        total_students=len(students),
        mean=round(mean(values), 2) if values else 0,
        median=median(values) if values else 0,
        max_score=max(values, default=0),
        min_score=min(values, default=0),
        manual_override_count=sum(item.is_manual_override for item in students),
        manual_review_count=sum(item.needs_manual_review for item in students),
        histogram=histogram,
    )


class ScoreBook:
    def __init__(self, db, assignment_id):
        self.directory = latest_workspace(db, assignment_id)
        self.result = None
        self.payload = {}
        self.original = {}
        self.normalized = {}
        self.manual = {}
        self.updated_at = None
        if not self.directory:
            return
        self.original = read_mapping(self.directory, "original_student_score.json")
        self.normalized = read_mapping(self.directory, "normalized_student_score.json")
        saved = read_mapping(self.directory, MANUAL)
        self.manual = saved.get("overrides") if saved else {}
        if not isinstance(self.manual, dict) or any(
            not isinstance(entry, dict) or (score := points(entry)) is None or not 0 <= score <= 100
            for entry in self.manual.values()
        ):
            raise ValueError("人工成绩文件格式异常")
        self.updated_at = saved.get("updated_at")
        if not self.updated_at:
            timestamps = [
                path.stat().st_mtime
                for path in (
                    self.directory / "original_student_score.json",
                    self.directory / "normalized_student_score.json",
                )
                if path.is_file()
            ]
            if timestamps:
                self.updated_at = datetime.fromtimestamp(max(timestamps), timezone.utc)
        self.result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
        self.payload = (
            json.loads(self.result.payload_json)
            if self.result
            else read_mapping(self.directory, "answer.json")
        )
        if not isinstance(self.payload, dict):
            raise ValueError("答卷格式异常")
        self.payload.setdefault("学生回答", {})
        self.payload.setdefault("student_meta", {})
        for key in ("学生回答", "student_meta"):
            rows = self.payload[key]
            if not isinstance(rows, dict) or any(not isinstance(row, dict) for row in rows.values()):
                raise ValueError("学生信息格式异常")
        if self.result is None:
            # Legacy directories can have answer.json without a live crawl row.
            for name, entry in self.manual.items():
                if entry.get("clear_manual_review"):
                    self._clear_review(name)

    @property
    def names(self):
        return sorted(
            set(self.payload.get("学生回答", {}))
            | self.original.keys()
            | self.normalized.keys()
            | self.manual.keys()
        )

    def student(self, name):
        original = self.original.get(name)
        normalized = self.normalized.get(name)
        override = self.manual.get(name, {})
        raw, scaled, manual = map(points, (original, normalized, override))
        final = next((v for v in (manual, scaled, raw) if v is not None), None)
        details = [d for d in (override, normalized, original) if isinstance(d, dict)]
        comment = override.get("scoring_criteria")
        if comment is None:
            comment = next((d["scoring_criteria"] for d in details if d.get("scoring_criteria")), None)
        info = student_info(self.payload, name)
        sid = info["student_id"] or next((d["student_id"] for d in details if d.get("student_id")), None)
        needs_review = info["needs_manual_review"] or (
            not override.get("clear_manual_review") and any(d.get("needs_manual_review") for d in details)
        )
        flags = []
        if final == 0:
            flags.append("zero_score")
        if final is not None and final < 60:
            flags.append("low_outlier")
        if final is not None and final >= 90:
            flags.append("high_outlier")
        if needs_review:
            flags.append("needs_manual_review")
        return schemas.StudentScoreItem(
            name=name,
            student_id=str(sid) if sid is not None else None,
            original_score=raw,
            question_scores=original.get("question_scores") if isinstance(original, dict) else None,
            normalized_score=scaled,
            manual_score=manual,
            final_score=final,
            scoring_criteria=comment,
            has_attachment=info["has_attachment"] or any(d.get("has_attachment") for d in details),
            needs_manual_review=needs_review,
            is_manual_override=manual is not None,
            updated_at=override.get("updated_at"),
            anomalies=flags,
        )

    def response(self, assignment):
        students = [self.student(name) for name in self.names]
        summary = summarize(students)
        return schemas.AssignmentScoresResponse(
            assignment_id=assignment.id,
            assignment_title=assignment.title,
            has_scores=bool(self.original or self.normalized or self.manual),
            students=students,
            summary=summary,
            updated_at=self.updated_at,
        )

    def values(self):
        return {
            row.name: row.final_score for row in map(self.student, self.names) if row.final_score is not None
        }

    def write_template(self, directory, adjusted=None):
        grades = {}
        for row in map(self.student, self.names):
            if row.needs_manual_review or row.final_score is None:
                continue
            grades[row.name] = {
                "score": adjusted[row.name] if adjusted is not None else row.final_score,
                "student_id": row.student_id,
                "scoring_criteria": row.scoring_criteria,
                "clear_comment": row.scoring_criteria == "",
            }
        if not grades:
            return
        written = FileManager.save_grades(
            grades,
            base_dir=str(directory),
            student_meta=self.payload["student_meta"],
            write_grading_comments=config_provider.get("write_grading_comments", True),
        )
        if (self.manual.keys() & grades.keys()) - written.keys():
            raise ValueError("人工调分的学生无法唯一匹配模板，请核对姓名和学号")

    def _clear_review(self, name):
        meta = self.payload["student_meta"].setdefault(name, {})
        meta["needs_manual_review"] = False
        meta.pop("grading_review", None)
        for answer in (self.payload["学生回答"].get(name) or {}).values():
            if isinstance(answer, dict):
                answer["needs_manual_review"] = False
                if answer.get("has_attachment") or answer.get("attachments"):
                    answer["attachment_reviewed"] = True

    def save(self, db, overrides, assignment):
        self.updated_at = datetime.now(timezone.utc).isoformat()
        for item in overrides:
            entry = self.manual.setdefault(item.name, {})
            entry.update(score=item.score, updated_at=self.updated_at)
            if item.scoring_criteria is not None:
                entry["scoring_criteria"] = item.scoring_criteria
            if item.clear_manual_review:
                entry["clear_manual_review"] = True
                self._clear_review(item.name)
        if self.result and any(item.clear_manual_review for item in overrides):
            self.result.payload_json = json.dumps(self.payload, ensure_ascii=False)
            self.result.content_hash = hashlib.sha1(self.result.payload_json.encode()).hexdigest()
        response = self.response(assignment)
        db.flush()
        # Stage both files on the same filesystem. A failed Excel write must not
        # publish the override. Restore previous files on replace/commit failure.
        with tempfile.TemporaryDirectory(dir=self.directory) as tmp:
            staging = Path(tmp)
            target = child(self.directory, MANUAL)
            pending = staging / MANUAL
            FileManager.save_json_file({"updated_at": self.updated_at, "overrides": self.manual}, pending)
            files = []
            if list(self.directory.glob("*.xls")):
                template = self.template_path(db, assignment.id)
                shutil.copyfile(template, staging / template.name)
                self.write_template(staging)
                files.append(template)
            files.append(target)
            published = []
            try:
                for path in files:
                    backup = staging / (path.name + ".bak")
                    if path.exists():
                        shutil.copyfile(path, backup)
                    os.replace(staging / path.name, path)
                    published.append((path, backup))
                db.commit()
            except Exception:
                db.rollback()
                for path, backup in reversed(published):
                    if backup.exists():
                        os.replace(backup, path)
                    else:
                        path.unlink(missing_ok=True)
                raise
        return response

    def template_path(self, db, assignment_id):
        template = crud.get_import_template_by_assignment(db, assignment_id)
        candidates = sorted(self.directory.glob("*.xls"))
        if template and template.filename:
            preferred = child(self.directory, template.filename)
            if preferred in candidates:
                return preferred
        if len(candidates) > 1:
            candidates = [path for path in candidates if assignment_id in path.name]
        if len(candidates) != 1:
            raise ValueError("无法确定唯一的批改模板")
        return child(self.directory, candidates[0].name)


def _assignment(db, assignment_id):
    assignment = db.get(models.Assignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "作业不存在")
    return assignment


def read_scores(db, assignment_id):
    with workspace_lock:
        assignment = _assignment(db, assignment_id)
        try:
            return ScoreBook(db, assignment_id).response(assignment)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "无法读取成绩，请检查批改目录和答卷格式") from exc


def update_scores(db, assignment_id, body):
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
