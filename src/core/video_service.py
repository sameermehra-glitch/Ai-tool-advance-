# src/core/video_service.py
import asyncio
import json
import random
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Tuple

import httpx
import replicate
from gtts import gTTS

from src.config import (
    REPLICATE_API_TOKEN,
    DAILY_CALL_LIMIT,
    get_daily_counter,
    save_daily_counter,
)
from src.core.cache import load_from_cache, save_to_cache
from src.db.models import SessionLocal, VideoHistory

# --------------------------------------------------------------------------- #
# Helper – ffmpeg command wrapper
# --------------------------------------------------------------------------- #
def _run_ffmpeg(*args: str) -> subprocess.CompletedProcess:
    """Run ffmpeg with ``-y`` (overwrite) and raise on error."""
    return subprocess.run(
        ["ffmpeg", "-y", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )


def _extract_thumbnail(video_path: Path) -> Path:
    """Grab a single frame (1 s) as JPEG thumbnail."""
    thumb = video_path.with_name(video_path.stem + "_thumb.jpg")
    _run_ffmpeg("-i", str(video_path), "-ss", "00:00:01", "-vframes", "1", str(thumb))
    return thumb


def _add_audio(video_path: Path, audio_path: Path) -> Path:
    """Mix an audio track (tts / bgm) with the video."""
    out = video_path.with_name(video_path.stem + "_withaudio.mp4")
    _run_ffmpeg(
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-shortest",
        str(out),
    )
    return out


def _add_subtitles(video_path: Path, srt_path: Path) -> Path:
    """Burn SRT subtitles into the video."""
    out = video_path.with_name(video_path.stem + "_sub.mp4")
    _run_ffmpeg("-i", str(video_path), "-vf", f"subtitles={srt_path}", str(out))
    return out


def _upscale(video_path: Path) -> Path:
    """Simple 1080p up‑scale using Lanczos filter (demo‑purpose)."""
    out = video_path.with_name(video_path.stem + "_upscaled.mp4")
    _run_ffmpeg(
        "-i",
        str(video_path),
        "-vf",
        "scale=1080:1080:flags=lanczos",
        str(out),
    )
    return out


# --------------------------------------------------------------------------- #
# Rate‑limit helpers
# --------------------------------------------------------------------------- #
def _check_quota() -> None:
    """Raise if the daily free‑tier quota has been exhausted."""
    counter = get_daily_counter()
    if counter["count"] >= DAILY_CALL_LIMIT:
        raise RuntimeError(
            f"❌ Daily quota of {DAILY_CALL_LIMIT} calls exceeded. Try again tomorrow."
        )


def _increment_quota() -> None:
    """Increment the persisted daily‑call counter."""
    counter = get_daily_counter()
    counter["count"] += 1
    save_daily_counter(counter)


# --------------------------------------------------------------------------- #
# Replicate async wrapper (model: animate‑diffusion)
# --------------------------------------------------------------------------- #
async def _run_replicate(prompt: str, seed: int) -> dict:
    """
    Calls the public ``stability‑ai/animate‑diffusion`` model.
    The version hash is the latest public version as of the repo creation.
    """
    model = replicate.models.get("stability-ai/animate-diffusion")
    version = model.versions.get(
        "c0c4c8e5e9e5f5d5d7c9c5f5c8d5e8a5"
    )  # keep‑updated if Replicate changes it
    inputs = {
        "prompt": prompt,
        "seed": seed,
        "num_frames": 30,
        "width": 512,
        "height": 512,
        "guidance_scale": 7.5,
    }

    loop = asyncio.get_event_loop()
    # ``predict`` is a blocking call → run it in a thread pool
    prediction = await loop.run_in_executor(None, lambda: version.predict(**inputs))
    return prediction


# --------------------------------------------------------------------------- #
# Public API – called from Streamlit UI
# --------------------------------------------------------------------------- #
async def generate_video(
    prompt: str,
    seed: int | None = None,
    tts: bool = False,
    bgm_path: Path | None = None,
    subtitles: str | None = None,
    upscale: bool = False,
) -> Tuple[Path, Path]:
    """
    Generate a video from *prompt* and return a tuple:

        (final_video_path, thumbnail_path)

    The function:
    1️⃣  checks daily quota,
    2️⃣  calls Replicate,
    3️⃣  optionally adds TTS, background music, subtitles and up‑scale,
    4️⃣  extracts a thumbnail,
    5️⃣  caches the result,
    6️⃣  writes a DB entry for history.
    """
    # -------------------------------------------------
    # 0️⃣  Quota & seed handling
    # -------------------------------------------------
    _check_quota()
    seed = seed or random.randint(0, 2**32 - 1)

    # -------------------------------------------------
    # 1️⃣  Build deterministic cache key
    # -------------------------------------------------
    cache_key = json.dumps(
        {
            "prompt": prompt,
            "seed": seed,
            "tts": tts,
            "bgm": str(bgm_path) if bgm_path else None,
            "subs": subtitles,
            "upscale": upscale,
        },
        sort_keys=True,
    )
    cached = load_from_cache(cache_key)
    if cached:
        # Cached entry already contains absolute paths
        return Path(cached["video"]), Path(cached["thumb"])

    # -------------------------------------------------
    # 2️⃣  Call Replicate (awaitable)
    # -------------------------------------------------
    prediction = await _run_replicate(prompt, seed)
    video_url = prediction["output"]
    video_bytes = httpx.get(video_url).content

    out_dir = Path("outputs")
    out_dir.mkdir(parents=True, exist_ok=True)

    video_path = out_dir / f"{uuid.uuid4()}.mp4"
    video_path.write_bytes(video_bytes)

    # -------------------------------------------------
    # 3️⃣  Optional Text‑to‑Speech (Hindi example)
    # -------------------------------------------------
    if tts:
        tts_mp3 = video_path.with_name(video_path.stem + "_tts.mp3")
        gTTS(text=prompt, lang="hi").save(str(tts_mp3))
        video_path = _add_audio(video_path, tts_mp3)

    # -------------------------------------------------
    # 4️⃣  Optional background music
    # -------------------------------------------------
    if bgm_path and bgm_path.is_file():
        video_path = _add_audio(video_path, bgm_path)

    # -------------------------------------------------
    # 5️⃣  Optional subtitles (SRT)
    # -------------------------------------------------
    if subtitles:
        srt_path = video_path.with_name(video_path.stem + ".srt")
        srt_path.write_text(subtitles, encoding="utf-8")
        video_path = _add_subtitles(video_path, srt_path)

    # -------------------------------------------------
    # 6️⃣  Optional up‑scale
    # -------------------------------------------------
    if upscale:
        video_path = _upscale(video_path)

    # -------------------------------------------------
    # 7️⃣  Thumbnail extraction
    # -------------------------------------------------
    thumb_path = _extract_thumbnail(video_path)

    # -------------------------------------------------
    # 8️⃣  Persist to DB (history table)
    # -------------------------------------------------
    with SessionLocal() as db:
        db_entry = VideoHistory(
            prompt=prompt,
            seed=seed,
            video_path=str(video_path.resolve()),
            thumbnail_path=str(thumb_path.resolve()),
            created_at=datetime.utcnow(),
        )
        db.add(db_entry)
        db.commit()

    # -------------------------------------------------
    # 9️⃣  Cache the successful result for future identical calls
    # -------------------------------------------------
    save_to_cache(
        cache_key,
        {"video": str(video_path.resolve()), "thumb": str(thumb_path.resolve())},
    )

    # -------------------------------------------------
    # 10️⃣  Increment daily quota
    # -------------------------------------------------
    _increment_quota()

    return video_path, thumb_path
