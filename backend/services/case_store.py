"""SQLite persistence for processed cases and per-document extracted JSON.

Designed as a small repository layer so the web app can later swap in the main
site's database without changing API or pipeline code. Each operation opens a
short-lived connection (WAL mode) so FastAPI threadpool workers can safely save
and query results concurrently.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    case_name TEXT NOT NULL,
    reference TEXT,
    status TEXT NOT NULL DEFAULT 'completed',
    document_count INTEGER NOT NULL DEFAULT 0,
    completed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    document_types TEXT NOT NULL DEFAULT '[]',
    total_original_chars INTEGER NOT NULL DEFAULT 0,
    total_summary_chars INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS case_documents (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    document_index INTEGER NOT NULL,
    filename TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    document_type TEXT NOT NULL DEFAULT 'Other',
    document_type_hint TEXT,
    model TEXT,
    document_json TEXT,
    original_char_count INTEGER NOT NULL DEFAULT 0,
    cleaned_char_count INTEGER NOT NULL DEFAULT 0,
    summary_char_count INTEGER NOT NULL DEFAULT 0,
    reduction_percent REAL NOT NULL DEFAULT 0,
    processing_ms REAL NOT NULL DEFAULT 0,
    warnings TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_case_documents_case_id ON case_documents(case_id);
CREATE INDEX IF NOT EXISTS idx_cases_created_at ON cases(created_at);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _loads_dict(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


class SQLiteCaseRepository:
    """Thread-safe-enough SQLite store for cases and their document JSON results."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._init_lock = threading.Lock()
        self._initialized = False

    def _ensure_schema(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), timeout=30)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(_SCHEMA_SQL)
                conn.commit()
            finally:
                conn.close()
            self._initialized = True

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self._ensure_schema()
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _case_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "case_name": row["case_name"],
            "reference": row["reference"],
            "status": row["status"],
            "document_count": row["document_count"],
            "completed_count": row["completed_count"],
            "failed_count": row["failed_count"],
            "document_types": _loads_list(row["document_types"]),
            "total_original_chars": row["total_original_chars"],
            "total_summary_chars": row["total_summary_chars"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _document_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "case_id": row["case_id"],
            "document_index": row["document_index"],
            "filename": row["filename"],
            "status": row["status"],
            "error": row["error"],
            "document_type": row["document_type"],
            "document_type_hint": row["document_type_hint"],
            "model": row["model"],
            "document_json": _loads_dict(row["document_json"]),
            "original_char_count": row["original_char_count"],
            "cleaned_char_count": row["cleaned_char_count"],
            "summary_char_count": row["summary_char_count"],
            "reduction_percent": row["reduction_percent"],
            "processing_ms": row["processing_ms"],
            "warnings": _loads_list(row["warnings"]),
            "created_at": row["created_at"],
        }

    def save_case(self, case_record: dict[str, Any]) -> dict[str, Any]:
        case_id = _optional_str(case_record.get("id"))
        if not case_id:
            raise ValueError("case_record requires a non-empty 'id'.")
        now = _utc_now()
        created_at = _optional_str(case_record.get("created_at")) or now
        updated_at = _optional_str(case_record.get("updated_at")) or created_at
        documents = case_record.get("documents") or []

        with self._connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO cases (
                        id, case_name, reference, status, document_count, completed_count,
                        failed_count, document_types, total_original_chars, total_summary_chars,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        case_id,
                        _optional_str(case_record.get("case_name")) or "Untitled Case",
                        _optional_str(case_record.get("reference")),
                        _optional_str(case_record.get("status")) or "completed",
                        int(case_record.get("document_count") or len(documents)),
                        int(case_record.get("completed_count") or 0),
                        int(case_record.get("failed_count") or 0),
                        json.dumps(list(case_record.get("document_types") or []), ensure_ascii=False),
                        int(case_record.get("total_original_chars") or 0),
                        int(case_record.get("total_summary_chars") or 0),
                        created_at,
                        updated_at,
                    ),
                )
                for idx, doc in enumerate(documents, start=1):
                    conn.execute(
                        """
                        INSERT INTO case_documents (
                            id, case_id, document_index, filename, status, error, document_type,
                            document_type_hint, model, document_json, original_char_count,
                            cleaned_char_count, summary_char_count, reduction_percent,
                            processing_ms, warnings, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(doc.get("id") or f"{case_id}-doc-{idx}"),
                            case_id,
                            int(doc.get("document_index") or idx),
                            str(doc.get("filename") or f"document-{idx}.txt"),
                            str(doc.get("status") or "completed"),
                            _optional_str(doc.get("error")),
                            str(doc.get("document_type") or "Other"),
                            _optional_str(doc.get("document_type_hint")),
                            _optional_str(doc.get("model")),
                            (
                                json.dumps(doc["document_json"], ensure_ascii=False)
                                if doc.get("document_json") is not None
                                else None
                            ),
                            int(doc.get("original_char_count") or 0),
                            int(doc.get("cleaned_char_count") or 0),
                            int(doc.get("summary_char_count") or 0),
                            float(doc.get("reduction_percent") or 0.0),
                            float(doc.get("processing_ms") or 0.0),
                            json.dumps(list(doc.get("warnings") or []), ensure_ascii=False),
                            _optional_str(doc.get("created_at")) or created_at,
                        ),
                    )
        return self.get_case(case_id) or {}

    def list_cases(self, *, search: str | None = None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        safe_limit = _clamp_int(limit, 50, 1, 200)
        safe_offset = _clamp_int(offset, 0, 0, 1_000_000)

        where_sql = ""
        params: list[Any] = []
        if search and search.strip():
            pattern = f"%{_escape_like(search.strip())}%"
            where_sql = (
                "WHERE c.case_name LIKE ? ESCAPE '\\' "
                "OR COALESCE(c.reference, '') LIKE ? ESCAPE '\\' "
                "OR c.document_types LIKE ? ESCAPE '\\' "
                "OR EXISTS (SELECT 1 FROM case_documents d WHERE d.case_id = c.id AND d.filename LIKE ? ESCAPE '\\')"
            )
            params = [pattern, pattern, pattern, pattern]

        with self._connection() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM cases c {where_sql}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT c.* FROM cases c {where_sql} ORDER BY c.created_at DESC, c.rowid DESC LIMIT ? OFFSET ?",
                [*params, safe_limit, safe_offset],
            ).fetchall()
        return {"cases": [self._case_from_row(row) for row in rows], "total": int(total)}

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            doc_rows = conn.execute(
                "SELECT * FROM case_documents WHERE case_id = ? ORDER BY document_index ASC, rowid ASC",
                (case_id,),
            ).fetchall()
        case = self._case_from_row(row)
        case["documents"] = [self._document_from_row(doc_row) for doc_row in doc_rows]
        return case

    def get_document(self, case_id: str, document_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM case_documents WHERE case_id = ? AND id = ?",
                (case_id, document_id),
            ).fetchone()
        return self._document_from_row(row) if row is not None else None

    def delete_case(self, case_id: str) -> bool:
        with self._connection() as conn:
            with conn:
                cursor = conn.execute("DELETE FROM cases WHERE id = ?", (case_id,))
        return cursor.rowcount > 0
