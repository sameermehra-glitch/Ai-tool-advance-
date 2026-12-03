# src/db/models.py
from datetime import datetime
from pathlib import Path
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

SQLITE_PATH = Path(__file__).resolve().parent.parent.parent / "history.db"
engine = create_engine(f"sqlite:///{SQLITE_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class VideoHistory(Base):
    __tablename__ = "video_history"
    id = Column(Integer, primary_key=True, index=True)
    prompt = Column(String, nullable=False)
    seed = Column(Integer, nullable=False)
    video_path = Column(String, nullable=False)
    thumbnail_path = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("prompt", "seed", name="_prompt_seed_uc"),)


def init_db():
    Base.metadata.create_all(bind=engine)
