import logging
import os
import pathlib
import sys
from typing import Optional

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    # 允许从 scripts/ 直接执行时保持顶层包导入路径可用
    sys.path.insert(0, str(PROJECT_ROOT))

from grader.homework_grader import HomeworkGrader
from config.args import config


def _env_int(name: str, default: int) -> int:
    """Parse an int env var with a safe fallback."""
    raw: Optional[str] = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        logging.warning("环境变量 %s=%s 不是有效整数，使用默认值 %s", name, raw, default)
        return default


config.api_key = os.getenv("API_KEY", "").strip()
if not config.api_key:
    raise ValueError("缺少 API_KEY，请在 .env 中配置后再运行 scripts/grader_test.py。")

config.base_url = os.getenv("BASE_URL", config.base_url)
config.prepare_model = os.getenv("PREPARE_MODEL", config.prepare_model)
config.gen_model = os.getenv("GEN_MODEL", config.gen_model)
config.number_prepare_max = _env_int("NUMBER_PREPARE_MAX", config.number_prepare_max)
config.number_gen_max = _env_int("NUMBER_GEN_MAX", config.number_gen_max)


def main():
    """
    主函数，用于测试重构后的作业批改系统
    """

    # 创建作业批改器实例，直接传入config对象
    grader = HomeworkGrader(config=config)

    # 运行作业批改流程
    logging.info("开始运行作业批改流程...")
    grader.run()
    logging.info("作业批改流程完成")


if __name__ == "__main__":
    main()
