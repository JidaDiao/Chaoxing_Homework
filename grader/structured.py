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


def request_with_schema(create, params, schema, *, responses=False):
    if not schema:
        return create(**params)
    if responses:
        extra = {"text": {"format": {"type": "json_schema", **schema}}}
    else:
        extra = {"response_format": {"type": "json_schema", "json_schema": schema}}
    try:
        return create(**params, **extra)
    except Exception as exc:
        message = str(exc).lower()
        if getattr(exc, "status_code", None) not in (None, 400, 422) or not any(
            feature in message
            for feature in (
                "json_schema",
                "response_format",
                "structured output",
                "text.format",
                "'text'",
                '"text"',
            )
        ):
            raise
    return create(**params)
