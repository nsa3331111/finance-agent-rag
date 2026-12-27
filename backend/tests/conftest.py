import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AGENT_MODE", "mock")
os.environ.setdefault("RETRIEVER", "bm25")
# The API's rate limit is tested with its own limiter; keep the shared one out of the way of other tests.
os.environ.setdefault("RATE_LIMIT_PER_MIN", "100000")
