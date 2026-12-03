# src/core/cache.py
import hashlib
import json
from pathlib import Path
from typing import Any

from src.config import CACHE_DIR


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def save_to_cache(key: str, payload: Any) -> Path:
    """Store JSON‑serialisable payload under a hashed filename."""
    cache_path = CACHE_DIR / f"{_hash_key(key)}.json"
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return cache_path


def load_from_cache(key: str) -> Any | None:
    cache_path = CACHE_DIR / f"{_hash_key(key)}.json"
    if not cache_path.is_file():
        return None
    return json.loads(cache_path.read_text())
