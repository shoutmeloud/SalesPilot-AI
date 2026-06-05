"""
storage/database.py — SQLite persistence layer
Manages calls, reps, and coaching history.
"""

import sqlite3
import json
import uuid
from datetime import datetime, timezone
from typing import Optional
from contextlib import contextmanager
import os

from ..config import settings

DB_PATH = settings.database_url.replace("sqlite:///", "")


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Create tables if they don't exist."""
    os.makedirs(settings.upload_dir, exist_ok=True)
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS reps (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                email       TEXT,
                slack_user_id TEXT,
                avatar_color TEXT DEFAULT '#6366f1',
                created_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS calls (
                id               TEXT PRIMARY KEY,
                rep_id           TEXT NOT NULL,
                rep_name         TEXT NOT NULL,
                call_date        TEXT NOT NULL,
                duration_seconds INTEGER DEFAULT 0,
                audio_filename   TEXT,
                transcript       TEXT,
                status           TEXT DEFAULT 'pending',
                overall_score    INTEGER,
                grade            TEXT,
                analysis_json    TEXT,
                source           TEXT DEFAULT 'upload',
                prospect_name    TEXT,
                notes            TEXT,
                slack_sent       INTEGER DEFAULT 0,
                created_at       TEXT NOT NULL,
                updated_at       TEXT NOT NULL,
                FOREIGN KEY (rep_id) REFERENCES reps(id)
            );

            CREATE INDEX IF NOT EXISTS idx_calls_rep    ON calls(rep_id);
            CREATE INDEX IF NOT EXISTS idx_calls_date   ON calls(call_date);
            CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status);
        """)


# ─── Reps ────────────────────────────────────────────────────────────────────

def create_rep(name: str, email: str = "", slack_user_id: str = "", avatar_color: str = "#6366f1") -> dict:
    rep_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO reps (id, name, email, slack_user_id, avatar_color, created_at) VALUES (?,?,?,?,?,?)",
            (rep_id, name, email, slack_user_id, avatar_color, now),
        )
    return get_rep(rep_id)


def get_rep(rep_id: str) -> Optional[dict]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM reps WHERE id = ?", (rep_id,)).fetchone()
        return dict(row) if row else None


def get_rep_by_name(name: str) -> Optional[dict]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM reps WHERE name = ?", (name,)).fetchone()
        return dict(row) if row else None


def list_reps() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM reps ORDER BY name").fetchall()
        return [dict(r) for r in rows]


def get_or_create_rep(name: str, email: str = "") -> dict:
    rep = get_rep_by_name(name)
    if rep:
        return rep
    colors = ["#6366f1", "#f97316", "#22c55e", "#3b82f6", "#ec4899", "#8b5cf6", "#14b8a6"]
    color = colors[hash(name) % len(colors)]
    return create_rep(name, email, avatar_color=color)


# ─── Calls ───────────────────────────────────────────────────────────────────

def create_call(
    rep_name: str,
    call_date: str,
    source: str = "upload",
    prospect_name: str = "",
    duration_seconds: int = 0,
    audio_filename: str = "",
    transcript: str = "",
    notes: str = "",
) -> dict:
    rep = get_or_create_rep(rep_name)
    call_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        conn.execute(
            """INSERT INTO calls
               (id, rep_id, rep_name, call_date, duration_seconds, audio_filename,
                transcript, status, source, prospect_name, notes, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (call_id, rep["id"], rep_name, call_date, duration_seconds,
             audio_filename, transcript, "pending", source, prospect_name, notes, now, now),
        )
    return get_call(call_id)


def get_call(call_id: str) -> Optional[dict]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        if d.get("analysis_json"):
            try:
                d["analysis"] = json.loads(d["analysis_json"])
            except Exception:
                d["analysis"] = None
        else:
            d["analysis"] = None
        return d


def update_call(call_id: str, **kwargs) -> Optional[dict]:
    now = datetime.now(timezone.utc).isoformat()
    kwargs["updated_at"] = now
    if "analysis" in kwargs:
        kwargs["analysis_json"] = json.dumps(kwargs.pop("analysis"))
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    values = list(kwargs.values()) + [call_id]
    with get_db() as conn:
        conn.execute(f"UPDATE calls SET {sets} WHERE id = ?", values)
    return get_call(call_id)


def list_calls(
    rep_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    query = "SELECT * FROM calls WHERE 1=1"
    params: list = []
    if rep_id:
        query += " AND rep_id = ?"
        params.append(rep_id)
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY call_date DESC LIMIT ? OFFSET ?"
    params += [limit, offset]

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
        calls = []
        for row in rows:
            d = dict(row)
            if d.get("analysis_json"):
                try:
                    d["analysis"] = json.loads(d["analysis_json"])
                except Exception:
                    d["analysis"] = None
            else:
                d["analysis"] = None
            calls.append(d)
        return calls


def get_rep_stats(rep_id: str) -> dict:
    with get_db() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*) as total_calls,
                AVG(overall_score) as avg_score,
                MAX(overall_score) as best_score,
                MIN(overall_score) as worst_score,
                COUNT(CASE WHEN overall_score >= 80 THEN 1 END) as excellent_calls,
                COUNT(CASE WHEN status = 'complete' THEN 1 END) as analyzed_calls
            FROM calls WHERE rep_id = ? AND status = 'complete'
        """, (rep_id,)).fetchone()
        return dict(row) if row else {}


def get_dashboard_stats() -> dict:
    with get_db() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*) as total_calls,
                AVG(overall_score) as avg_score,
                COUNT(DISTINCT rep_id) as active_reps,
                COUNT(CASE WHEN overall_score >= 80 THEN 1 END) as excellent_calls
            FROM calls WHERE status = 'complete'
        """).fetchone()

        top_rep = conn.execute("""
            SELECT rep_name, AVG(overall_score) as avg_score, COUNT(*) as calls
            FROM calls WHERE status = 'complete'
            GROUP BY rep_id ORDER BY avg_score DESC LIMIT 1
        """).fetchone()

        weekly = conn.execute("""
            SELECT
                strftime('%Y-%W', call_date) as week,
                AVG(overall_score) as avg_score,
                COUNT(*) as calls
            FROM calls WHERE status = 'complete'
            GROUP BY week ORDER BY week DESC LIMIT 8
        """).fetchall()

        return {
            "overview": dict(row) if row else {},
            "top_rep": dict(top_rep) if top_rep else None,
            "weekly_trend": [dict(w) for w in weekly],
        }


def get_leaderboard() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute("""
            SELECT
                r.id, r.name, r.avatar_color,
                COUNT(c.id) as total_calls,
                AVG(c.overall_score) as avg_score,
                MAX(c.overall_score) as best_score,
                COUNT(CASE WHEN c.overall_score >= 80 THEN 1 END) as excellent_calls
            FROM reps r
            LEFT JOIN calls c ON r.id = c.rep_id AND c.status = 'complete'
            GROUP BY r.id
            ORDER BY avg_score DESC
        """).fetchall()
        return [dict(r) for r in rows]
