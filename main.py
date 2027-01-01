import sys
import asyncio
import logging

from dotenv import load_dotenv
from config import parse_config
from crawler.crawler import ChaoxingCrawler
from grader.homework_grader import HomeworkGrader


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


async def run_crawler(config) -> list:
    crawler = ChaoxingCrawler(config)
    return await crawler.run()


def run_grader(config) -> None:
    grader = HomeworkGrader(config=config)
    logging.info("Starting grading flow...")
    grader.run()
    logging.info("Grading flow finished")


async def main() -> None:
    if not {"-h", "--help"}.intersection(sys.argv[1:]):
        load_dotenv()
    args = parse_config()

    if args.mode in ["crawl", "all"]:
        logging.info("Starting crawl flow...")
        saved_dirs = await run_crawler(args)
        logging.info("Crawl finished, saved %s homework folders", len(saved_dirs))

    if args.mode in ["grade", "all"]:
        run_grader(args)


if __name__ == "__main__":
    asyncio.run(main())
