# src/config.py
import os
import json
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# -------------------------------------------------
# Load .env or Streamlit secrets (both work)
# -------------------------------------------------
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "src" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ------------------- Secrets --------------------
REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN")
if not REPLICATE_API_TOKEN:
    raise RuntimeError(
        "❗ REPLICATE_API_TOKEN missing – add it to .streamlit/secrets.toml or as an env var."
    )

# -------------------------------------------------
# Simple per‑day rate‑limit (free‑tier safety)
# -------------------------------------------------
DAILY_CALL_LIMIT = int(os.getenv("DAILY_CALL_LIMIT", "20"))

# Path for persisting daily‑counter (shared across workers)
DAILY_COUNT_PATH = CACHE_DIR / "daily_counter.json"


def get_daily_counter() -> dict:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    if DAILY_COUNT_PATH.is_file():
        data = json.loads(DAILY_COUNT_PATH.read_text())
        if data.get("date") == today:
            return data
    # reset for a new day
    return {"date": today, "count": 0}


def save_daily_counter(data: dict) -> None:
    DAILY_COUNT_PATH.write_text(json.dumps(data))
