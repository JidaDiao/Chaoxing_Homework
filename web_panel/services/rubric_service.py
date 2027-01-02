"""Shared two-phase review. A grading job consumes a frozen, validated snapshot."""

from datetime import datetime, timezone
import json

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from core.homework import compute_question_fingerprint, question_keys
from grader.consistent import dumps
from grader.grading_plan import GradingPlan
from grader.rubric_schema import (
    StructuredRubric,
    question_limits,
    render_rubric_markdown,
)
from grader.score_processor_v2 import ScoreProcessorV2
from grader.submission_analyzer import analyze_submissions
from .. import models, crud, schemas
from .assignment_stats import latest_results

Row = models.GradingRubric


class NotFoundError(Exception):
    """The requested assignment does not exist."""


class Conflict(RuntimeError):
    pass


class ConfirmationRequired(Conflict):
    pass


def read_payload(db, assignment_id):
    result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
    if not result:
        raise Conflict("作业尚未爬取")
    try:
        payload = json.loads(result.payload_json)
        if not (
            isinstance(payload, dict)
            and isinstance(payload.get("学生回答"), dict)
            and isinstance(payload.get("题目"), dict)
            and payload["题目"]
        ):
            raise ValueError()
        return payload
    except (TypeError, ValueError) as exc:
        raise Conflict("答卷或题目信息缺失") from exc


def _identities(db, ids):
    return {
        key: (compute_question_fingerprint(payload), list(question_keys(payload)))
        for key, payload in latest_results(db, ids, questions_only=True)
        if payload["题目"]
    }


def badges(db, ids):
    """Three queries for a page, with no answer bodies, rubric text or anchor payloads."""
    courses = dict(
        db.query(models.Assignment.id, models.CourseClass.course_id)
        .join(models.CourseClass)
        .filter(models.Assignment.id.in_(ids))
        .all()
    )
    rows = (
        db.query(
            Row.assignment_id,
            Row.id,
            Row.course_id,
            Row.question_fingerprint,
            Row.status,
            func.json_extract(Row.precheck_json, "$.question_order").label(
                "question_order"
            ),
        )
        .join(models.Assignment, Row.assignment_id == models.Assignment.id)
        .join(models.CourseClass, models.Assignment.class_id == models.CourseClass.id)
        .filter(
            Row.course_id.in_(set(courses.values())),
            Row.course_id == models.CourseClass.course_id,
        )
        .order_by(Row.updated_at.desc())
        .all()
    )
    identities = _identities(db, {*ids, *(r.assignment_id for r in rows)})
    by_id, locked = {}, {}
    for r in rows:
        if identities.get(r.assignment_id) != (
            r.question_fingerprint,
            json.loads(r.question_order),
        ):
            continue
        by_id[r.assignment_id] = r
        if r.status == "locked":
            locked.setdefault((r.course_id, r.question_fingerprint), []).append(r.id)
    result = {
        key: {"status": "none", "rubric_id": None, "reusable_id": None} for key in ids
    }
    for key in ids:
        fp, keys = identities.get(key, (None, []))
        row = by_id.get(key)
        if row:
            result[key].update(status=row.status, rubric_id=row.id)
        if keys:
            options = locked.get((courses.get(key), fp), [])
            candidate = next((rid for rid in options if not row or row.id != rid), None)
            result[key]["reusable_id"] = candidate
            if candidate and not row:
                result[key]["status"] = "reusable"
    return result


def _snapshot(row):
    return {
        "id": row.id,
        "course_id": row.course_id,
        "assignment_id": row.assignment_id,
        "title": row.title,
        "question_fingerprint": row.question_fingerprint,
        "status": row.status,
        "teacher_note": row.teacher_note,
        "question_notes": json.loads(row.question_notes_json),
        "rubric": json.loads(row.rubric_json),
        "rubric_markdown": row.rubric_markdown,
        "anchors": json.loads(row.anchors_json),
        "common_patterns": json.loads(row.ai_patterns_json),
        "precheck": json.loads(row.precheck_json),
        "source_rubric_id": row.source_rubric_id,
        "updated_at": row.updated_at.isoformat(),
        "created_at": row.created_at.isoformat(),
    }


