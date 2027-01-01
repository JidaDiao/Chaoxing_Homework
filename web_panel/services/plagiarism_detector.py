from __future__ import annotations

import ast
import builtins
import difflib
import keyword
import tokenize
from functools import lru_cache
import hashlib
import io
import re
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import requests
from PIL import Image
from pydantic_core import SchemaValidator, SchemaError

NEAR_TEXT_THRESHOLD = 0.985
IMAGE_HASH_CACHE_LIMIT = 2048


@lru_cache(maxsize=256)
def keyword_rule(rule):
    """Use Pydantic's linear-time regex engine on untrusted submissions."""
    pattern = re.escape(rule[8:]) if rule.startswith("literal:") else rule.removeprefix("re:")
    if not pattern.strip() or len(pattern) > 256:
        raise ValueError("必检规则为空或过长")
    try:
        return SchemaValidator({"type": "str", "pattern": pattern})
    except SchemaError as exc:
        raise ValueError("无效或不受支持的必检正则") from exc


@dataclass
class StudentSignals:
    name: str
    full_text: str
    normalized_text: str
    loose_text: str
    image_urls: List[str]
    image_ids: List[str]
    empty_answer_count: int
    hard_flags: List[str]
    current_score: Optional[float]


@dataclass
class Evidence:
    type: str
    label: str
    detail: str
    confidence: str
    weight: int


@dataclass
class PlagiarismGroup:
    group_id: str
    students: Set[str] = field(default_factory=set)
    evidence: List[Evidence] = field(default_factory=list)


