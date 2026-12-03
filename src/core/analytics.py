# src/core/analytics.py
import pandas as pd
import altair as alt
from pathlib import Path
from src.db.models import SessionLocal, VideoHistory


def fetch_history(limit: int = 20) -> pd.DataFrame:
    """Return the most recent `limit` rows as a DataFrame."""
    with SessionLocal() as db:
        rows = (
            db.query(VideoHistory)
            .order_by(VideoHistory.created_at.desc())
            .limit(limit)
            .all()
        )
    if not rows:
        return pd.DataFrame()
    data = {
        "id": [r.id for r in rows],
        "prompt": [r.prompt for r in rows],
        "seed": [r.seed for r in rows],
        "created_at": [r.created_at for r in rows],
        "video_path": [r.video_path for r in rows],
        "thumb_path": [r.thumbnail_path for r in rows],
    }
    return pd.DataFrame(data)


def plot_history(df: pd.DataFrame):
    if df.empty:
        return None
    chart = (
        alt.Chart(df)
        .mark_bar()
        .encode(
            x=alt.X("created_at:T", title="Date"),
            y=alt.Y("count():Q", title="Videos generated"),
        )
        .properties(width=600, height=200, title="Videos per day (last 20)")
    )
    return chart
