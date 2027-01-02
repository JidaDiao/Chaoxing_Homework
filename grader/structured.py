"""Strict per-batch response contracts shared by both OpenAI transports."""

import json
import re


def extract_json(text):
    if not text:
        return None
    for block in re.findall(r"```(?:json)?\s*\n([\s\S]*?)\n```", text, re.I):
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    decoder = json.JSONDecoder()
    for opening in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, opening.start())
            return value
        except json.JSONDecodeError:
            continue
    return None


def grading_schema(names=None, *, standard=False, maximum=100):
    def obj(properties):
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    fields = {}
    if standard:
        fields["grading_standard"] = {"type": "string"}
    if names is not None:
        score = obj(
            {
                "score": {"type": "number", "minimum": 0, "maximum": maximum},
                "scoring_criteria": {"type": "string"},
            }
        )
        fields["student_scores"] = obj({name: score for name in names})
    return {"name": "grading", "strict": True, "schema": obj(fields)}


def _schema_rejected(exc):
    status = getattr(exc, "status_code", None)
    if status not in (None, 400, 422):
        return False
    message = f"{exc} {getattr(exc, 'body', '')}".lower()
    if re.search(
        r"""json[\s_-]*schema|response[\s_-]*format|structured[\s_-]*output|text[.\s]+format|['"]text['"]""",
        message,
    ):
        return True
    return status in (400, 422) and bool(
        re.search(
            r"extra[_ ](?:inputs?|fields?|forbidden)|(?:unknown|unrecognized|unexpected|unsupported) "
            r"(?:parameter|argument|field|format|keyword)|schema (?:is )?not supported|不支持.{0,8}(?:格式|参数|结构化)",
            message,
        )
    )


def request_with_schema(create, params, schema, *, responses=False):
    # Bound methods are recreated on access. Keep capability on the owning
    # resource, or on the callable itself for functions and callable objects.
    owner = getattr(create, "__self__", None)
    if owner is None:
        owner = create
    flag = "_no_text_format" if responses else "_no_response_format"
    if not schema or getattr(owner, flag, False) is True:
        return create(**params)
    if responses:
        extra = {"text": {"format": {"type": "json_schema", **schema}}}
    else:
        extra = {"response_format": {"type": "json_schema", "json_schema": schema}}
    try:
        return create(**params, **extra)
    except Exception as exc:
        if not _schema_rejected(exc):
            raise
    result = create(**params)
    try:
        setattr(owner, flag, True)
    except (AttributeError, TypeError):
        pass  # Some built-in callables cannot carry attributes.
    return result


def _object(fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _array(item):
    return {"type": "array", "items": item}


def question_schema(limits):
    """The model never has to sum marks, including in the anchor examples."""
    text = {"type": "string"}
    return _object({
        key: _object({
            "score": {"type": "number", "minimum": 0, "maximum": maximum},
            "matched_items": _array(text), "deductions": _array(text), "reason": text,
        }) for key, maximum in limits.items()
    })


def batch_schema(requests):
    scores = {name: _object({"questions": question_schema(limits)}) for name, limits in requests.items()}
    return {"name": "question_grades", "strict": True, "schema": _object({"student_scores": _object(scores)})}


def draft_schema(limits, samples):
    text = {"type": "string"}
    number = {"type": "number", "minimum": 0}
    question = _object({
        "max_score": number,
        "grading_mode": {"type": "string", "enum": ["standard"]},
        "items": _array(_object({"description": text, "points": number})),
        "accepted_variants": _array(text), "deduction_rules": _array(text),
    })
    pattern = _object({
        "id": text, "qid": {"type": "string", "enum": list(limits)},
        "type": {"type": "string", "enum": [
            "suspected_oral_rule", "acceptable_variant", "common_mistake", "stem_ref_conflict",
        ]},
        "description": text, "affected_count": {"type": "integer", "minimum": 0},
        "affected_ratio": {"type": "number", "minimum": 0, "maximum": 1}, "suggestion": text,
    })
    schema = _object({
        "rubric": _object({"questions": _object(dict.fromkeys(limits, question))}),
        "common_patterns": _array(pattern),
        "anchors": _object({name: question_schema(limits) for name in samples}),
    })
    return {"name": "rubric_draft", "strict": True, "schema": schema}
