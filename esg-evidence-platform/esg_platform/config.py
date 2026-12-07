"""Central configuration for the ESG Evidence Intelligence & Assurance Platform."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = Path(os.getenv("ESG_DATA_DIR", str(PROJECT_ROOT / "data")))
UPLOAD_DIR = DATA_DIR / "uploads"
SAMPLE_DATA_DIR = DATA_DIR / "sample_data"  # generated at runtime in the writable data dir
BENCHMARK_DIR = PROJECT_ROOT / "benchmark"
EXPORTS_DIR = DATA_DIR / "exports"

DB_PATH = Path(os.getenv("ESG_DB_PATH", str(DATA_DIR / "esg_platform.db")))
CHECKPOINT_DB_PATH = Path(
    os.getenv("ESG_CHECKPOINT_DB_PATH", str(DATA_DIR / "langgraph_checkpoints.db"))
)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ENABLE_WEB_TOOLS = os.getenv("ESG_ENABLE_WEB_TOOLS", "false").lower() == "true"

API_HOST = os.getenv("ESG_API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("ESG_API_PORT", "8000"))

for _dir in (DATA_DIR, UPLOAD_DIR, EXPORTS_DIR, SAMPLE_DATA_DIR):
    _dir.mkdir(parents=True, exist_ok=True)
