from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Clip:
    id: int
    content: str
    created_at: float
    last_used: float
    pinned: bool
    expires_at: float | None
    x: float
    y: float
    source: str


class ClipStore:
    def __init__(self, path: Path, ttl_seconds: int | None = 24 * 60 * 60) -> None:
        self.path = path
        self.ttl_seconds = ttl_seconds
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS clips (
                id INTEGER PRIMARY KEY,
                content TEXT NOT NULL UNIQUE,
                created_at REAL NOT NULL,
                last_used REAL NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0,
                expires_at REAL,
                x REAL NOT NULL,
                y REAL NOT NULL,
                source TEXT NOT NULL
            )
            """
        )
        self.connection.commit()
        self.prune_expired()

    def add(self, content: str, source: str, now: float | None = None) -> Clip | None:
        if not content or content.isspace():
            return None

        timestamp = time.time() if now is None else now
        expires_at = (
            None if self.ttl_seconds is None else timestamp + self.ttl_seconds
        )
        existing = self.connection.execute(
            "SELECT id, x, y FROM clips WHERE content = ?", (content,)
        ).fetchone()
        if existing is None:
            count = self.connection.execute("SELECT COUNT(*) FROM clips").fetchone()[0]
            x = (count % 4) * 300.0
            y = (count // 4) * 220.0
        else:
            x, y = existing["x"], existing["y"]

        self.connection.execute(
            """
            INSERT INTO clips
                (content, created_at, last_used, pinned, expires_at, x, y, source)
            VALUES (?, ?, ?, 0, ?, ?, ?, ?)
            ON CONFLICT(content) DO UPDATE SET
                last_used = excluded.last_used,
                source = excluded.source,
                expires_at = CASE
                    WHEN clips.pinned = 1 THEN NULL
                    ELSE excluded.expires_at
                END
            """,
            (content, timestamp, timestamp, expires_at, x, y, source),
        )
        self.connection.commit()
        return self.get_by_content(content)

    def get_by_content(self, content: str) -> Clip | None:
        row = self.connection.execute(
            "SELECT * FROM clips WHERE content = ?", (content,)
        ).fetchone()
        return self._to_clip(row) if row else None

    def all(self) -> list[Clip]:
        self.prune_expired()
        rows = self.connection.execute(
            "SELECT * FROM clips ORDER BY pinned DESC, last_used DESC"
        ).fetchall()
        return [self._to_clip(row) for row in rows]

    def set_pinned(self, clip_id: int, pinned: bool, now: float | None = None) -> None:
        timestamp = time.time() if now is None else now
        expires_at = (
            None
            if pinned or self.ttl_seconds is None
            else timestamp + self.ttl_seconds
        )
        self.connection.execute(
            "UPDATE clips SET pinned = ?, expires_at = ? WHERE id = ?",
            (int(pinned), expires_at, clip_id),
        )
        self.connection.commit()

    def set_position(self, clip_id: int, x: float, y: float) -> None:
        self.connection.execute(
            "UPDATE clips SET x = ?, y = ? WHERE id = ?", (x, y, clip_id)
        )
        self.connection.commit()

    def delete(self, clip_id: int) -> None:
        self.connection.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
        self.connection.commit()

    def prune_expired(self, now: float | None = None) -> int:
        timestamp = time.time() if now is None else now
        cursor = self.connection.execute(
            "DELETE FROM clips WHERE pinned = 0 AND expires_at IS NOT NULL AND expires_at <= ?",
            (timestamp,),
        )
        self.connection.commit()
        return cursor.rowcount

    def close(self) -> None:
        self.connection.close()

    @staticmethod
    def _to_clip(row: sqlite3.Row) -> Clip:
        return Clip(
            id=row["id"],
            content=row["content"],
            created_at=row["created_at"],
            last_used=row["last_used"],
            pinned=bool(row["pinned"]),
            expires_at=row["expires_at"],
            x=row["x"],
            y=row["y"],
            source=row["source"],
        )
