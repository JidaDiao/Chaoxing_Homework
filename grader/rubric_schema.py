"""Rubric invariants shared by draft generation, review, locking and grading."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CommonPatternItem(StrictModel):
    id: Text
    qid: Text
    type: Literal[
        "suspected_oral_rule",
        "acceptable_variant",
        "common_mistake",
        "stem_ref_conflict",
    ]
    description: Text
    affected_count: int = Field(ge=0)
    affected_ratio: float = Field(ge=0, le=1)
    suggestion: Text
    decision: Literal["pending", "accepted", "rejected"] = "pending"


class RubricItem(StrictModel):
    description: Text
    points: float = Field(ge=0)


class QuestionRubric(StrictModel):
    max_score: float = Field(ge=0)
    grading_mode: Literal["standard", "skipped_full_credit", "skipped_redistribute"] = (
        "standard"
    )
    items: list[RubricItem] = Field(min_length=1)
    accepted_variants: list[Text] = Field(default_factory=list)
    deduction_rules: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_items(self):
        total = sum(Decimal(str(x.points)) for x in self.items)
        if abs(total - Decimal(str(self.max_score))) > Decimal("0.01"):
            raise ValueError("分项合计与满分误差超过 0.01")
        for rule in [
            *(x.description for x in self.items),
            *self.accepted_variants,
            *self.deduction_rules,
        ]:
            if "酌情" in rule or "左右" in rule:
                raise ValueError("评分规则必须明确，禁止使用酌情或左右")
        return self


class StructuredRubric(StrictModel):
    questions: dict[str, QuestionRubric]

    @model_validator(mode="after")
    def check_weights(self):
        if (
            self.questions
            and all(
                q.grading_mode == "skipped_redistribute" or not q.max_score
                for q in self.questions.values()
            )
            and any(q.max_score for q in self.questions.values())
        ):
            raise ValueError("没有可承接分值的题目")
        return self

    def check_limits(self, limits):
        if self.limits() != limits:
            raise ValueError("题号或满分与作业不符")
        return self

    def limits(self):
        return {k: q.max_score for k, q in self.questions.items()}


def render_rubric_markdown(rubric):
    if isinstance(rubric, dict):
        rubric = StructuredRubric.model_validate(rubric)
    lines = []
    for key, q in rubric.questions.items():
        lines.append(f"## {key}（{q.max_score:g} 分，{q.grading_mode}）")
        lines.extend(f"- {item.description}（{item.points:g} 分）" for item in q.items)
        lines.extend(f"- 可接受 {item}" for item in q.accepted_variants)
        lines.extend(f"- 扣分规则 {item}" for item in q.deduction_rules)
    return "\n".join(lines)


def question_limits(plan):
    """Older all-subjective exports have no point scale. Allocate exactly 100."""
    if plan.platform_scale:
        limits = {k: q.get("max_score") for k, q in plan.questions.items()}
        if any(value is None for value in limits.values()):
            raise ValueError("平台主观题分值缺失")
        return limits
    if not plan.questions:
        return {}
    each, remainder = divmod(10000, len(plan.questions))
    return {k: (each + (i < remainder)) / 100 for i, k in enumerate(plan.questions)}
