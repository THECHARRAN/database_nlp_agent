# db_exec.py
"""
Database execution helpers.

Provides:
- is_sql_safe(sql) -> bool
- enforce_limit(sql, max_rows) -> str
- execute_sql(engine, sql, params=None, max_rows=200) -> List[Dict[str, Any]]
- execute_sql_with_retry(engine, raw_sql, params=None, max_rows=200) -> List[Dict[str, Any]]

Notes:
- Engine should be a SQLAlchemy Engine created with appropriate connect_args (timeouts).
- For production, prefer read-only DB user credentials and driver-level statement timeouts.
"""

from typing import Any, Dict, List, Optional
import re
import logging
import time

from sqlalchemy import text
from sqlalchemy.engine import Engine, Connection, Result
from sqlalchemy.exc import SQLAlchemyError, OperationalError

from utils import clean_sql  # assumes you placed clean_sql / extract_sql in utils.py

logger = logging.getLogger(__name__)

# Safety patterns
# Only allow SELECT and WITH at top-level
_ALLOWED_TOP_LEVEL = re.compile(r'^\s*(SELECT|WITH)\b', re.IGNORECASE)
# Disallow destructive keywords anywhere
_DISALLOWED = re.compile(r'\b(DROP|DELETE|UPDATE|INSERT|ALTER|ATTACH|PRAGMA|TRUNCATE)\b', re.IGNORECASE)

# Exceptions
class SQLExecutionError(Exception):
    """Raised when SQL execution fails irrecoverably."""

class UnsafeSQLError(Exception):
    """Raised when SQL fails safety checks."""


def is_sql_safe(sql: str) -> bool:
    """
    Basic SQL safety check.
    Returns True if top-level statement is SELECT or WITH and no disallowed keywords are present.
    This is conservative — for production, replace/augment with formal SQL parser or allow-list approach.
    """
    if not sql or not isinstance(sql, str):
        return False
    if not _ALLOWED_TOP_LEVEL.search(sql):
        return False
    if _DISALLOWED.search(sql):
        return False
    return True


def enforce_limit(sql: str, max_rows: int = 200) -> str:
    """
    Append a LIMIT clause if not present.
    Very naive: if query already contains LIMIT (anywhere), leaves it unchanged.
    """
    if re.search(r'\bLIMIT\b', sql, re.IGNORECASE):
        return sql
    # Append LIMIT at end before any trailing semicolon
    return sql.rstrip().rstrip(';') + f" LIMIT {int(max_rows)};"


def _rows_from_result(result: Result) -> List[Dict[str, Any]]:
    """Convert SQLAlchemy Result into list[dict]."""
    keys = result.keys()
    rows = []
    for r in result.fetchall():
        # r can be Row or tuple - map by keys
        try:
            rows.append({k: r[k] for k in keys})
        except Exception:
            # fallback - zip by position
            rows.append(dict(zip(keys, list(r))))
    return rows


def execute_sql(
    engine: Engine,
    sql: str,
    params: Optional[Dict[str, Any]] = None,
    max_rows: int = 200,
) -> List[Dict[str, Any]]:
    """
    Execute a read-only SQL query using SQLAlchemy Engine and return rows as list of dicts.

    - Validates SQL with is_sql_safe.
    - Enforces a LIMIT if none present.
    - Params is a mapping for parameterized queries (recommended over string interpolation).
    - Caller should create engine with appropriate connect timeouts and pool settings.
    """
    if not isinstance(sql, str):
        raise SQLExecutionError("SQL must be a string")

    # Safety check
    if not is_sql_safe(sql):
        logger.error("SQL failed safety checks: %s", sql[:200])
        raise UnsafeSQLError("SQL failed safety checks (only SELECT/ WITH allowed, destructive keywords banned)")

    # Enforce limit
    sql_to_run = enforce_limit(sql, max_rows=max_rows)

    logger.debug("Executing SQL: %s", sql_to_run if len(sql_to_run) < 1000 else (sql_to_run[:1000] + "..."))

    try:
        # Use a fresh connection context
        with engine.connect() as conn:
            # Some dialects accept execution options or statement timeouts per-connection.
            # Example (Postgres): conn = conn.execution_options(statement_timeout=5000)
            result = conn.execute(text(sql_to_run), params or {})
            # if result.returns_rows is False, there are no rows (e.g., DDL), but we expect only SELECTs.
            if not getattr(result, "returns_rows", True):
                return []
            rows = _rows_from_result(result)
            return rows
    except SQLAlchemyError as e:
        logger.exception("SQLAlchemyError executing query")
        raise SQLExecutionError(f"SQL execution failed: {e}") from e
    except Exception as e:
        logger.exception("Unexpected error executing SQL")
        raise SQLExecutionError(f"Unexpected SQL execution error: {e}") from e


def execute_sql_with_retry(
    engine: Engine,
    raw_sql: str,
    params: Optional[Dict[str, Any]] = None,
    max_rows: int = 200,
) -> List[Dict[str, Any]]:
    """
    Execute SQL but if execution fails with typical syntax/token errors caused by
    LLM output formatting, attempt cleaning (via utils.clean_sql) and retry once.

    Behavior:
    - First attempts to run raw_sql as-is (after safety checks/enforce_limit).
    - On OperationalError/SQL syntax errors, performs clean_sql(raw_sql) and retries once.
    - If retry fails or cleaned SQL is unsafe, raises SQLExecutionError.
    """
    # Quick sanity
    if not raw_sql or not isinstance(raw_sql, str):
        raise SQLExecutionError("No SQL provided to execute")

    # First try
    try:
        return execute_sql(engine, raw_sql, params=params, max_rows=max_rows)
    except Exception as e:
        # Detect likely syntax/operational errors to attempt cleaning
        msg = str(e).lower()
        is_syntax_like = any(k in msg for k in ("syntax error", "unrecognized token", "operationalerror", "sqlite3", "parse error"))
        if not is_syntax_like:
            # Not a syntax-like error — re-raise wrapped
            raise

        # Attempt to clean and retry once
        cleaned = clean_sql(raw_sql)
        if cleaned == raw_sql:
            # Nothing to try
            raise SQLExecutionError(f"SQL failed and cleaning did not change it: {e}") from e

        # Safety check cleaned SQL
        if not is_sql_safe(cleaned):
            raise SQLExecutionError("Cleaned SQL failed safety checks; aborting")

        logger.info("Retrying with cleaned SQL")
        try:
            return execute_sql(engine, cleaned, params=params, max_rows=max_rows)
        except Exception as e2:
            logger.exception("Retry with cleaned SQL failed")
            raise SQLExecutionError(f"SQL failed after retry: {e2}") from e2