class PlagiarismDetector:
    """生成可人工确认的异常/抄袭组，不直接替老师做惩罚决定。"""

    _image_hash_cache: "OrderedDict[str, Optional[int]]" = OrderedDict()
    _image_hash_cache_lock = Lock()

    def __init__(self, requirement_rule=None):
        self.requirement_rule = requirement_rule

    def build_review(
        self,
        assignment_id: str,
        assignment_title: str,
        payload: Dict[str, Any],
        scores: Dict[str, float],
        image_similarity: bool = False,
        required_keywords: Optional[List[str]] = None,
        assignment_required_keywords: Optional[Dict[str, List[str]]] = None,
    ) -> Dict[str, Any]:
        rules = (assignment_required_keywords or {}).get(assignment_id, required_keywords) or []
        for rule in rules:
            keyword_rule(rule)
        students_payload = payload.get("学生回答")
        if not isinstance(students_payload, dict):
            students_payload = {}

        signals = [
            self._build_student_signal(name, answers, scores.get(name), rules)
            for name, answers in students_payload.items()
        ]
        groups = self._detect_text_groups(signals)
        groups.extend(self._detect_exact_image_groups(signals))
        if image_similarity:
            groups.extend(self._detect_perceptual_image_groups(signals))

        merged = self._merge_groups(groups)
        group_payloads = [self._serialize_group(group, signals, scores) for group in merged]
        group_payloads.sort(
            key=lambda item: (
                -item["risk_score"],
                -item["student_count"],
                item["students"][0] if item["students"] else "",
            )
        )

        student_payloads = [
            {
                "name": signal.name,
                "current_score": signal.current_score,
                "empty_answer_count": signal.empty_answer_count,
                "hard_flags": signal.hard_flags,
                "image_count": len(signal.image_urls),
            }
            for signal in signals
            if signal.empty_answer_count or signal.hard_flags
        ]
        student_payloads.sort(
            key=lambda item: (
                -item["empty_answer_count"],
                -len(item["hard_flags"]),
                item["name"],
            )
        )

        return {
            "assignment_id": assignment_id,
            "assignment_title": assignment_title,
            "student_count": len(signals),
            "groups": group_payloads,
            "individual_flags": student_payloads,
        }

    def _build_student_signal(
        self,
        name: str,
        answers: Any,
        current_score: Optional[float],
        required_keywords=None,
    ) -> StudentSignals:
        answer_map = answers if isinstance(answers, dict) else {}
        text_parts: List[str] = []
        image_urls: List[str] = []
        hard_flags: List[str] = []
        empty_answer_count = 0

        for question_id in sorted(answer_map.keys()):
            answer = answer_map.get(question_id)
            if not isinstance(answer, dict):
                answer = {}
            question_text = "\n".join(str(part or "") for part in answer.get("text") or [])
            images = [str(url) for url in answer.get("images") or [] if url]
            if not question_text.strip() and not images and not answer.get("has_attachment"):
                empty_answer_count += 1
            text_parts.append(question_text)
            image_urls.extend(images)
            if not answer.get("has_attachment"):
                hard_flags.extend(self._hard_requirement_flags(question_id, question_text, images, required_keywords))

        full_text = "\n".join(text_parts)
        return StudentSignals(
            name=name,
            full_text=full_text,
            normalized_text=self._normalize_text(full_text),
            loose_text=self._normalize_code_loose(full_text),
            image_urls=image_urls,
            image_ids=[self._image_id(url) for url in image_urls],
            empty_answer_count=empty_answer_count,
            hard_flags=hard_flags,
            current_score=current_score,
        )

    def _hard_requirement_flags(self, question_id: str, text: str, images: List[str], required_keywords=None) -> List[str]:
        flags = [] if text.strip() or images else [f"{question_id}:空交"]
        for rule in required_keywords or ():
            if not keyword_rule(rule).isinstance_python(text):
                flags.append(f"{question_id}:缺少必检项 {rule}")
        if self.requirement_rule:
            flags.extend(self.requirement_rule(question_id, text, images))
        return flags

    def _detect_text_groups(self, signals: List[StudentSignals]) -> List[PlagiarismGroup]:
        groups: List[PlagiarismGroup] = []
        exact_groups = self._group_by_value(
            (signal.name, signal.normalized_text)
            for signal in signals
            if signal.normalized_text
        )
        for names in exact_groups:
            groups.append(
                PlagiarismGroup(
                    group_id=self._group_id("text-exact", names),
                    students=set(names),
                    evidence=[
                        Evidence(
                            type="exact_text",
                            label="整份答案标准化后完全一致",
                            detail="已忽略空白、注释、大小写和引号差异。",
                            confidence="hard",
                            weight=45,
                        )
                    ],
                )
            )

        loose_groups = self._group_by_value(
            (signal.name, signal.loose_text)
            for signal in signals
            if signal.loose_text
        )
        for names in loose_groups:
            if any(set(names).issubset(group.students) for group in groups):
                continue
            groups.append(
                PlagiarismGroup(
                    group_id=self._group_id("text-loose", names),
                    students=set(names),
                    evidence=[
                        Evidence(
                            type="loose_text",
                            label="变量/字符串弱化后高度一致",
                            detail="变量名、字符串、图片路径差异被弱化后整份答案一致。",
                            confidence="strong",
                            weight=32,
                        )
                    ],
                )
            )

        near_edges: List[Tuple[str, str, float]] = []
        for left, right in self._pairs([s for s in signals if s.normalized_text]):
            if left.normalized_text == right.normalized_text:
                continue
            left_len = len(left.normalized_text)
            right_len = len(right.normalized_text)
            max_possible = (2 * min(left_len, right_len)) / (left_len + right_len)
            if max_possible < NEAR_TEXT_THRESHOLD:
                continue
            matcher = difflib.SequenceMatcher(None, left.normalized_text, right.normalized_text)
            if matcher.quick_ratio() < NEAR_TEXT_THRESHOLD:
                continue
            ratio = matcher.ratio()
            if ratio >= NEAR_TEXT_THRESHOLD:
                near_edges.append((left.name, right.name, ratio))
        for component in self._components_from_edges(near_edges):
            if len(component) < 2:
                continue
            if any(set(component).issubset(group.students) for group in groups):
                continue
            groups.append(
                PlagiarismGroup(
                    group_id=self._group_id("text-near", component),
                    students=set(component),
                    evidence=[
                        Evidence(
                            type="near_text",
                            label="整份答案近似完全一致",
                            detail="标准化文本相似度不低于 98.5%。",
                            confidence="strong",
                            weight=28,
                        )
                    ],
                )
            )
        return groups

    def _detect_exact_image_groups(self, signals: List[StudentSignals]) -> List[PlagiarismGroup]:
        image_to_names: Dict[str, Set[str]] = {}
        for signal in signals:
            for image_id in signal.image_ids:
                if image_id:
                    image_to_names.setdefault(image_id, set()).add(signal.name)

        buckets: Dict[Tuple[str, ...], List[str]] = {}
        for image_id, names in image_to_names.items():
            if len(names) >= 2:
                buckets.setdefault(tuple(sorted(names)), []).append(image_id)

        groups: List[PlagiarismGroup] = []
        for names_tuple, image_ids in buckets.items():
            groups.append(
                PlagiarismGroup(
                    group_id=self._group_id("image-exact", names_tuple),
                    students=set(names_tuple),
                    evidence=[
                        Evidence(
                            type="exact_image",
                            label="复用同一张截图",
                            detail=f"共享 {len(image_ids)} 张图片原始 ID。",
                            confidence="hard",
                            weight=50 + min(20, len(image_ids) * 4),
                        )
                    ],
                )
            )
        return groups

    def _detect_perceptual_image_groups(self, signals: List[StudentSignals]) -> List[PlagiarismGroup]:
        url_to_names: Dict[str, Set[str]] = {}
        for signal in signals:
            for url in signal.image_urls:
                url_to_names.setdefault(url, set()).add(signal.name)

        image_items: List[Tuple[str, str, int]] = []
        if url_to_names:
            workers = min(8, len(url_to_names))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_to_url = {
                    executor.submit(self._download_image_hash, url): url
                    for url in url_to_names.keys()
                }
                for future in as_completed(future_to_url):
                    url = future_to_url[future]
                    try:
                        image_hash = future.result()
                    except Exception:
                        continue
                    if image_hash is None:
                        continue
                    for name in sorted(url_to_names[url]):
                        image_items.append((name, url, image_hash))

        edges: List[Tuple[str, str, float]] = []
        for index, left in enumerate(image_items):
            for right in image_items[index + 1 :]:
                if left[0] == right[0]:
                    continue
                distance = self._hamming(left[2], right[2])
                if distance <= 8:
                    edges.append((left[0], right[0], float(64 - distance)))

        groups: List[PlagiarismGroup] = []
        for component in self._components_from_edges(edges):
            if len(component) < 2:
                continue
            groups.append(
                PlagiarismGroup(
                    group_id=self._group_id("image-phash", component),
                    students=set(component),
                    evidence=[
                        Evidence(
                            type="perceptual_image",
                            label="截图感知哈希相近",
                            detail="可抵抗压缩、缩放和轻微裁切；复杂旋转建议人工复核。",
                            confidence="strong",
                            weight=30,
                        )
                    ],
                )
            )
        return groups

    def _serialize_group(
        self,
        group: PlagiarismGroup,
        signals: List[StudentSignals],
        scores: Dict[str, float],
    ) -> Dict[str, Any]:
        signal_by_name = {signal.name: signal for signal in signals}
        students = sorted(group.students)
        risk_score = min(100, sum(item.weight for item in group.evidence) + max(0, len(students) - 2) * 5)
        if any(item.confidence == "hard" for item in group.evidence):
            confidence = "hard"
        elif any(item.confidence == "strong" for item in group.evidence):
            confidence = "strong"
        else:
            confidence = "weak"

        return {
            "group_id": group.group_id,
            "students": students,
            "student_count": len(students),
            "confidence": confidence,
            "risk_score": risk_score,
            "evidence": [
                {
                    "type": item.type,
                    "label": item.label,
                    "detail": item.detail,
                    "confidence": item.confidence,
                }
                for item in group.evidence
            ],
            "scores": [
                {
                    "name": name,
                    "current_score": scores.get(name),
                    "empty_answer_count": signal_by_name.get(name).empty_answer_count if name in signal_by_name else 0,
                    "hard_flags": signal_by_name.get(name).hard_flags if name in signal_by_name else [],
                    "image_count": len(signal_by_name.get(name).image_urls) if name in signal_by_name else 0,
                }
                for name in students
            ],
        }

    def _merge_groups(self, groups: List[PlagiarismGroup]) -> List[PlagiarismGroup]:
        # Connect each group's members in a star; reuse the union-find for text matches.
        edges = [(next(iter(g.students)), name, 1.0) for g in groups for name in g.students]
        merged = [PlagiarismGroup(self._group_id("merged", names), set(names))
                  for names in self._components_from_edges(edges)]
        by_student = {name: g for g in merged for name in g.students}
        for group in groups:
            if group.students:
                by_student[next(iter(group.students))].evidence.extend(group.evidence)
        return merged

    def _group_by_value(self, values: Iterable[Tuple[str, str]]) -> List[List[str]]:
        buckets: Dict[str, List[str]] = {}
        for name, value in values:
            buckets.setdefault(value, []).append(name)
        return [names for names in buckets.values() if len(names) >= 2]

    def _pairs(self, items: List[StudentSignals]) -> Iterable[Tuple[StudentSignals, StudentSignals]]:
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                yield left, right

    def _components_from_edges(self, edges: List[Tuple[str, str, float]]) -> List[List[str]]:
        parent: Dict[str, str] = {}

        def find(name: str) -> str:
            parent.setdefault(name, name)
            while parent[name] != name:
                parent[name] = parent[parent[name]]
                name = parent[name]
            return name

        def union(left: str, right: str) -> None:
            root_left = find(left)
            root_right = find(right)
            if root_left != root_right:
                parent[root_right] = root_left

        for left, right, _ in edges:
            union(left, right)

        components: Dict[str, List[str]] = {}
        for name in list(parent.keys()):
            components.setdefault(find(name), []).append(name)
        return [sorted(names) for names in components.values()]

    def _normalize_text(self, text: str) -> str:
        normalized = unicodedata.normalize("NFKC", text or "").replace("\u00a0", " ")
        normalized = re.sub(r"#.*", "", normalized)
        normalized = re.sub(r"\s+", "", normalized).lower()
        return normalized.replace('"', "'")

    def _normalize_code_loose(self, text: str) -> str:
        normalized = unicodedata.normalize("NFKC", text or "").replace("\u00a0", " ")
        try:
            tree = ast.parse(normalized)
            # A single word or a prose string is also a valid Python expression.
            if not any(isinstance(node, (ast.stmt, ast.Call, ast.BinOp, ast.Compare))
                       and not isinstance(node, ast.Expr) for node in ast.walk(tree)):
                raise ValueError("not code")
            names = {}
            tokens = []
            for token in tokenize.generate_tokens(io.StringIO(normalized).readline):
                kind, value = token.type, token.string
                if kind in (tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER):
                    continue
                if kind == tokenize.NAME and not keyword.iskeyword(value) and value not in vars(builtins):
                    value = names.setdefault(value, f"VAR_{len(names) + 1}")
                elif kind == tokenize.STRING:
                    value = "STR"
                elif kind in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE):
                    value = tokenize.tok_name[kind]
                tokens.append(value)
            return " ".join(tokens)
        except (SyntaxError, ValueError, tokenize.TokenError, RecursionError):
            pass
        normalized = re.sub(r"#.*", "", normalized)
        normalized = re.sub(r"(\"|')[^\"']*\.(png|jpg|jpeg)(\"|')", "IMGFILE", normalized, flags=re.I)
        normalized = re.sub(r"(\"|')[^\"']*(\"|')", "STR", normalized)
        normalized = re.sub(r"\s+", "", normalized).lower()
        return normalized

    def _image_id(self, url: str) -> str:
        match = re.search(r"/origin/([^/?]+)", url or "")
        image_id = match.group(1) if match else url
        return re.sub(r"\.(png|jpg|jpeg|webp)$", "", image_id, flags=re.I)

    def _download_image_hash(self, url: str) -> Optional[int]:
        with self._image_hash_cache_lock:
            if url in self._image_hash_cache:
                self._image_hash_cache.move_to_end(url)
                return self._image_hash_cache[url]

        image_hash: Optional[int] = None
        try:
            response = requests.get(url, headers={"Referer": "https://mooc1.chaoxing.com/"}, timeout=8)
            response.raise_for_status()
            image = Image.open(io.BytesIO(response.content)).convert("L").resize((9, 8))
            pixels = list(image.getdata())
            bits = 0
            for row in range(8):
                for col in range(8):
                    bits <<= 1
                    if pixels[row * 9 + col] > pixels[row * 9 + col + 1]:
                        bits |= 1
            image_hash = bits
        except Exception:
            return None

        with self._image_hash_cache_lock:
            self._image_hash_cache[url] = image_hash
            self._image_hash_cache.move_to_end(url)
            while len(self._image_hash_cache) > IMAGE_HASH_CACHE_LIMIT:
                self._image_hash_cache.popitem(last=False)
        return image_hash

    def _hamming(self, left: int, right: int) -> int:
        return (left ^ right).bit_count()

    def _group_id(self, prefix: str, names: Iterable[str]) -> str:
        digest = hashlib.sha1("|".join(sorted(names)).encode("utf-8")).hexdigest()[:10]
        return f"{prefix}-{digest}"
