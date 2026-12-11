"""과거 제안서 보관함 (SQLite). 앱을 껐다 켜도 올린 과거 제안서가 유지된다.

- DB 파일: data/proposalfit.db (환경변수 PROPOSALFIT_DB로 바꿀 수 있음). .gitignore로 커밋에서 제외한다.
- 원본 파일이 아니라 추출한 텍스트만 저장한다. 같은 내용(SHA-256 일치)은 한 번만 저장한다.
"""
import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "proposalfit.db"


def _db_path() -> str:
    return os.getenv("PROPOSALFIT_DB") or str(DEFAULT_DB)


def _connect() -> sqlite3.Connection:
    path = _db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS past_proposals (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               name TEXT NOT NULL,
               sha256 TEXT NOT NULL UNIQUE,
               text TEXT NOT NULL,
               created_at TEXT NOT NULL)""")
    return con


def save_proposal(name: str, text: str) -> bool:
    """저장했으면 True, 같은 내용이 이미 있으면 False."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    with _connect() as con:
        cur = con.execute(
            "INSERT OR IGNORE INTO past_proposals(name, sha256, text, created_at) VALUES (?, ?, ?, ?)",
            (name, digest, text, datetime.now().isoformat(timespec="seconds")))
        saved = cur.rowcount == 1
    con.close()
    return saved


def list_proposals() -> list[dict]:
    with _connect() as con:
        rows = con.execute(
            "SELECT id, name, length(text) AS chars, created_at FROM past_proposals ORDER BY id").fetchall()
    con.close()
    return [dict(r) for r in rows]


def load_proposals() -> list[tuple[str, str]]:
    """[(파일명, 텍스트)]"""
    with _connect() as con:
        rows = con.execute("SELECT name, text FROM past_proposals ORDER BY id").fetchall()
    con.close()
    return [(r["name"], r["text"]) for r in rows]


def delete_proposal(pid: int) -> None:
    with _connect() as con:
        con.execute("DELETE FROM past_proposals WHERE id = ?", (pid,))
    con.close()
