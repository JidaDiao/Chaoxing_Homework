"""手动运行爬取，导入脚本时不读取凭据或启动浏览器。"""

import asyncio
import logging
import os
from pathlib import Path
import sys

from dotenv import load_dotenv


async def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from config import parse_config
    from crawler.crawler import ChaoxingCrawler

    logging.basicConfig(level=logging.INFO)
    load_dotenv(override=False)
    config = parse_config(["--use_qr_code", os.getenv("USE_QR_CODE", "true"), *sys.argv[1:]])
    if not config.use_qr_code and (not config.phonenumber or not config.password):
        raise ValueError("请设置 PHONENUMBER 和 PASSWORD，或启用 USE_QR_CODE。")
    await ChaoxingCrawler(config).run()


if __name__ == "__main__":
    asyncio.run(main())
