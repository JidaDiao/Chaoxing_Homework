import os
import json
import logging
import copy
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Dict, List, Any, Optional, Callable

from .interface import IHomeworkGrader
from .file_manager import FileManager
from .grading_plan import GradingPlan
from .normalization import normalize_score
from .score_processor_v2 import ScoreProcessorV2, GradingError
from .score_processor import ScoreProcessor
from .message_builder import MessageBuilder
from .homework_processor import HomeworkProcessor
from .llm_client import LLMClient, LLMError
from .completions_client import CompletionsClient
from utils import pop_uncorrected
from .submission_analyzer import analyze_submissions, representative_samples


class HomeworkGrader(IHomeworkGrader):
    """作业批改器类，用于自动批改学生作业

    该类实现了IHomeworkGrader接口，作为协调者使用其他专门的类来完成作业批改工作。
    整合了作业批改的所有功能，包括导入作业数据、处理学生答案、生成评分标准、
    批改作业和保存结果。

    Attributes:
        llm_client (LLMClient): Responses API客户端实例
        file_manager (FileManager): 文件管理器实例
        message_builder (MessageBuilder): 消息构建器实例
        homework_processor (HomeworkProcessor): 作业处理器实例
        config (Dict): 配置参数
    """

    def __init__(
        self,
        config: Any,
        progress_callback: Optional[Callable[[int, int, str, Optional[str]], None]] = None,
        homework_dirs: Optional[List[str]] = None,
        locked_rubric: Optional[dict] = None,
    ):
        """初始化作业批改器

        Args:
            config: 配置参数对象，通常是argparse.Namespace类型
        """
        # 配置日志
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
        )
        logging.getLogger("openai").setLevel(logging.ERROR)

        # 直接使用config对象，不需要转换为字典
        self.config = config
        self.locked_rubric = locked_rubric

        # 创建各组件实例
        self.llm_client = LLMClient(
            api_key=config.api_key,
            base_url=config.base_url,
            default_model=config.prepare_model,
        )
        self.completions_client = CompletionsClient(
            api_key=config.api_key,
            base_url=config.base_url,
            default_model=config.prepare_model,
        )
        self.file_manager = FileManager()
        self.message_builder = MessageBuilder(
            prepare_system_prompt=config.prepare_system_prompt,
            few_shot_learning_system_prompt=config.few_shot_learning_system_prompt
        )

        # 初始化 HomeworkProcessor
        max_workers = getattr(config, "max_workers", 5) or 5
        self.homework_processor = HomeworkProcessor(max_workers=max_workers)
        self._progress_callback = progress_callback
        self._progress_total = 0
        self._progress_completed = 0
        self._progress_lock = Lock()
        self._homework_progress: Dict[str, int] = {}
        self._homework_dirs = homework_dirs

    def run(self) -> None:
        """运行作业批改流程

        协调各个组件完成作业批改的完整流程，包括：
        1. 导入作业数据
        2. 处理学生答案
        3. 生成评分标准
        4. 批改作业并生成分数
        5. 保存结果
        """
        # 获取所有需要批改的作业目录
        homework_dirs = (
            self._homework_dirs or self.homework_processor.process_homework_directories()
        )
        self._progress_total = self._estimate_total_students(homework_dirs)
        self._progress_completed = 0
        self._homework_progress = {}
        self._report_progress(self._progress_total, 0, "running", "准备批改")

        try:
            context_mode = self._resolve_context_mode()
            if context_mode == "chain":
                self._run_chain_homeworks(homework_dirs)
            else:
                for homework_dir in homework_dirs:
                    self._run_single_homework(homework_dir, context_mode)
        except Exception as e:
            logging.error("作业批改过程中发生错误: %s", str(e))
            self._report_progress(self._progress_total, self._progress_completed, "failed", "批改失败")
            raise
        self._report_progress(self._progress_total, self._progress_total, "success", "批改完成")

    def _run_chain_homeworks(self, homework_dirs: List[str]) -> None:
        max_workers = self._resolve_concurrency()
        if max_workers <= 1 or len(homework_dirs) <= 1:
            for homework_dir in homework_dirs:
                self._run_single_homework(homework_dir, "chain")
            return

        had_failure = False
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(copy_context().run, self._run_single_homework, homework_dir, "chain"): homework_dir
                for homework_dir in homework_dirs
            }
            for future in as_completed(futures):
                homework_dir = futures[future]
                try:
                    future.result()
                except Exception as exc:
                    logging.error("Chain 模式批改失败 (%s): %s", homework_dir, exc)
                    had_failure = True
        if had_failure:
            raise RuntimeError("Chain 模式批改失败")

    def _run_single_homework(self, homework_dir: str, context_mode: str) -> None:
        base_dir = homework_dir
        logging.info("当前正在改: %s", base_dir)

        answer_path = os.path.join(base_dir, "answer.json")
        payload = self.file_manager.import_json_file(answer_path)
        plan = GradingPlan(payload)
        # Keep intermediate subjective marks separate from final platform totals on resume.
        workspace = os.path.join(base_dir, ".subjective") if plan.platform_scale else base_dir
        os.makedirs(workspace, exist_ok=True)
        snapshot = self.locked_rubric
        if snapshot and plan.answers:
            processor = ScoreProcessorV2.for_rubric(self.config, self.llm_client, self.completions_client)
            processor.on_score_update = self._make_score_callback(
                homework_dir, os.path.basename(homework_dir), workspace, len(plan.answers)
            )
            processor.load_locked_rubric(payload, snapshot)
            self.file_manager.save_grading_standard(snapshot["rubric_markdown"], base_dir=base_dir)
            scores = processor.grade_locked(plan.answers)
        else:
            scores = self._grade_subjective(plan.model_input(), workspace, context_mode) if plan.answers else {}
        report = {
            "precheck": analyze_submissions(payload),
            "common_patterns": (snapshot or {}).get("common_patterns", []),
            "oral_rule_alert": (snapshot or {}).get("oral_rule_alert", []),
            "rubric_id": (snapshot or {}).get("id"),
            "rubric": (snapshot or {}).get("rubric"),
            "anchors": [a["questions"] for a in (snapshot or {}).get("anchors", [])],
            "normalization": "已归一化" if self.config.pulling_students_up else "未启用归一化",
        }
        if plan.platform_scale:
            report["normalization"] = "已跳过归一化（平台分值模式）"
            logging.info(report["normalization"])
        if report["oral_rule_alert"]:
            logging.warning("oral_rule_alert %s", report["oral_rule_alert"])
        self.file_manager.save_json_file(report, os.path.join(base_dir, "grading_report.json"))
        self._save_results(plan, scores, base_dir)

    def _grade_subjective(self, homework_data, base_dir, context_mode):
        homework_dir = os.path.dirname(base_dir) if os.path.basename(base_dir) == ".subjective" else base_dir

        student_answers_prompt_uncorrected = self.homework_processor.process_student_answers(
            homework_data, self.message_builder, base_dir=base_dir
        )

        (
            student_answers_prompt_uncorrected,
            student_answers_prompt_corrected,
            student_score_final,
            grading_standard,
        ) = self.homework_processor.process_existing_scores(
            student_answers_prompt_uncorrected,
            base_dir=base_dir,
        )
        homework_id = self._resolve_homework_id(homework_dir, homework_data)
        homework_total = self._count_homework_students(homework_data)
        if not student_answers_prompt_uncorrected:
            return student_score_final
        if student_score_final:
            self._update_homework_progress(
                homework_dir,
                homework_id,
                len(student_score_final),
                homework_total,
                "running",
                "批改中",
            )

        backend = getattr(self.config, "llm_backend", "responses")
        score_callback = self._make_score_callback(
            homework_dir,
            homework_id,
            base_dir,
            homework_total,
        )
        if backend == "completions":
            scores = self._run_completions_flow(
                homework_data,
                student_answers_prompt_uncorrected,
                student_answers_prompt_corrected,
                student_score_final,
                grading_standard,
                base_dir,
                score_callback,
            )
            self._update_homework_progress(
                homework_dir,
                homework_id,
                homework_total,
                homework_total,
                "running",
                "完成",
            )
            return scores

        fallback_uncorrected = copy.deepcopy(student_answers_prompt_uncorrected)
        fallback_corrected = copy.deepcopy(student_answers_prompt_corrected)
        fallback_scores = copy.deepcopy(student_score_final)
        fallback_grading_standard = grading_standard

        try:
            score_processor = ScoreProcessorV2(
                llm_client=self.llm_client,
                prepare_model=self.config.prepare_model,
                gen_model=self.config.gen_model,
                batch_size=self._resolve_batch_size(),
                context_mode=context_mode,
                concurrency=self._resolve_score_concurrency(context_mode),
                prepare_system_prompt=getattr(self.config, "prepare_system_prompt", ""),
                on_score_update=score_callback,
                maximum=homework_data["maximum"],
                temperature_prepare=getattr(self.config, "temperature_prepare", 0.2),
                temperature_gen=getattr(self.config, "temperature_gen", 0.0),
                max_tokens_prepare=getattr(self.config, "max_tokens_prepare", 4096),
                max_tokens_gen=getattr(self.config, "max_tokens_gen", 4096),
                retry_backoff_sec=getattr(self.config, "retry_backoff_sec", 1.0),
            )
            retry_max = getattr(self.config, "retry_max", 0)
            if retry_max:
                score_processor.MAX_RETRIES = retry_max
            score_processor.set_student_answers(
                uncorrected=student_answers_prompt_uncorrected,
                corrected=student_answers_prompt_corrected,
                final_scores=student_score_final,
                grading_standard=grading_standard,
            )

            score_processor.initialize_context(homework_data, homework_id)

            if grading_standard:
                try:
                    score_processor.attach_grading_standard(grading_standard)
                except Exception as exc:
                    logging.error("Attach grading standard failed, will regenerate: %s", exc)
                    grading_standard = None

            if not grading_standard:
                available = len(student_answers_prompt_uncorrected)
                sample_number = self._resolve_sample_size(available)
                min_prepare = max(1, int(getattr(self.config, "number_prepare_min", 1) or 1))
                max_prepare = int(getattr(self.config, "number_prepare_max", min_prepare) or min_prepare)
                if max_prepare < min_prepare:
                    max_prepare = min_prepare
                upper_bound = min(max_prepare, available)
                lower_bound = min(min_prepare, upper_bound)
                if upper_bound <= 0:
                    logging.error("Sample size unavailable, skip homework: %s", homework_id)
                    return student_score_final

                sample_number = min(sample_number, upper_bound)
                if sample_number < lower_bound:
                    sample_number = lower_bound

                prepare_error: Optional[Exception] = None
                while sample_number >= lower_bound:
                    sample_keys = representative_samples(
                        {k: homework_data["学生回答"][k] for k in student_answers_prompt_uncorrected}, sample_number
                    )
                    sample_students = {k: student_answers_prompt_uncorrected[k] for k in sample_keys}
                    try:
                        prepare_result = score_processor.create_prepare_result(
                            sample_students, sample_number
                        )
                        grading_standard = prepare_result.get("grading_standard", "")
                        self.file_manager.save_grading_standard(
                            grading_standard,
                            base_dir=base_dir,
                        )
                        score_processor.remove_uncorrected(sample_keys)
                        self.file_manager.save_score_results(
                            score_processor.get_final_scores(),
                            base_dir=base_dir,
                        )
                        prepare_error = None
                        break
                    except GradingError as exc:
                        prepare_error = exc
                        if sample_number <= lower_bound:
                            break
                        sample_number -= 1
                        logging.warning(
                            "准备阶段失败，减少样本数量重试: %s -> %s",
                            sample_number + 1,
                            sample_number,
                        )

                if prepare_error:
                    # A malformed sample should not prevent splitting the full class into batches.
                    standard = score_processor.generate_grading_standard_only()
                    self.file_manager.save_grading_standard(standard, base_dir=base_dir)

            self._grade_remaining_homework(score_processor, base_dir)
            scores = score_processor.get_final_scores()
        except (GradingError, LLMError) as exc:
            logging.error("Responses flow failed, fallback to completions: %s", exc)
            scores = self._run_completions_flow(
                homework_data,
                fallback_uncorrected,
                fallback_corrected,
                fallback_scores,
                fallback_grading_standard,
                base_dir,
                score_callback,
            )

        self._update_homework_progress(
            homework_dir,
            homework_id,
            homework_total,
            homework_total,
            "running",
            "完成",
        )

        return scores

    def _resolve_homework_id(self, homework_dir: str, homework_data: Dict[str, Any]) -> str:
        homework_id = None
        if isinstance(homework_data, dict):
            for key in ("作业ID", "homework_id", "id"):
                if key in homework_data:
                    homework_id = homework_data.get(key)
                    break
        return str(homework_id) if homework_id else os.path.basename(homework_dir)

    def _estimate_total_students(self, homework_dirs: List[str]) -> int:
        total = 0
        for homework_dir in homework_dirs:
            answer_path = os.path.join(homework_dir, "answer.json")
            if not os.path.exists(answer_path):
                continue
            try:
                with open(answer_path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                total += self._count_homework_students(data)
            except Exception as exc:
                logging.warning("统计学生数量失败: %s", exc)
        return total

    def _count_homework_students(self, homework_data: Dict[str, Any]) -> int:
        if not isinstance(homework_data, dict):
            return 0
        students = homework_data.get("学生回答", {})
        if isinstance(students, dict):
            return len(students)
        return 0

    def _report_progress(
        self,
        total: int,
        completed: int,
        status: str,
        message: Optional[str] = None,
    ) -> None:
        if not self._progress_callback:
            return
        safe_total = max(0, int(total))
        safe_completed = max(0, min(int(completed), safe_total if safe_total else int(completed)))
        self._progress_callback(safe_total, safe_completed, status, message)

    def _resolve_sample_size(self, available: int) -> int:
        if available <= 0:
            return 0
        max_prepare = int(getattr(self.config, "number_prepare_max", 0) or 0)
        min_prepare = int(getattr(self.config, "number_prepare_min", 0) or 0)
        if max_prepare <= 0:
            max_prepare = available
        if min_prepare <= 0:
            min_prepare = 1
        if max_prepare < min_prepare:
            max_prepare = min_prepare
        sample_size = min(available, max_prepare)
        if available >= min_prepare and sample_size < min_prepare:
            sample_size = min_prepare
        if sample_size < min_prepare:
            logging.warning("样本数量不足最小值 %s，当前仅有 %s 份", min_prepare, sample_size)
        return sample_size

    def _resolve_batch_size(self) -> int:
        batch_size = getattr(self.config, "llm_batch_size", 0)
        return max(1, min(20, int(batch_size or self.config.number_gen_max)))

    def _resolve_fewshot_count(self) -> int:
        max_gen = int(getattr(self.config, "number_gen_max", 1) or 1)
        min_gen = int(getattr(self.config, "number_gen_min", 1) or 1)
        if max_gen < min_gen:
            max_gen = min_gen
        return max(1, max_gen)

    def _resolve_context_mode(self) -> str:
        mode = getattr(self.config, "llm_context_mode", "chain")
        if mode in {"chain", "stateless"}:
            return mode
        return "stateless"

    def _resolve_concurrency(self) -> int:
        return max(1, getattr(self.config, "llm_concurrency", 3))

    def _resolve_score_concurrency(self, context_mode: str) -> int:
        if context_mode == "chain":
            return 1
        return self._resolve_concurrency()

    def _make_score_callback(
        self,
        homework_dir: str,
        homework_id: str,
        base_dir: str,
        homework_total: int,
    ) -> Callable[[Dict[str, Any], List[str]], None]:
        def callback(current_scores: Dict[str, Any], updated_students: List[str]) -> None:
            try:
                self.file_manager.save_score_results(
                    current_scores,
                    base_dir=base_dir,
                )
                for student_name in updated_students:
                    detail = current_scores.get(student_name, {})
                    if isinstance(detail, dict):
                        score = detail.get("score", "")
                        criteria = str(detail.get("scoring_criteria", "") or "")
                    else:
                        score = detail
                        criteria = ""
                    criteria_preview = criteria.replace("\n", " ").strip()
                    if len(criteria_preview) > 240:
                        criteria_preview = f"{criteria_preview[:240]}..."
                    logging.info(
                        "已保存学生 %s 的分数: %s；依据: %s",
                        student_name,
                        score,
                        criteria_preview,
                    )
            except Exception as exc:
                logging.error("保存分数文件时出错: %s", str(exc))
                return
            self._update_homework_progress(
                homework_dir,
                homework_id,
                len(current_scores),
                homework_total,
                "running",
                "批改中",
            )

        return callback

    def _update_homework_progress(
        self,
        homework_dir: str,
        homework_id: str,
        completed: int,
        homework_total: int,
        status: str,
        message: str,
    ) -> None:
        safe_completed = min(int(completed), int(homework_total)) if homework_total else int(completed)
        with self._progress_lock:
            previous = self._homework_progress.get(homework_dir, 0)
            if safe_completed <= previous:
                return
            self._homework_progress[homework_dir] = safe_completed
            self._progress_completed += safe_completed - previous
            total = self._progress_total
            overall_completed = min(self._progress_completed, total if total else self._progress_completed)

        progress_message = message
        if homework_id:
            progress_message = f"{message}: {homework_id}"
        self._report_progress(total, overall_completed, status, progress_message)

    def _run_completions_flow(
        self,
        homework_data: Dict[str, Any],
        student_answers_prompt_uncorrected: Dict[str, List[Dict[str, Any]]],
        student_answers_prompt_corrected: Dict[str, List[Dict[str, Any]]],
        student_score_final: Dict[str, Any],
        grading_standard: Optional[str],
        base_dir: str,
        score_callback: Callable[[Dict[str, Any], List[str]], None],
    ) -> Dict[str, Any]:
        score_processor = ScoreProcessor(
            maximum=homework_data["maximum"],
            ai_client=self.completions_client,
            prepare_model=self.config.prepare_model,
            gen_model=self.config.gen_model,
            number_prepare_min=self.config.number_prepare_min,
            number_gen_min=self.config.number_gen_min,
            temperature_prepare=getattr(self.config, "temperature_prepare", 0.2),
            temperature_gen=getattr(self.config, "temperature_gen", 0.0),
            max_tokens_prepare=getattr(self.config, "max_tokens_prepare", 4096),
            max_tokens_gen=getattr(self.config, "max_tokens_gen", 4096),
            top_p_prepare=getattr(self.config, "top_p_prepare", 1.0),
            top_p_gen=getattr(self.config, "top_p_gen", 1.0),
            presence_penalty_prepare=getattr(self.config, "presence_penalty_prepare", 0.0),
            presence_penalty_gen=getattr(self.config, "presence_penalty_gen", 0.0),
            frequency_penalty_prepare=getattr(self.config, "frequency_penalty_prepare", 0.0),
            frequency_penalty_gen=getattr(self.config, "frequency_penalty_gen", 0.0),
            retry_max=getattr(self.config, "retry_max", 3),
            retry_backoff_sec=getattr(self.config, "retry_backoff_sec", 1.0),
            score_callback=score_callback,
        )
        score_processor.set_student_answers(
            uncorrected=student_answers_prompt_uncorrected,
            corrected=student_answers_prompt_corrected,
            final_scores=student_score_final,
        )

        if not student_answers_prompt_uncorrected:
            return student_score_final

        if student_answers_prompt_uncorrected and not grading_standard:
            sample_number = self._resolve_sample_size(
                len(student_answers_prompt_uncorrected)
            )
            if sample_number <= 0:
                logging.error("Sample size unavailable for completions, skip homework")
                return student_score_final

            prepare_prompt = self.message_builder.gen_prepare_system_prompt(
                homework_data, sample_number
            )
            grading_standard = score_processor.prepare_score(
                prepare_prompt, sample_number
            )
            self.file_manager.save_grading_standard(grading_standard, base_dir=base_dir)
            self.file_manager.save_score_results(
                score_processor.get_final_scores(),
                base_dir=base_dir,
            )

        if not grading_standard:
            logging.error("Missing grading standard, skip completions grading")
            return student_score_final

        few_shot_prompt = self.message_builder.gen_few_shot_learning_system_prompt(
            homework_data, grading_standard
        )
        batch_size = self._resolve_batch_size()
        fewshot_count = self._resolve_fewshot_count()
        concurrency = self._resolve_concurrency()
        if concurrency > 1:
            batch_items = list(student_answers_prompt_uncorrected.keys())
            batches = []
            for start in range(0, len(batch_items), batch_size):
                batch_keys = batch_items[start:start + batch_size]
                batch = {key: student_answers_prompt_uncorrected[key] for key in batch_keys}
                batches.append((batch_keys, batch))
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                futures = {
                    executor.submit(copy_context().run, score_processor.gen_score, fewshot_count, batch, few_shot_prompt): batch_keys
                    for batch_keys, batch in batches
                }
                for future in as_completed(futures):
                    batch_keys = futures[future]
                    exc = future.exception()
                    if exc:
                        raise exc
                    pop_uncorrected(student_answers_prompt_uncorrected, batch_keys)
        else:
            while student_answers_prompt_uncorrected:
                batch_keys = list(student_answers_prompt_uncorrected.keys())[:batch_size]
                batch = {key: student_answers_prompt_uncorrected[key] for key in batch_keys}
                score_processor.gen_score(
                    fewshot_count,
                    batch,
                    few_shot_prompt,
                )
                pop_uncorrected(student_answers_prompt_uncorrected, batch_keys)

        return score_processor.get_final_scores()


    def _grade_remaining_homework(self, score_processor: ScoreProcessorV2, base_dir: str) -> None:
        """批改剩余的作业"""
        student_answers_prompt_uncorrected = score_processor.get_uncorrected_answers()
        if not student_answers_prompt_uncorrected:
            if not score_processor.get_all_scores():
                self.file_manager.save_score_results(
                    {},
                    base_dir=base_dir,
                )
            return

        try:
            score_processor.grade_students_batch(student_answers_prompt_uncorrected)
        except GradingError as exc:
            logging.error("Batch grading failed: %s", exc)
            raise


    def _save_results(self, plan, scores, base_dir):
        details = plan.combine(scores)
        grades = {name: item["score"] for name, item in details.items() if item["score"] is not None}
        if not plan.platform_scale and self.config.pulling_students_up:
            grades = normalize_score(
                grades, self.config.normalized_min, self.config.normalized_max,
                self.config.original_min, self.config.original_max,
            )
        self.file_manager.save_score_results(details, base_dir=base_dir)
        self.file_manager.save_json_file(grades, os.path.join(base_dir, "normalized_student_score.json"))
        if grades:
            self.file_manager.save_grades(
                {name: {**item, "score": grades.get(name)} for name, item in details.items()},
                base_dir=base_dir, student_meta=plan.meta,
                write_grading_comments=getattr(self.config, "write_grading_comments", True),
            )
