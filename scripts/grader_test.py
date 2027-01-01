import logging
import os
import pathlib
import sys
from typing import Optional

from dotenv import load_dotenv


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


def main():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from config import parse_config
    from grader.homework_grader import HomeworkGrader

    logging.basicConfig(level=logging.INFO)
    load_dotenv(override=False)
    config = parse_config()
    if not config.api_key.strip():
        raise ValueError("缺少 API_KEY，请在 .env 中配置后再运行。")
    config.prepare_model = os.getenv("PREPARE_MODEL", config.prepare_model)
    config.gen_model = os.getenv("GEN_MODEL", config.gen_model)
    config.number_prepare_max = _env_int("NUMBER_PREPARE_MAX", config.number_prepare_max)
    config.number_gen_max = _env_int("NUMBER_GEN_MAX", config.number_gen_max)
    HomeworkGrader(config=config).run()


if __name__ == "__main__":
    main()
