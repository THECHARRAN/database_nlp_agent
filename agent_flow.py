"""
agent_flow.py

Agent loop: NL -> LLM -> SQL -> execute -> explain.

Assumptions:
- llm_client.chat_generate(model, messages, stream=False) -> {"text": "...", "raw": ...}
- utils.extract_sql_from_llm_response(raw_text) exists (robust cleaner/extractor)
- db_fns.create_engine_from_payload(payload) returns SQLAlchemy Engine
- db_exec.execute_sql_with_retry(engine, sql, max_rows) runs SQL safely and returns List[Dict]
- utils.redact_rows(rows) redacts PII before sending to LLM for explanation
"""

from typing import Dict, Any, List, Optional
import logging
import time
import os

from llm_client import chat_generate, build_sql_generation_messages
from utils import extract_sql_from_llm_response
from utils import (
    extract_sql_from_llm_response,  # robust cleaning/extraction
    redact_rows,
    is_sql_safe,
)
from db_exec import execute_sql_with_retry, enforce_limit, is_sql_safe


# Config via environment with sane defaults
MODEL_NAME = os.getenv("LLM_MODEL", "gemma3")
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
SQL_MAX_ROWS_DEFAULT = int(os.getenv("SQL_MAX_ROWS", "200"))

logger = logging.getLogger(__name__)


class AgentError(Exception):
    """Base exception from the agent flow."""


class LLMGenerationError(AgentError):
    pass


class SQLExecutionError(AgentError):
    pass


def build_generation_messages(schema_summary: str, nl: str, max_rows: int = SQL_MAX_ROWS_DEFAULT) -> List[Dict[str, str]]:
    """Build system/user messages for SQL generation with explicit constraints."""
    system = (
        "You are a SQL assistant. Return EXACTLY one read-only SQL statement (no commentary, no fences). "
        "Allowed: SELECT or WITH only. Do NOT include quotation marks around the statement and do NOT include "
        "escaped newlines (\\n) or extra labels like 'SQL:'; output must begin with SELECT or WITH. "
        f"Include LIMIT {max_rows} if the result might be large."
    )
    return [
        {"role": "system", "content": system},
        {"role": "system", "content": f"Schema:\n{schema_summary}"},
        {"role": "user", "content": nl},
    ]


def _call_llm_with_retries(model: str, messages: List[Dict[str, str]], max_retries: int = LLM_MAX_RETRIES) -> str:
    """
    Call LLM with simple retry logic. Returns the raw assistant text.
    Raises LLMGenerationError on repeated failure.
    """
    attempt = 0
    last_exc: Optional[Exception] = None
    while attempt <= max_retries:
        attempt += 1
        try:
            resp = chat_generate(model=model, messages=messages, stream=False)
            # chat_generate should return at least {"text": "...", "raw": ...}
            raw_text = resp.get("text") if isinstance(resp, dict) else str(resp)
            if not raw_text:
                raise LLMGenerationError("LLM returned empty text")
            return raw_text
        except Exception as e:
            last_exc = e
            logger.warning("LLM call attempt %d failed: %s", attempt, e)
            time.sleep(0.5 * attempt)  # small backoff
    raise LLMGenerationError(f"LLM failed after {max_retries+1} attempts: {last_exc}")


def generate_sql_from_nl(schema_summary: str, nl: str, max_rows: int = SQL_MAX_ROWS_DEFAULT) -> str:
    """
    Generate a SQL string from natural language using the LLM, then clean/extract it.
    Returns cleaned SQL (not yet enforced for LIMIT).
    """
    messages = build_generation_messages(schema_summary, nl, max_rows=max_rows)
    raw = _call_llm_with_retries(MODEL_NAME, messages)
    logger.debug("LLM raw output for SQL generation: %s", raw)
    sql = extract_sql_from_llm_response(raw)  # does cleaning + extraction
    if not sql:
        raise LLMGenerationError("LLM did not produce a SQL statement")
    return sql


