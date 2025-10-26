# db_exec.py (snippet)
from sqlalchemy import text
from typing import List, Dict, Any

# conservative safety check (simple)
DISALLOWED = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "ATTACH"]

def is_sql_safe(sql: str) -> bool:
    s = sql.upper()
    return not any(k in s for k in DISALLOWED) and (s.strip().startswith("SELECT") or s.strip().upper().startswith("WITH"))

def enforce_limit(sql: str, max_rows:int=200) -> str:
    if "LIMIT" in sql.upper():
        return sql
    return sql.rstrip().rstrip(";") + f" LIMIT {max_rows};"

def execute_sql(engine, sql:str, params:Dict[str,Any]=None, max_rows:int=200) -> List[Dict[str,Any]]:
    if not is_sql_safe(sql):
        raise ValueError("unsafe SQL detected")
    sql = enforce_limit(sql, max_rows=max_rows)
    with engine.connect() as conn:
        res = conn.execute(text(sql), params or {})
        cols = res.keys()
        rows = [dict(zip(cols, r)) for r in res.fetchall()]
    return rows
