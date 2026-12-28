"""
ذخیره‌سازی جلسه‌ها (Phase 4) با SQLite

اصول حریم خصوصی:
- دانش‌آموز فقط با «کد مستعار» شناخته می‌شود (نام واقعی لازم نیست).
- متن خام و رویدادهای تایپ ذخیره نمی‌شوند؛ فقط شاخص‌ها و جفت‌های خطا.
- حذف کامل داده‌های یک کد با delete_student ممکن است.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .normalizer import NormalizerOptions, normalize

_CODE_RE = re.compile(r"^[\w\u0600-\u06FF\u200c\- ]{1,40}$")
_CODE_OPTS = NormalizerOptions(digits="keep", fix_zwnj_spacing=False)

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    words INTEGER, sentences INTEGER, seconds REAL,
    wpm REAL, active_wpm REAL,
    total_errors INTEGER, error_rate REAL,
    correction_rate REAL, pause_count INTEGER, longest_pause REAL,
    paste INTEGER NOT NULL DEFAULT 0,
    by_type TEXT NOT NULL DEFAULT '{}',
    errors TEXT NOT NULL DEFAULT '[]',
    keys TEXT NOT NULL DEFAULT '{}',
    kind TEXT NOT NULL DEFAULT 'free',
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_sessions_student ON sessions(student_id, created_at);
"""

_COLS = ["words", "sentences", "seconds", "wpm", "active_wpm", "total_errors", "error_rate",
         "correction_rate", "pause_count", "longest_pause"]


def clean_student_code(raw: str | None) -> str | None:
    """کد را استاندارد می‌کند. خالی -> None، نامعتبر -> ValueError."""
    if raw is None:
        return None
    code = normalize(raw, _CODE_OPTS).strip().lower()
    if not code:
        return None
    if not _CODE_RE.match(code):
        raise ValueError("invalid student code")
    return code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Storage:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as c, c:
            c.executescript(SCHEMA)
            # مهاجرت: دیتابیس‌های قدیمی ستون keys ندارند
            cols = {r["name"] for r in c.execute("PRAGMA table_info(sessions)")}
            for col, ddl in (("keys", "TEXT NOT NULL DEFAULT '{}'"),
                             ("kind", "TEXT NOT NULL DEFAULT 'free'"),
                             ("meta", "TEXT NOT NULL DEFAULT '{}'")):
                if col not in cols:
                    c.execute(f"ALTER TABLE sessions ADD COLUMN {col} {ddl}")

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def save_session(self, code: str, rec: dict, kind: str = "free") -> dict:
        """جلسه را ذخیره می‌کند و {id, number} را برمی‌گرداند (number = شمارهٔ جلسه از همین نوع برای این کد).

        kind: «free» = نوشتن آزاد، «practice» = تمرین هدفمند (در تحلیل پیشرفت وارد نمی‌شود).
        """
        if kind not in ("free", "practice"):
            raise ValueError("invalid kind")
        created = rec.get("created_at") or _now()
        with closing(self._conn()) as c, c:
            c.execute("INSERT OR IGNORE INTO students(code, created_at) VALUES (?, ?)", (code, created))
            sid = c.execute("SELECT id FROM students WHERE code = ?", (code,)).fetchone()["id"]
            cur = c.execute(
                f"INSERT INTO sessions(student_id, created_at, paste, by_type, errors, keys, kind, meta, {', '.join(_COLS)}) "
                f"VALUES (?, ?, ?, ?, ?, ?, ?, ?, {', '.join('?' * len(_COLS))})",
                [sid, created, int(bool(rec.get("paste"))),
                 json.dumps(rec.get("by_type") or {}, ensure_ascii=False),
                 json.dumps(rec.get("errors") or [], ensure_ascii=False),
                 json.dumps(rec.get("keys") or {}), kind,
                 json.dumps(rec.get("meta") or {}, ensure_ascii=False),
                 *[rec.get(k) for k in _COLS]],
            )
            number = c.execute("SELECT COUNT(*) AS n FROM sessions WHERE student_id = ? AND kind = ?",
                               (sid, kind)).fetchone()["n"]
            return {"id": cur.lastrowid, "number": number, "kind": kind}

    def list_sessions(self, code: str, limit: int = 200, kind: str = "free") -> list[dict]:
        """kind: «free» (پیش‌فرض، برای تحلیل پیشرفت)، «practice» یا «all»."""
        where, args = ("", [code]) if kind == "all" else (" AND s.kind = ?", [code, kind])
        with closing(self._conn()) as c:
            rows = c.execute(
                "SELECT s.* FROM sessions s JOIN students st ON st.id = s.student_id "
                f"WHERE st.code = ?{where} ORDER BY s.created_at, s.id LIMIT ?", (*args, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["by_type"] = json.loads(d["by_type"])
            d["errors"] = json.loads(d["errors"])
            d["keys"] = json.loads(d.get("keys") or "{}")
            d["meta"] = json.loads(d.get("meta") or "{}")
            d["paste"] = bool(d["paste"])
            out.append(d)
        return out

    def delete_student(self, code: str) -> int:
        """همهٔ داده‌های یک کد را حذف می‌کند؛ تعداد جلسه‌های حذف‌شده را برمی‌گرداند."""
        with closing(self._conn()) as c, c:
            row = c.execute("SELECT id FROM students WHERE code = ?", (code,)).fetchone()
            if not row:
                return 0
            n = c.execute("SELECT COUNT(*) AS n FROM sessions WHERE student_id = ?", (row["id"],)).fetchone()["n"]
            c.execute("DELETE FROM students WHERE id = ?", (row["id"],))  # sessions با CASCADE حذف می‌شوند
            return n
