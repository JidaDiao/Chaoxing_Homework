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