def _generate(payload, note, notes, decisions):
    from .task_manager import ConfigWrapper

    config = ConfigWrapper()
    processor = ScoreProcessorV2.for_rubric(config)
    return processor.prepare_rubric_draft(
        payload, note, notes, config.llm_prepare_sample_count, decisions
    )


def _signals(stats, patterns):
    """Keep locally detected risks visible even if the model missed them."""
    for qid, q in stats["questions"].items():
        findings = []
        if q["abnormal_blank"]:
            findings.append(
                (
                    "blank",
                    "suspected_oral_rule",
                    "异常空白率，疑似口头免做",
                    q["blank_count"],
                    "核对是否免做",
                )
            )
        if q["format_deviation"]:
            findings.append(
                (
                    "image",
                    "suspected_oral_rule",
                    "大量仅交截图",
                    q["image_only_count"],
                    "核对是否接受截图",
                )
            )
        if q["conflicts"]:
            findings.append(
                (
                    "conflict",
                    "stem_ref_conflict",
                    "题干参考冲突 " + "、".join(q["conflicts"]),
                    stats["student_count"],
                    "请明确参数",
                )
            )
        for code, kind, desc, count, suggestion in findings:
            pid = f"scan:{code}:{qid}"
            patterns.append(
                dict(
                    id=pid,
                    qid=qid,
                    type=kind,
                    description=desc,
                    affected_count=count,
                    affected_ratio=count / (stats["student_count"] or 1),
                    suggestion=suggestion,
                    decision="pending",
                )
            )


def _alerts(data):
    return [
        qid
        for qid, stats in data["precheck"]["questions"].items()
        if stats["abnormal_blank"]
        and data["rubric"]["questions"][qid]["grading_mode"] == "standard"
    ]


def _accepted_blank_mode(question):
    mode = question["grading_mode"]
    return "skipped_full_credit" if mode == "standard" else mode