def ask_llm_to_fix_sql(schema_summary: str, user_nl: str, original_sql: str, error_text: str, max_rows: int = SQL_MAX_ROWS_DEFAULT) -> str:
    """
    Ask the LLM (once) to propose a corrected SQL statement given an error.
    Returns new SQL or raises LLMGenerationError.
    """
    messages = [
        {"role": "system", "content": "You are a SQL assistant which corrects SQL. Output only a corrected read-only SQL statement."},
        {"role": "system", "content": f"Schema:\n{schema_summary}"},
        {"role": "user", "content": f"User NL: {user_nl}\nOriginal SQL: {original_sql}\nExecution error: {error_text}\nReturn corrected SQL only."},
    ]
    raw = _call_llm_with_retries(MODEL_NAME, messages, max_retries=0)  # single-shot
    logger.debug("LLM raw output for SQL fix: %s", raw)
    new_sql = extract_sql_from_llm_response(raw)
    if not new_sql:
        raise LLMGenerationError("LLM did not return a corrected SQL")
    return new_sql


def explain_rows_with_llm(schema_summary: str, user_nl: str, sql: str, rows: List[Dict[str, Any]]) -> str:
    """
    Ask the LLM to return a plain-English explanation of the results.
    Redact PII before sending sample rows.
    """
    sample = redact_rows(rows[:8])  # redact and limit sample
    messages = [
        {"role": "system", "content": "You are a helpful data analyst. Explain results in plain English and list caveats."},
        {"role": "system", "content": f"Schema:\n{schema_summary}"},
        {"role": "user", "content": f"User NL: {user_nl}\nSQL executed: {sql}\nSample rows: {sample}\nExplain results and caveats."},
    ]
    resp = _call_llm_with_retries(MODEL_NAME, messages)
    # resp is the raw assistant text
    return resp


def run_agent(connection_payload: Dict[str, Any], schema_summary: str, user_nl: str, max_rows: int = SQL_MAX_ROWS_DEFAULT) -> Dict[str, Any]:
    """
    Full agentic loop:
      - create engine
      - ask LLM for SQL
      - validate, enforce limit
      - execute (with retry on sanitized SQL)
      - if execution error, ask LLM to fix and retry once
      - ask LLM to explain results (PII redacted)
    Returns a dict with keys: sql, rows, explanation, elapsed_s
    Raises: LLMGenerationError, SQLExecutionError
    """
    start = time.time()
    engine = create_engine_from_payload(connection_payload)
    try:
        # 1) Generate SQL
        raw_sql = generate_sql_from_nl(schema_summary, user_nl, max_rows=max_rows)
        logger.info("Generated SQL (raw->clean): %s", raw_sql)

        # 2) Safety checks
        if not is_sql_safe(raw_sql):
            raise SQLExecutionError("Generated SQL failed safety checks")

        sql_to_run = enforce_limit(raw_sql, max_rows=max_rows)

        # 3) Execute with retry wrapper that cleans bad tokens
        try:
            rows = execute_sql_with_retry(engine, sql_to_run, max_rows=max_rows)
        except Exception as e:
            # Ask LLM to fix SQL once
            logger.warning("Execution error: %s -- asking LLM to propose a fix", e)
            try:
                corrected_sql = ask_llm_to_fix_sql(schema_summary, user_nl, raw_sql, str(e), max_rows=max_rows)
                if not is_sql_safe(corrected_sql):
                    raise SQLExecutionError("Corrected SQL failed safety checks")
                corrected_sql = enforce_limit(corrected_sql, max_rows=max_rows)
                rows = execute_sql_with_retry(engine, corrected_sql, max_rows=max_rows)
                sql_to_run = corrected_sql
            except Exception as inner_e:
                raise SQLExecutionError(f"SQL execution failed and LLM fix failed: {inner_e}") from inner_e

        # 4) Explain results (redacted)
        explanation = explain_rows_with_llm(schema_summary, user_nl, sql_to_run, rows)
        elapsed = time.time() - start

        # 5) Return audit-friendly, typed result
        result = {
            "sql": sql_to_run,
            "rows": rows,
            "explanation": explanation,
            "elapsed_s": round(elapsed, 3),
        }
        logger.info("Agent completed: rows=%d elapsed=%.3fs", len(rows), elapsed)
        return result

    finally:
        try:
            # best-effort engine dispose
            engine.dispose()
        except Exception:
            pass
