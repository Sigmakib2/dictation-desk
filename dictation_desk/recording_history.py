"""Local recording history shared by the recorder and desktop app."""

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
import time
import wave


def recordings_dir():
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "gemini-flow" / "recordings"


@dataclass(frozen=True)
class Recording:
    path: Path
    recorded_at: float
    duration: float | None
    status: str
    transcript: str | None
    provider: str | None
    detail: str | None
    updated_at: float
    available: bool


@contextmanager
def connect():
    location = recordings_dir().parent
    location.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = location / "history.sqlite3"
    os.close(os.open(database, os.O_CREAT | os.O_RDONLY, 0o600))
    connection = sqlite3.connect(database, timeout=3)
    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS recordings (
                    path TEXT PRIMARY KEY,
                    recorded_at REAL NOT NULL,
                    duration REAL,
                    status TEXT NOT NULL DEFAULT 'saved',
                    transcript TEXT,
                    provider TEXT,
                    detail TEXT,
                    updated_at REAL NOT NULL
                )
            """)
            columns = lambda: {row[1] for row in connection.execute("PRAGMA table_info(recordings)")}
            if "provider" not in columns():
                connection.execute("BEGIN IMMEDIATE")
                if "provider" not in columns():
                    connection.execute("ALTER TABLE recordings ADD COLUMN provider TEXT")
                    connection.execute("UPDATE recordings SET provider = 'gemini' WHERE transcript IS NOT NULL")
            yield connection
    finally:
        connection.close()


def audio_metadata(path):
    recorded_at = path.stat().st_mtime
    try:
        with wave.open(str(path), "rb") as audio:
            return recorded_at, audio.getnframes() / audio.getframerate()
    except (EOFError, OSError, wave.Error):
        return recorded_at, None


def insert_recording(db, path):
    recorded_at, duration = audio_metadata(path)
    db.execute("""
        INSERT OR IGNORE INTO recordings (path, recorded_at, duration, updated_at)
        VALUES (?, ?, ?, ?)
    """, (str(path), recorded_at, duration, recorded_at))


def register_recording(path):
    with connect() as db:
        insert_recording(db, path.resolve())


def save_result(path, status, *, transcript=None, provider=None, detail=None):
    with connect() as db:
        db.execute("""
            UPDATE recordings
            SET status = ?, transcript = COALESCE(?, transcript), provider = COALESCE(?, provider),
                detail = ?, updated_at = ?
            WHERE path = ?
        """, (status, transcript, provider, detail, time.time(), str(path.resolve())))


def get_transcript(path):
    with connect() as db:
        row = db.execute("SELECT transcript FROM recordings WHERE path = ?", (str(path),)).fetchone()
    return row[0] if row else None


def list_recordings():
    with connect() as db:
        known_paths = {row[0] for row in db.execute("SELECT path FROM recordings")}
        for path in recordings_dir().glob("*.wav"):
            if path.name.startswith(".") or not path.is_file():
                continue
            path = path.resolve()
            if str(path) in known_paths:
                continue
            try:
                insert_recording(db, path)
            except FileNotFoundError:
                continue
        rows = db.execute("""
            SELECT path, recorded_at, duration, status, transcript, provider, detail, updated_at
            FROM recordings ORDER BY recorded_at DESC, path DESC
        """).fetchall()

    return [
        Recording(Path(path), *metadata, available=Path(path).is_file())
        for path, *metadata in rows
    ]
