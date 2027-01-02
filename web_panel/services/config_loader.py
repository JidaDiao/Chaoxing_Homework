from sqlalchemy.orm import Session
from .. import models, crud
from sqlalchemy.dialects.sqlite import insert
import json
import sys
import os
from pathlib import Path

# Add project root to sys.path
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

PREPARE_SYSTEM_PROMPT = """### 角色设定：
你是一名高职计算机教师，以下是你布置的作业题目及其参考答案（注意，部分题目可能没有参考答案）。：

### 题目与参考答案：
{question_stem}

请根据学生的回答进行评分，具体要求如下：

### 注意事项：
1. **评分范围：**按题目标注的分值上限评分，分数应客观体现学生的作答情况。
2. **学生回答形式：** 可能是文本、图片或两者结合，请根据实际情况判断图片与题目内容的对应关系。
3. **学生水平：** 整体水平较低，部分题目可能空白未作答，请合理结合回答内容和逻辑进行评分，**若无作答则给0分**。
4. **主观判断：** 若对题干有不理解之处，需结合学生作答进行主观判断，给出适当评分。
5. **整体评分规则：** 观察完所有学生的作答后，生成评分标准，并为所有学生打分，同时提供打分依据。
6. **灵活思考：** 若所有学生的回答与题干有偏差，可能是题外约定未体现，请标记待核实，未经确认按原题评分。

### 输出规则：
1. **评分阶段：** 评分阶段遵循以下规则：
    - 生成评分标准，为打分做参考。
    - 为所有学生打分，并提供每位学生的打分依据，打分要尽量有理有据。

2. **评分标准：** 生成的评分标准，要求如下：
    - 评分标准应**客观**，**客观**地反映题目难度和学生水平。
    - 评分标准应**具有可解释性**，能够让学生理解评分依据。
    - 评分标准应**尽量详细！！**，覆盖每道题目的每一个可能的扣分点或得分点。"""

FEW_SHOT_SYSTEM_PROMPT = """### 角色设定：
你是一名高职计算机教师，负责评阅学生的作业。以下是你布置的作业题目及其参考答案（注意，部分题目可能没有参考答案）。

### 本作业评分标准：
{grading_standard}

请根据学生的回答进行评分，具体要求如下：

### 注意事项：
1. **评分范围：按题目标注分值**，同等作答应同分。
2. **学生回答形式：** 可能是文本、图片或两者结合，请根据实际情况判断图片与题目内容的对应关系。
3. **学生水平：** 整体水平较低，部分题目可能空白未作答，请合理结合回答内容和逻辑进行评分，**若无作答则给0分**。
4. **主观判断：** 若对题干有不理解之处，需结合学生作答进行主观判断，给出适当评分。

### 评分规则：
1. 依据"本作业评分标准"进行评分。
2. 综合前面所有学生的打分情况以及打分依据进行合理打分。"""

