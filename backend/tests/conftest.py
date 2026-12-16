import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AGENT_MODE", "mock")
os.environ.setdefault("RETRIEVER", "bm25")
