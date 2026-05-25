"""
验证结果积累缓存。

用于复用已验证过的文本和同一组财务声明，减少重复调用模型和公告数据源。
"""

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta


DB_PATH = os.path.join(os.path.dirname(__file__), "verification_cache.db")


def init_verification_cache(db_path: str = DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS verification_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text_hash TEXT NOT NULL UNIQUE,
                claim_signature TEXT NOT NULL,
                input_text TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                expires_at TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_verification_cache_signature
            ON verification_cache(claim_signature)
        """)


def get_cached_analysis_by_text(
    input_text: str,
    max_age_days: int = 30,
    db_path: str = DB_PATH,
) -> dict | None:
    init_verification_cache(db_path)
    text_hash = _text_hash(input_text)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM verification_cache WHERE text_hash = ?",
            (text_hash,),
        ).fetchone()
        return _load_row(conn, row, "文本完全命中", max_age_days)


def get_cached_analysis_by_claims(
    claims: list[dict],
    max_age_days: int = 30,
    db_path: str = DB_PATH,
) -> dict | None:
    signature = claim_signature(claims)
    if not signature:
        return None
    init_verification_cache(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT * FROM verification_cache
            WHERE claim_signature = ?
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (signature,),
        ).fetchone()
        return _load_row(conn, row, "声明组合命中", max_age_days)


def save_analysis_cache(
    input_text: str,
    claims: list[dict],
    report: dict,
    logic_checks: list[dict] | None = None,
    trend_checks: list[dict] | None = None,
    misleading_result: dict | None = None,
    ttl_days: int = 30,
    db_path: str = DB_PATH,
) -> None:
    signature = claim_signature(claims)
    if not signature or not report:
        return
    init_verification_cache(db_path)
    now = datetime.now()
    payload = {
        "input_text": input_text,
        "claims": claims,
        "report": report,
        "logic_checks": logic_checks or [],
        "trend_checks": trend_checks or [],
        "misleading_result": misleading_result,
        "cached_at": now.isoformat(timespec="seconds"),
    }
    if _is_all_unverified(payload):
        return
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO verification_cache(
                text_hash, claim_signature, input_text, payload_json,
                hit_count, created_at, updated_at, expires_at
            ) VALUES (?, ?, ?, ?, 0, ?, ?, ?)
            ON CONFLICT(text_hash) DO UPDATE SET
                claim_signature = excluded.claim_signature,
                input_text = excluded.input_text,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at,
                expires_at = excluded.expires_at
            """,
            (
                _text_hash(input_text),
                signature,
                input_text,
                json.dumps(payload, ensure_ascii=False),
                now.isoformat(timespec="seconds"),
                now.isoformat(timespec="seconds"),
                (now + timedelta(days=ttl_days)).isoformat(timespec="seconds"),
            ),
        )


def get_cache_stats(db_path: str = DB_PATH) -> dict:
    init_verification_cache(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT COUNT(*) AS total, COALESCE(SUM(hit_count), 0) AS hits
            FROM verification_cache
            """
        ).fetchone()
    return {"total": int(row["total"]), "hits": int(row["hits"])}


def claim_signature(claims: list[dict]) -> str:
    items = []
    for claim in claims or []:
        company = _clean_token(claim.get("company", ""))
        period = _clean_token(claim.get("period", ""))
        indicator = _normalize_indicator(claim.get("indicator", ""))
        value = _value_key(claim)
        if company and period and indicator and value:
            items.append(f"{company}|{period}|{indicator}|{value}")
    if not items:
        return ""
    canonical = "\n".join(sorted(set(items)))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _load_row(conn: sqlite3.Connection, row: sqlite3.Row | None, hit_type: str, max_age_days: int) -> dict | None:
    if not row:
        return None
    if _is_expired(row, max_age_days):
        return None
    payload = json.loads(row["payload_json"])
    if _is_all_unverified(payload):
        conn.execute("DELETE FROM verification_cache WHERE id = ?", (row["id"],))
        return None
    conn.execute(
        "UPDATE verification_cache SET hit_count = hit_count + 1, updated_at = ? WHERE id = ?",
        (datetime.now().isoformat(timespec="seconds"), row["id"]),
    )
    payload["_cache"] = {
        "hit": True,
        "hit_type": hit_type,
        "hit_count": int(row["hit_count"]) + 1,
        "cached_at": payload.get("cached_at", row["created_at"]),
        "updated_at": row["updated_at"],
    }
    return payload


def _is_all_unverified(payload: dict) -> bool:
    report = payload.get("report") or {}
    total = int(report.get("total") or 0)
    matched = int(report.get("matched") or 0)
    not_found = int(report.get("not_found") or 0)
    return total > 0 and matched == 0 and not_found == total


def _is_expired(row: sqlite3.Row, max_age_days: int) -> bool:
    if max_age_days <= 0:
        return False
    now = datetime.now()
    expires_at = row["expires_at"]
    if expires_at:
        try:
            return datetime.fromisoformat(expires_at) < now
        except ValueError:
            pass
    try:
        updated_at = datetime.fromisoformat(row["updated_at"])
        return updated_at < now - timedelta(days=max_age_days)
    except ValueError:
        return True


def _text_hash(input_text: str) -> str:
    return hashlib.sha256(_normalize_text(input_text).encode("utf-8")).hexdigest()


def _normalize_text(input_text: str) -> str:
    return re.sub(r"\s+", "", input_text or "").strip().lower()


def _clean_token(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def _normalize_indicator(indicator: object) -> str:
    value = _clean_token(indicator)
    aliases = {
        "营收": "营业收入",
        "收入": "营业收入",
        "净利": "净利润",
        "经营现金流净额": "经营现金流",
        "经营活动现金流净额": "经营现金流",
    }
    return aliases.get(value, value)


def _value_key(claim: dict) -> str:
    claimed_min = claim.get("claimed_min")
    claimed_max = claim.get("claimed_max")
    if claimed_min is not None and claimed_max is not None:
        return f"{_round_number(claimed_min)}~{_round_number(claimed_max)}"
    claimed_number = claim.get("claimed_number")
    if claimed_number is None:
        return ""
    return _round_number(claimed_number)


def _round_number(value: object) -> str:
    try:
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(value)