def get_default_configs():
    course_urls_env = os.getenv("COURSE_URLS")
    course_urls = [url.strip() for url in course_urls_env.split(",") if url.strip()] if course_urls_env else []
    phone_env = os.getenv("PHONENUMBER", "")
    password_env = os.getenv("PASSWORD", "")
    use_qr_code_env = os.getenv("USE_QR_CODE")
    configs = [
        {"key": "api_key", "value": os.getenv("API_KEY", ""), "type": "str", "group": "LLM", "description": "API key"},
        {"key": "base_url", "value": os.getenv("BASE_URL", "https://ollama.jidadiao.fun/v1"), "type": "str", "group": "LLM", "description": "Base URL"},
        {"key": "max_workers", "value": 6, "type": "int", "group": "Grading", "description": "改作业的最大线程数"},
        {"key": "prepare_model", "value": "qwenvl", "type": "str", "group": "LLM", "description": "用来生成分标准和参考分数的大模型"},
        {"key": "gen_model", "value": "qwenvl", "type": "str", "group": "LLM", "description": "用来生成单个学生分数的大模型"},
        {"key": "llm_backend", "value": "responses", "type": "str", "group": "LLM", "description": "LLM 后端类型"},
        {"key": "llm_context_mode", "value": "stateless", "type": "str", "group": "LLM", "description": "Responses 上下文模式"},
        {"key": "llm_concurrency", "value": 3, "type": "int", "group": "LLM", "description": "LLM 并发数（chain 模式为并行作业数）"},
        {"key": "llm_batch_size", "value": 1, "type": "int", "group": "Grading", "description": "单次评分请求的学生数量"},
        {"key": "llm_prepare_sample_count", "value": 5, "type": "int", "group": "LLM", "description": "生成评分标准的样本学生数"},
        {"key": "image_short_edge_min", "value": 256, "type": "int", "group": "LLM", "description": "图片缩放短边最小值"},
        {"key": "image_long_edge_max", "value": 1024, "type": "int", "group": "LLM", "description": "图片缩放长边最大值"},
        {"key": "number_prepare_max", "value": 8, "type": "int", "group": "Grading", "description": "用来生成改分标准和参考分数的学生作业数量"},
        {"key": "number_prepare_min", "value": 3, "type": "int", "group": "Grading", "description": "用来生成改分标准和参考分数的学生作业数量"},
        {"key": "number_gen_max", "value": 3, "type": "int", "group": "Grading", "description": "生成单个学生分数时用来参考的学生-分数对的数量"},
        {"key": "number_gen_min", "value": 1, "type": "int", "group": "Grading", "description": "生成单个学生分数时用来参考的学生-分数对的数量"},
        {"key": "write_grading_comments", "value": True, "type": "bool", "group": "Grading", "description": "写分时将评分依据回填至超星模板「作业批语」列"},
        {"key": "pulling_students_up", "value": True, "type": "bool", "group": "Grading", "description": "是否要捞学生一把"},
        {"key": "plagiarism_exempt_students", "value": [], "type": "list", "group": "Grading", "description": "抄袭惩罚全局豁免学生名单（每行一个姓名）"},
        {"key": "normalized_min", "value": 60, "type": "int", "group": "Grading", "description": "缩放的最高分"},
        {"key": "normalized_max", "value": 85, "type": "int", "group": "Grading", "description": "缩放的最低分"},
        {"key": "original_min", "value": 20, "type": "int", "group": "Grading", "description": "低于这个分数不缩放"},
        {"key": "original_max", "value": 85, "type": "int", "group": "Grading", "description": "高于这个分数不缩放"},
        {"key": "prepare_system_prompt", "value": PREPARE_SYSTEM_PROMPT, "type": "str", "group": "LLM", "description": "生成标准的系统提示词"},
        {"key": "few_shot_learning_system_prompt", "value": FEW_SHOT_SYSTEM_PROMPT, "type": "str", "group": "LLM", "description": "少样本学习的系统提示词"},
        {"key": "course_urls", "value": course_urls, "type": "list", "group": "Crawler", "description": "要爬取的课程的url列表"},
        {"key": "class_list", "value": [], "type": "list", "group": "Crawler", "description": "班级列表(留空全爬)"},
        {"key": "homework_name_list", "value": [], "type": "list", "group": "Crawler", "description": "作业名列表(留空全爬)"},
        {"key": "min_ungraded_students", "value": 5, "type": "int", "group": "Crawler", "description": "未批改人数阈值"},
        {"key": "max_workers_prepare", "value": 8, "type": "int", "group": "Crawler", "description": "爬虫线程数"},
        {"key": "upload_concurrency", "value": 3, "type": "int", "group": "Crawler", "description": "批量上传并发数"},
        {"key": "use_qr_code", "value": bool(use_qr_code_env.lower() in ['1', 'true', 'yes']) if use_qr_code_env else True, "type": "bool", "group": "Crawler", "description": "使用二维码登录"},
        {"key": "phonenumber", "value": phone_env, "type": "str", "group": "Crawler", "description": "登录手机号"},
        {"key": "password", "value": password_env, "type": "str", "group": "Crawler", "description": "登录密码"},
        {"key": "temperature_prepare", "value": 0.2, "type": "float", "group": "LLM", "description": "标准生成温度"},
        {"key": "temperature_gen", "value": 0.0, "type": "float", "group": "LLM", "description": "打分生成温度"},
        {"key": "max_tokens_prepare", "value": 4096, "type": "int", "group": "LLM", "description": "标准生成最大 token"},
        {"key": "max_tokens_gen", "value": 4096, "type": "int", "group": "LLM", "description": "打分生成最大 token"},
        {"key": "top_p_prepare", "value": 1.0, "type": "float", "group": "LLM", "description": "标准生成 top_p"},
        {"key": "top_p_gen", "value": 1.0, "type": "float", "group": "LLM", "description": "打分生成 top_p"},
        {"key": "presence_penalty_prepare", "value": 0.0, "type": "float", "group": "LLM", "description": "标准生成 presence penalty"},
        {"key": "presence_penalty_gen", "value": 0.0, "type": "float", "group": "LLM", "description": "打分生成 presence penalty"},
        {"key": "frequency_penalty_prepare", "value": 0.0, "type": "float", "group": "LLM", "description": "标准生成 frequency penalty"},
        {"key": "frequency_penalty_gen", "value": 0.0, "type": "float", "group": "LLM", "description": "打分生成 frequency penalty"},
        {"key": "retry_max", "value": 3, "type": "int", "group": "LLM", "description": "最大重试次数"},
        {"key": "retry_backoff_sec", "value": 1.0, "type": "float", "group": "LLM", "description": "重试退避秒数"},
        {"key": "request_timeout", "value": 10, "type": "int", "group": "Network", "description": "HTTP请求超时(秒)"},
        {"key": "login_wait_timeout", "value": 300000, "type": "int", "group": "Network", "description": "登录等待超时(毫秒)"},
        {"key": "data_root_dir", "value": os.getenv("DATA_ROOT_DIR", "./homework"), "type": "str", "group": "Storage", "description": "作业存储根目录"},
        {"key": "login_url", "value": "https://passport2.chaoxing.com/", "type": "str", "group": "Crawler", "description": "登录页面URL"},
    ]
    return configs

