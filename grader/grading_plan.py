"""Keep platform scores and submissions requiring review outside the LLM."""

from math import isfinite

from core.homework import attachment_info


def _points(value, maximum=None):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value >= 0
        and (maximum is None or value <= maximum)
    )


class GradingPlan:
    def __init__(self, payload):
        self.meta = payload.get("student_meta") or {}
        questions = payload.get("题目", {})
        objective = {k: q for k, q in questions.items() if q.get("is_objective")}
        subjective = {k: q for k, q in questions.items() if k not in objective}
        maxima = [q.get("max_score") for q in subjective.values()]
        self.platform_scale = bool(objective) or bool(maxima and all(_points(n) for n in maxima))
        missing_limits = self.platform_scale and not all(_points(n) for n in maxima)
        self.maximum = round(sum(maxima), 10) if self.platform_scale and not missing_limits else 100
        self.manual = {}
        self.objective_scores = {}
        self.answers = {}
        self.questions = {}
        for key, question in subjective.items():
            stem = question.get("题干", {})
            if self.platform_scale:
                text = stem.get("text") or []
                stem = {
                    **stem,
                    "text": [
                        f"【本题满分 {question.get('max_score')} 分】",
                        *(text if isinstance(text, list) else [text]),
                    ],
                }
            self.questions[key] = {**question, "题干": stem}

        for name, entries in payload["学生回答"].items():
            info = attachment_info(entries)
            if info["needs_manual_review"] or self.meta.get(name, {}).get("needs_manual_review"):
                self.manual[name] = "含附件需人工核验" if info["has_attachment"] else "需人工核验"
                continue
            if not questions:
                self.manual[name] = "题目信息缺失，需人工核验"
                continue
            if missing_limits:
                self.manual[name] = "主观题分值缺失，需人工核验"
                continue
            total = 0
            for key, question in objective.items():
                earned = entries.get(key, {}).get("objective_score")
                if not _points(earned, question.get("max_score")):
                    self.manual[name] = "平台客观题得分缺失或异常，需人工核验"
                    break
                total += earned
            else:
                self.objective_scores[name] = total
                if subjective:
                    self.answers[name] = {k: entries.get(k, {"text": [], "images": []}) for k in subjective}

    def model_input(self):
        return {"题目": self.questions, "学生回答": self.answers, "maximum": self.maximum}

    def combine(self, scores):
        result = {
            name: {"score": None, "needs_manual_review": True, "scoring_criteria": reason}
            for name, reason in self.manual.items()
        }
        for name, objective in self.objective_scores.items():
            detail = scores.get(name, {})
            if detail.get("needs_manual_review"):
                result[name] = {**detail, "score": None}
                continue
            points = detail.get("score") if self.questions else 0
            if not _points(points, self.maximum):
                raise ValueError(f"{name} 的主观题分数缺失或超出范围")
            result[name] = {
                "score": round(objective + points, 6),
                "scoring_criteria": detail.get("scoring_criteria", ""),
            }
            if "question_scores" in detail:
                result[name]["question_scores"] = detail["question_scores"]
            if self.platform_scale:
                result[name].update(objective_score=objective, subjective_score=points)
        return result
