"""Deterministic, network-free census. No student is excluded from the denominator."""

import re
from collections import Counter
from statistics import median

from core.homework import normalize_plain_text_answer, question_keys


def _conflicts(stem, reference):
    def parameters(text):
        found = {}
        for label, regex in (
            ("尺寸", r"(\d+)\s*[*x×]\s*(\d+)"),
            ("标准差", r"(?:标准差|sigma|σ)\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)"),
            ("均值", r"(?:均值|mean|μ)\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)"),
            ("方差", r"(?:方差|variance)\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)"),
        ):
            numbers = {
                tuple(map(float, m.groups())) for m in re.finditer(regex, text, re.I)
            }
            if numbers:
                found[label] = numbers
        return found

    left, right = parameters(stem), parameters(reference)
    return [
        label
        for label in left
        if label in right and left[label].isdisjoint(right[label])
    ]


def analyze_submissions(payload):
    submissions = payload["学生回答"]
    total = len(submissions)
    questions = {}
    for qid, question in payload["题目"].items():
        if question.get("is_objective"):
            continue
        blanks = images = 0
        clusters = Counter()
        for entries in submissions.values():
            answer = entries.get(qid) or {}
            text = normalize_plain_text_answer(answer)
            if answer.get("has_attachment") or answer.get("attachments"):
                continue
            if answer.get("images"):
                images += not text.strip()
            elif not text.strip():
                blanks += 1
            else:
                clusters[text] += 1
        stem = normalize_plain_text_answer(question.get("题干") or {})
        questions[qid] = {
            "blank_count": blanks,
            "blank_rate": blanks / (total or 1),
            "image_only_count": images,
            "image_only_rate": images / (total or 1),
            "format_deviation": bool(
                total
                and images * 4 >= total
                and re.search("命令|代码|文本|文字|指令", stem)
                and not re.search("截图|图片|截屏", stem)
            ),
            "conflicts": _conflicts(stem, question.get("正确答案") or ""),
            "frequent_answers": [
                {"text": text[:500], "count": count}
                for text, count in clusters.most_common(10)
                if count > 1
            ],
        }
    for key, stats in questions.items():
        others = [v["blank_count"] for k, v in questions.items() if k != key]
        stats["abnormal_blank"] = bool(
            total
            and others
            and stats["blank_count"] * 5 >= total * 2
            and (stats["blank_count"] - median(others)) * 4 >= total
        )
    return {
        "student_count": total,
        "questions": questions,
        "question_order": list(question_keys(payload)),
    }


def representative_samples(answers, limit):
    """Spread samples across completeness, image count and text length strata."""

    def rank(name):
        entries = answers[name].values()
        texts = [normalize_plain_text_answer(a).strip() for a in entries]
        images = sum(bool(a.get("images")) for a in entries)
        complete = sum(bool(t or a.get("images")) for t, a in zip(texts, entries))
        return complete, images, sum(map(len, texts)), name

    ordered = sorted(answers, key=rank)
    n = min(len(ordered), limit)
    return [ordered[round(i * (len(ordered) - 1) / max(1, n - 1))] for i in range(n)]
