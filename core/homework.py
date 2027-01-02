"""Shared answer.json conventions for the crawler, panel and grader."""

import re
import unicodedata


def has_answer_body(answer):
    return any(str(t).strip() for t in answer.get("text") or []) or bool(answer.get("images"))


def attachment_info(answers, *, respect_review=False):
    attachments = []
    has_attachment = manual = False
    for answer in answers.values():
        if not isinstance(answer, dict):
            continue
        files = answer.get("attachments") or []
        attachments.extend(item for item in files if isinstance(item, dict))
        attached = bool(files or answer.get("has_attachment"))
        has_attachment |= attached
        reviewed = respect_review and answer.get("attachment_reviewed") is True
        manual |= bool(answer.get("needs_manual_review") or (attached and not reviewed and not has_answer_body(answer)))
    return dict(has_attachment=has_attachment, needs_manual_review=manual, attachments=attachments)


def student_info(payload, name):
    meta = (payload.get("student_meta") or {}).get(name) or {}
    answers = payload["学生回答"].get(name)
    info = attachment_info(answers if isinstance(answers, dict) else {}, respect_review=True)
    info["needs_manual_review"] |= bool(meta.get("grading_review"))
    info["student_id"] = meta.get("student_id")
    for flag in ("has_attachment", "needs_manual_review"):
        info[flag] |= bool(meta.get(flag))
    return info


def _stem(question):
    stem = question.get("题干") or {}
    text = "".join(stem.get("text") or [])
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"^\s*\d+\s*[.、]\s*", "", text)
    return re.sub(r"\s+", "", text) or tuple(stem.get("images") or [])


def align_question(questions, question, used):
    """Use stable IDs first, fall back to the stem if either source lacks an ID."""
    qid = question.get("question_id")
    if qid:
        for key, old in questions.items():
            if key not in used and old.get("question_id") == qid:
                return key
    stem = _stem(question)
    for key, old in questions.items():
        if key in used or (qid and old.get("question_id")):
            continue
        if stem and _stem(old) == stem:
            if qid:
                old.update(question)
            return key
    index = len(questions) + 1
    while f"题目{index}" in questions:
        index += 1
    key = f"题目{index}"
    questions[key] = question
    return key


def merge_results(existing, incoming):
    """Align a partial crawl to the previous question order, retaining the new template."""
    questions = dict(existing.get("题目") or {})
    mapping = {}
    for key, question in (incoming.get("题目") or {}).items():
        mapping[key] = align_question(questions, question, mapping.values())
    answers = dict(existing.get("学生回答") or {})
    meta = dict(existing.get("student_meta") or {})
    # A newly enrolled namesake can change the display key of a previous student.
    previous_ids = {m["student_id"]: k for k, m in meta.items() if m.get("student_id")}
    for name, entries in incoming["学生回答"].items():
        sid = incoming.get("student_meta", {}).get(name, {}).get("student_id")
        previous = previous_ids.get(sid)
        if previous and previous != name:
            answers.pop(previous, None)
            meta.pop(previous, None)
        answers[name] = {mapping.get(k, k): v for k, v in entries.items()}
        meta[name] = incoming.get("student_meta", {}).get(name, {})
    return {**existing, **incoming, "题目": questions, "学生回答": answers, "student_meta": meta}


def normalize_plain_text_answer(answer):
    """Only normalize line endings. Even indentation can change code behaviour."""
    if isinstance(answer, dict):
        answer = answer.get("text")
    if isinstance(answer, list):
        answer = "\n".join(answer)
    return (answer or "").replace("\r\n", "\n").replace("\r", "\n")


def question_keys(payload):
    """Stable order also supplies the key translation when reusing a parallel class."""
    from urllib.parse import urlsplit

    def images(urls):
        return [(u.hostname or "", u.path) for u in map(urlsplit, urls or [])]

    keys = {}
    for key, question in payload["题目"].items():
        if question.get("is_objective"):
            continue
        stem = question.get("题干") or {}
        points = question.get("max_score")
        keys[key] = (
            _stem({"题干": {"text": stem.get("text")}}) or "",
            images(stem.get("images")), images(question.get("correct_images")),
            "" if points is None else str(float(points)),
        )
    return dict(sorted(keys.items(), key=lambda item: (item[1], item[0])))


def compute_question_fingerprint(payload):
    import hashlib
    import json

    canonical = json.dumps(list(question_keys(payload).values()), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()
