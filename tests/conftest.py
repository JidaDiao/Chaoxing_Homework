import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Force lightweight behavior in tests (skip real crawler/grader runs)
os.environ.setdefault("FASTAPI_TESTING", "1")
