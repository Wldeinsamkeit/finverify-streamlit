"""
用户反馈积累模板。
"""

import hashlib
import json
import os
import sqlite3
from datetime import datetime


DB_PATH = os.path.join(os.path.dirname(__file__), "feedback.db")


def init_feedback_db(db_path: str = DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                input_hash TEXT NOT NULL,
                input_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS claim_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                company TEXT,
                indicator TEXT,
                period TEXT,
                claimed_value TEXT,
                system_status TEXT,
                user_label TEXT NOT NULL,
                correction TEXT,
                note TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(run_id) REFERENCES runs(id)
            )
        """)


def create_run(input_text: str, db_path: str = DB_PATH) -> int:
    init_feedback_db(db_path)
    input_hash = hashlib.sha256(input_text.encode("utf-8")).hexdigest()
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO runs(input_hash, input_text, created_at) VALUES (?, ?, ?)",
            (input_hash, input_text, datetime.now().isoformat(timespec="seconds")),
        )
        return int(cursor.lastrowid)


def save_claim_feedback(
    run_id: int,
    result: dict,
    user_label: str,
    correction: str = "",
    note: str = "",
    db_path: str = DB_PATH,
) -> None:
    init_feedback_db(db_path)
    claim = result.get("claim", {})
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO claim_feedback(
                run_id, company, indicator, period, claimed_value, system_status,
                user_label, correction, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                claim.get("company", ""),
                claim.get("indicator", ""),
                claim.get("period", ""),
                str(claim.get("claimed_value", "")),
                result.get("status", ""),
                user_label,
                correction,
                note,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def get_feedback_summary(db_path: str = DB_PATH) -> dict:
    init_feedback_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) AS n FROM claim_feedback").fetchone()["n"]
        by_label_rows = conn.execute(
            "SELECT user_label, COUNT(*) AS n FROM claim_feedback GROUP BY user_label ORDER BY n DESC"
        ).fetchall()
        recent_rows = conn.execute(
            """
            SELECT company, indicator, period, claimed_value, system_status, user_label, correction, note, created_at
            FROM claim_feedback
            ORDER BY id DESC
            LIMIT 8
            """
        ).fetchall()
    return {
        "total": total,
        "by_label": {row["user_label"]: row["n"] for row in by_label_rows},
        "recent": [dict(row) for row in recent_rows],
    }


def export_feedback_json(db_path: str = DB_PATH) -> str:
    summary = get_feedback_summary(db_path)
    return json.dumps(summary, ensure_ascii=False, indent=2)
