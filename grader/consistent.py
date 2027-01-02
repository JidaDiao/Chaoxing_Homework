"""Build a deterministic set of grading requests before launching worker threads."""

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context

from core.homework import normalize_plain_text_answer
from .message_builder import MessageBuilder
from .rubric_schema import CommonPatternItem, StructuredRubric
from .llm_validation import validate_questions, summarize_questions


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def student_content(name, answers):
    parts = [{"type": "text", "text": f"学生 {name}"}]
    urls = []
    for qid, answer in answers.items():
        parts.append(
            {
                "type": "text",
                "text": dumps(
                    {"qid": qid, "answer": normalize_plain_text_answer(answer)}
                ),
            }
        )
        for url in answer.get("images") or []:
            parts.append(
                {
                    "type": "image_placeholder",
                    "image_url": url,
                    "image_id": len(urls) + 1,
                }
            )
            urls.append(url)
    return MessageBuilder._resolve_images(parts, urls, "答图")


def parse_draft(data, limits, precheck, anchors):
    rubric = StructuredRubric.model_validate(data["rubric"]).check_limits(limits)
    for question in rubric.questions.values():
        # A model proposal cannot change the weighting or exempt a question.
        question.grading_mode = "standard"
    patterns = [CommonPatternItem.model_validate(p) for p in data["common_patterns"]]
    if len({p.id for p in patterns}) != len(patterns):
        raise ValueError("共性编号重复")
    count = precheck["student_count"]
    for p in patterns:
        if p.id.startswith("scan:"):
            raise ValueError("模型发现编号使用了预留前缀")
        if p.qid not in limits or p.affected_count > count:
            raise ValueError("共性题号或影响人数不符")
        p.affected_ratio = p.affected_count / (count or 1)
        p.decision = "pending"
    if (
        not isinstance(data["anchors"], dict)
        or data["anchors"].keys() != anchors.keys()
    ):
        raise ValueError("校准样本缺失")
    frozen = [
        {
            "answers": answers,
            "questions": validate_questions(data["anchors"][key], limits),
        }
        for key, answers in anchors.items()
    ]
    return {
        "rubric": rubric.model_dump(),
        "common_patterns": [p.model_dump() for p in patterns],
        "anchors": frozen,
    }


def skipped(rule):
    full = rule.grading_mode == "skipped_full_credit"
    return {
        "score": rule.max_score if full else 0,
        "matched_items": [],
        "deductions": [],
        "reason": "免做，全分" if full else "免做，分值重分配",
    }


def grade_clusters(answers, rubric, batch_size, workers, request, publish):
    """One owner per (question, plain text). Never share image/attachment marks."""
    owners, refs, pending = {}, {}, {}
    fixed = defaultdict(dict)
    for name, entries in answers.items():
        refs[name] = {}
        for key, rule in rubric.questions.items():
            if rule.grading_mode != "standard":
                fixed[name][key] = skipped(rule)
                continue
            answer = entries[key]
            owner = name
            if not (
                answer.get("images")
                or answer.get("attachments")
                or answer.get("has_attachment")
            ):
                text = normalize_plain_text_answer(answer)
                if not text.strip():
                    fixed[name][key] = {
                        "score": 0,
                        "matched_items": [],
                        "deductions": ["未作答"],
                        "reason": "未作答",
                    }
                    continue
                owner = owners.setdefault((key, text), name)
            refs[name][key] = owner
            if owner == name:
                pending.setdefault(name, {})[key] = answer
    items = list(pending.items())
    batches = [
        dict(items[i : i + batch_size]) for i in range(0, len(items), batch_size)
    ]
    # Publish only after every representative needed by a student has returned.
    # Keep progress and checkpoint callbacks on the caller's thread.
    waiting = defaultdict(list)
    remaining = {}
    results = {}

    def finish(name):
        by_question = refs[name]
        if any(results[owner] is None for owner in by_question.values()):
            publish(name, None, "模型输出校验失败，需人工核验", None)
            return
        marks = {key: results[owner][key] for key, owner in by_question.items()}
        publish(name, *summarize_questions({**marks, **fixed[name]}, rubric))

    for name, by_question in refs.items():
        dependencies = set(by_question.values())
        remaining[name] = len(dependencies)
        if not dependencies:
            finish(name)
        for owner in dependencies:
            waiting[owner].append(name)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(copy_context().run, request, batch) for batch in batches]
        for future in as_completed(futures):
            returned = future.result()
            results.update(returned)
            for owner in returned:
                for name in waiting[owner]:
                    remaining[name] -= 1
                    if not remaining[name]:
                        finish(name)