def seed_configs(db: Session):
    """Seed and version atomically. The version insert serializes concurrent SQLite startups."""
    try:
        version = "consistent_grading_v1"
        first = db.execute(insert(models.Migration).values(key=version).on_conflict_do_nothing()).rowcount
        if not first:
            # Avoid rewriting any user changes on later launches.
            db.commit()
        db.query(models.Config).filter_by(key="llm_fewshot_count").delete()
        existing = {row.key: row for row in db.query(models.Config)}
        old = {"temperature_gen": 0.5, "temperature_prepare": 0.3, "llm_concurrency": 1, "llm_batch_size": 3}
        for conf in get_default_configs():
            key, default = conf["key"], conf["value"]
            row = existing.get(key)
            if row is None:
                db.add(models.Config(**{**conf, "value": crud._stored(key, default)}))
            elif row.value == '"Default prompt..."' or (
                key == "llm_context_mode" and crud.config_value(row) in ("shared", "independent")
            ):
                row.value = json.dumps(default)
            elif first and key in old and crud.config_value(row) == old[key]:
                row.value = json.dumps(default)
            elif first and key in ("prepare_system_prompt", "few_shot_learning_system_prompt"):
                value = crud.config_value(row)
                if isinstance(value, str):
                    for before, after in (
                        ("所有题目分数总和100分，每道题分数尽量均匀分配", "按题目标注的分值上限评分"),
                        ("每道题分数尽量均匀分配", "按题目标注分值"),
                        ("分数应有一定随机性，避免过于整齐", "同等作答应同分"),
                        ("分数应有一定随机性", "同等作答应同分"),
                        ("评分范围：0-100分", "评分范围：按题目标注分值"),
                        ("请灵活给予分数，而非一律低分", "请标记待核实，未经确认按原题评分"),
                    ):
                        value = value.replace(before, after)
                    row.value = json.dumps(value)
        db.commit()
    except Exception:
        db.rollback()
        raise