class RubricService:
    def __init__(self, db, assignment_id):
        self.db = db
        self.assignment = db.get(models.Assignment, assignment_id)
        if not self.assignment:
            raise NotFoundError("作业不存在")
        group = db.get(models.CourseClass, self.assignment.class_id)
        if not group:
            raise Conflict("作业班级缺失")
        self.course = group.course_id
        self.payload = read_payload(db, assignment_id)
        self.fp = compute_question_fingerprint(self.payload)
        self.stats = analyze_submissions(self.payload)
        self.limits = question_limits(GradingPlan(self.payload))
        self.row = db.query(Row).filter_by(assignment_id=assignment_id).one_or_none()

    def _matches(self):
        return (
            self.row
            and self.row.question_fingerprint == self.fp
            and self.row.course_id == self.course
            and json.loads(self.row.precheck_json)["question_order"]
            == self.stats["question_order"]
        )

    def _candidates(self):
        if not self.limits:
            return []
        rows = (
            self.db.query(Row, models.CourseClass.name)
            .join(models.Assignment, Row.assignment_id == models.Assignment.id)
            .join(
                models.CourseClass, models.Assignment.class_id == models.CourseClass.id
            )
            .filter(
                Row.course_id == self.course,
                models.CourseClass.course_id == self.course,
                Row.question_fingerprint == self.fp,
                Row.status == "locked",
                Row.assignment_id != self.assignment.id,
            )
            .order_by(Row.updated_at.desc())
            .all()
        )

        if not rows:
            return []
        current = _identities(self.db, [r.assignment_id for r, _ in rows])
        return [
            (r, name)
            for r, name in rows
            if current.get(r.assignment_id)
            == (self.fp, json.loads(r.precheck_json)["question_order"])
        ]

    def show(self):
        result = (
            _snapshot(self.row)
            if self._matches()
            else {
                "id": None,
                "assignment_id": self.assignment.id,
                "course_id": self.course,
                "status": "none",
                "title": self.assignment.title,
                "question_fingerprint": self.fp,
            }
        )
        result["precheck"] = self.stats
        result["oral_rule_alert"] = _alerts(result) if result["id"] else []
        result["parallel"] = [
            {
                "id": r.id,
                "assignment_id": r.assignment_id,
                "class_name": name,
                "title": r.title,
                "precheck": json.loads(r.precheck_json),
            }
            for r, name in self._candidates()
        ]
        return result

    def _version(self, expected):
        if expected and (not self.row or expected != self.row.updated_at.isoformat()):
            raise Conflict("标准已更新，请刷新")

    def _save(self, data, status="draft"):
        rubric = StructuredRubric.model_validate(data["rubric"]).check_limits(
            self.limits
        )
        if data["question_notes"].keys() - self.limits.keys():
            raise ValueError("补充说明题号不符")
        row = self.row or Row(assignment_id=self.assignment.id)
        row.question_fingerprint, row.course_id, row.title = (
            self.fp,
            self.course,
            self.assignment.title,
        )
        row.teacher_note = data["teacher_note"]
        row.question_notes_json = dumps(data["question_notes"])
        row.precheck_json = dumps(self.stats)
        row.ai_patterns_json = dumps(data["common_patterns"])
        row.rubric_json = rubric.model_dump_json()
        row.rubric_markdown = render_rubric_markdown(rubric)
        row.anchors_json = dumps(data["anchors"])
        row.status = status
        row.source_rubric_id = data.get("source_rubric_id")
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self.db.add(row)
        try:
            self.db.flush()
            if read_payload(self.db, self.assignment.id) != self.payload:
                raise Conflict("答卷已变化，请刷新")
            self.db.commit()
        except (IntegrityError, StaleDataError) as exc:
            self.db.rollback()
            raise Conflict("标准已更新，请刷新") from exc
        except Exception:
            self.db.rollback()
            raise
        self.row = row
        return self.show()

    def _clone(self, source):
        payload = read_payload(self.db, source.assignment_id)
        if compute_question_fingerprint(payload) != self.fp:
            raise Conflict("来源作业题目已变化")
        mapping = dict(
            zip(question_keys(payload), question_keys(self.payload), strict=True)
        )
        data = _snapshot(source)

        def remap(items):
            return {mapping[k]: v for k, v in items.items()}

        data["question_notes"] = remap(data["question_notes"])
        data["rubric"]["questions"] = remap(data["rubric"]["questions"])
        for anchor in data["anchors"]:
            for key in ("answers", "questions"):
                anchor[key] = remap(anchor[key])
        data["common_patterns"] = [
            dict(p, qid=mapping[p["qid"]])
            for p in data["common_patterns"]
            if p["decision"] == "accepted" and not p["id"].startswith("scan:")
        ]
        _signals(self.stats, data["common_patterns"])
        data["source_rubric_id"] = source.id
        return data

    def prepare(self, body):
        self._version(body.expected_updated_at)
        if self._matches() and self.row.status == "locked":
            if body.model_dump(exclude_defaults=True):
                raise Conflict("请先解锁")
            return self.show()
        current = _snapshot(self.row) if self._matches() else {}
        if body.reuse_from or body.reuse_parallel:
            sources = [
                row
                for row, _ in self._candidates()
                if not body.reuse_from or row.id == body.reuse_from
            ]
            if not sources:
                raise Conflict("没有同课程同题的已锁定标准")
            data = self._clone(sources[0])
            self._notes(data, body)
            return self._save(data)
        if (
            current
            and not body.regenerate
            and body.teacher_note is None
            and body.question_notes is None
        ):
            return self.show()
        data = current or {
            "teacher_note": "",
            "question_notes": {},
            "common_patterns": [],
        }
        self._notes(data, body)
        self._regenerate(data)
        return self._save(data)

    def _notes(self, data, body):
        if body.teacher_note is not None:
            data["teacher_note"] = body.teacher_note
        data["question_notes"].update(body.question_notes or {})
        if data["question_notes"].keys() - self.limits.keys():
            raise ValueError("补充说明题号不符")

    def _regenerate(self, data):
        decisions = [p for p in data["common_patterns"] if p["decision"] != "pending"]
        previous = data.get("rubric", {}).get("questions", {})
        generated = _generate(
            self.payload, data["teacher_note"], data["question_notes"], decisions
        )
        data.update(generated)
        patterns = data["common_patterns"]
        _signals(self.stats, patterns)
        for old in decisions:
            for pattern in patterns:
                if (old["qid"], old["type"], old["description"]) == (
                    pattern["qid"],
                    pattern["type"],
                    pattern["description"],
                ):
                    pattern["decision"] = old["decision"]
                    break
            else:
                if not any(p["id"] == old["id"] for p in patterns):
                    patterns.append(old)
        for pattern in patterns:
            if (
                pattern["id"].startswith("scan:blank:")
                and pattern["decision"] == "accepted"
            ):
                qid = pattern["qid"]
                question = data["rubric"]["questions"][qid]
                question["grading_mode"] = _accepted_blank_mode(
                    previous.get(qid, question)
                )
        data["source_rubric_id"] = None

    def update(self, body):
        self._version(body.expected_updated_at)
        if not self._matches() or self.row.status != "draft":
            raise Conflict("请先生成草稿或解锁")
        data = _snapshot(self.row)
        self._notes(data, body)
        accept, reject = set(body.accept_patterns), set(body.reject_patterns)
        if accept & reject or (accept | reject) - {
            p["id"] for p in data["common_patterns"]
        }:
            raise ValueError("共性编号无效或决策冲突")
        previous = data["rubric"]["questions"]
        if body.rubric is not None:
            if body.regenerate:
                raise ValueError("不能同时替换标准与重新生成")
            data["rubric"] = body.rubric.check_limits(self.limits).model_dump()
        for p in data["common_patterns"]:
            if p["id"] in accept | reject:
                p["decision"] = "accepted" if p["id"] in accept else "rejected"
                if p["id"].startswith("scan:blank:"):
                    question = data["rubric"]["questions"][p["qid"]]
                    if p["id"] in reject:
                        question["grading_mode"] = "standard"
                    elif question["grading_mode"] == "standard":
                        question["grading_mode"] = _accepted_blank_mode(
                            previous[p["qid"]]
                        )
        if body.regenerate:
            self._regenerate(data)
        return self._save(data)

    def transition(self, status, expected=None, *, automatic=False, accept_oral=False):
        self._version(expected)
        if not self._matches():
            raise Conflict("请先生成草稿")
        if self.row.status == status:
            return self.show()
        data = _snapshot(self.row)
        if automatic:
            for p in data["common_patterns"]:
                if p["decision"] == "pending" and p["type"] == "acceptable_variant":
                    p["decision"] = "accepted"
            for key, stats in self.stats["questions"].items():
                if stats["abnormal_blank"]:
                    for p in data["common_patterns"]:
                        if p["qid"] == key and p["type"] == "suspected_oral_rule":
                            p["decision"] = (
                                "accepted"
                                if accept_oral and p["id"].startswith("scan:blank:")
                                else "rejected"
                            )
                    data["rubric"]["questions"][key]["grading_mode"] = (
                        "skipped_full_credit" if accept_oral else "standard"
                    )
        return self._save(data, status)

    def for_grading(
        self, rubric_id=None, auto_approve=False, auto_accept_oral=False, note=None
    ):
        if auto_accept_oral and not auto_approve:
            raise ValueError("auto_accept_oral 需要 auto_approve")
        if rubric_id and (not self._matches() or self.row.id != rubric_id):
            raise Conflict("标准不属于当前作业或题目已变化")
        if self._matches() and self.row.status == "locked":
            if note is not None and note != self.row.teacher_note:
                raise Conflict("修改补充说明需先解锁")
            return self.show()
        if not auto_approve:
            raise ConfirmationRequired("请先审阅并锁定评分标准")
        self.prepare(schemas.RubricPrepare(teacher_note=note))
        return self.transition("locked", automatic=True, accept_oral=auto_accept_oral)
