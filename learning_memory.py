"""Persist course progress separately from the shared account store."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from learning_curriculum import CHAPTERS


@contextmanager
def _database(account_path):
    path = Path(account_path).with_suffix(".learning.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS course_progress (
            user_id TEXT PRIMARY KEY, chapter TEXT NOT NULL, positions TEXT NOT NULL
        )""")
        with db:
            yield db
    finally:
        db.close()


def _read(db, user_id):
    if not user_id:
        raise PermissionError("Sign in to access learning progress.")
    row = db.execute("SELECT chapter, positions FROM course_progress WHERE user_id=?", (user_id,)).fetchone()
    return (row[0], json.loads(row[1])) if row else ("prologue", {})


def read_progress(account_path, user_id) -> tuple[str, dict]:
    with _database(account_path) as db:
        return _read(db, user_id)


def is_complete(chapter: str, positions: dict) -> bool:
    return positions.get(chapter, 0) >= len(CHAPTERS[chapter][2])


def select_chapter(account_path, user_id, chapter) -> None:
    if chapter not in CHAPTERS:
        raise ValueError("Unknown chapter.")
    with _database(account_path) as db:
        db.execute("BEGIN IMMEDIATE")
        _, positions = _read(db, user_id)
        if chapter != "prologue" and not is_complete("prologue", positions):
            raise PermissionError("Complete the prologue to unlock this chapter.")
        _save(db, user_id, chapter, positions)


def record_understanding(account_path, user_id, chapter, topic_index) -> bool:
    """Advance exactly one reviewed topic once, even if a response is submitted twice."""
    with _database(account_path) as db:
        db.execute("BEGIN IMMEDIATE")
        current, positions = _read(db, user_id)
        if current != chapter or positions.get(chapter, 0) != topic_index or is_complete(chapter, positions):
            return False
        positions[chapter] = topic_index + 1
        _save(db, user_id, chapter, positions)
        return True


def _save(db, user_id, chapter, positions):
    db.execute("""INSERT INTO course_progress VALUES (?, ?, ?)
                  ON CONFLICT(user_id) DO UPDATE SET chapter=excluded.chapter,positions=excluded.positions""",
               (user_id, chapter, json.dumps(positions)))
