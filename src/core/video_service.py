# src/core/video_service.py
import asyncio
import json
import os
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
    return subprocess.run(
        ["ffmpeg", "-y", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )


def _extract_thumbnail(video_path: Path) -> Path:
    thumb = video_path.with_name(video_path.stem + "_thumb.jpg")
    _run_ffmpeg("-i", str(video_path), "-ss", "00:00:01", "-vframes", "1", str(thumb))
    return thumb


def _add_audio(video_path: Path, audio_path: Path) -> Path:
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
    out = video_path.with_name(video_path.stem + "_sub.mp4")
    _run_ffmpeg("-i", str(video_path), "-vf", f"subtitles={srt_path}", str(out))
    return out


def _upscale(video_path: Path) -> Path:
    """Very naive up‑scale – just linear scaling for demo."""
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
    counter = get_daily_counter()
    if counter["count"] >= DAILY_CALL_LIMIT:
        raise RuntimeError(
            f"❌ Daily quota of {DAILY_CALL_LIMIT} calls exceeded. Try again tomorrow."
        )


def _increment_quota() -> None:
    counter = get_daily_counter()
    counter["count"] += 1
    save_daily_counter(counter)


# --------------------------------------------------------------------------- #
# Replicate async wrapper (model: animate‑diffusion)
# --------------------------------------------------------------------------- #
async def _run_replicate(prompt: str, seed: int) -> dict:
    model = replicate.models.get("stability-ai/animate-diffusion")
    version = model.versions.get(
        "c0c4c8e5e9e5f5d5d7c9c5f5c8d5e8a5"
    )  # public version at time of writing
    inputs = {
        "prompt": prompt,
        "seed": seed,
        "num_frames": 30,
        "width": 512,
        "height": 512,
        "guidance_scale": 7.5,
    }

    loop = asyncio.get_event_loop()
    prediction = await loop.run_in_executor(
        None, lambda: version.predict(**inputs)
    )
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
    Returns (final_video_path, thumbnail_path)
    """
    _check_quota()
    seed = seed or random.randint(0, 2**32 - 1)

    # -------------------------------------------------
    # Cache key – deterministic for identical requests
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
        return Path(cached["video"]), Path(cached["thumb"])

    # -------------------------------------------------
    # 1️⃣  Run Replicate model
    # -------------------------------------------------
    prediction = await _run_replicate(prompt, seed)
    video_url = prediction["output"]
    video_bytes = httpx.get(video_url).content

    out_dir = Path("outputs")
    out_dir.mkdir(parents=True, exist_ok=True)

    video_path = out_dir / f"{uuid.uuid4()}.mp4"
    video_path.write_bytes(video_bytes)

    # -------------------------------------------------
    # 2️⃣  Optional Text‑to‑Speech (Hindi/English based on UI language)
    # -------------------------------------------------
    if tts:
        tts_mp3 = video_path.with_name(video_path.stem + "_tts.mp3")
        gTTS(text=prompt, lang="hi").save(str(tts_mp3))
        video_path = _add_audio(video_path, tts_mp3)

    # -------------------------------------------------
    # 3️⃣  Optional background music
    # -------------------------------------------------
    if bgm_path and bgm_path.is_file():
        video_path = _add_audio(video_path, bgm_path)

    # -------------------------------------------------
    # 4️⃣  Optional subtitles (SRT format)
    # -------------------------------------------------
    if subtitles:
        srt_path = video_path.with_name(video_path.stem + ".srt")
        srt_path.write_text(subtitles, encoding="utf-8")
        video_path = _add_subtitles(video_path, srt_path)

    # -------------------------------------------------
    # 5️⃣  Optional up‑scale
    # -------------------------------------------------
    if upscale:
        video_path = _upscale(video_path)

    # -------------------------------------------------
    # 6️⃣  Thumbnail extraction
    # -------------------------------------------------
    thumb_path = _extract_thumbnail(video_path)

    # -------------------------------------------------
    # 7️⃣  Persist to DB (history)
    # -------------------------------------------------
    with SessionLocal() as db:
        db.add(
            VideoHistory(
                prompt=prompt,
                seed=seed,
                video
