import asyncio
import logging
import os
import pathlib
import sys
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    # 允许从 scripts/ 直接执行时保持顶层包导入路径可用
    sys.path.insert(0, str(PROJECT_ROOT))

from config._args import config
from crawler.crawler import ChaoxingCrawler


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "y", "on"}


def _env_str(name: str) -> str:
    raw: Optional[str] = os.getenv(name)
    return raw.strip() if raw else ""


load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

# 配置测试参数（请在 .env 文件中设置真实的 PHONENUMBER 和 PASSWORD）
config.use_qr_code = _env_bool("USE_QR_CODE", config.use_qr_code)
config.phonenumber = _env_str("PHONENUMBER")
config.password = _env_str("PASSWORD")
config.api_key = _env_str("API_KEY")
config.base_url = os.getenv("BASE_URL", config.base_url)

if not config.use_qr_code and (not config.phonenumber or not config.password):
    raise ValueError("缺少登录手机号或密码，请在 .env 中设置 PHONENUMBER 和 PASSWORD，或启用 USE_QR_CODE。")


async def main() -> None:
    crawler = ChaoxingCrawler(config)
    await crawler.run()


if __name__ == "__main__":
    asyncio.run(main())
