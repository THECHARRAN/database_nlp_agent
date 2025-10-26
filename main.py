# main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any
from sqlalchemy import create_engine, text, inspect
import re, json, sqlite3, time
from pathlib import Path
from ollama import Client

# ---------- CONFIG ----------
DB_FILE = "demo.db"
MODEL_NAME = "gemma3"   # <<< change this to the model you pulled (see `ollama list`)
OLLAMA_HOST = "http://localhost:11434"
MAX_ROWS_DEFAULT = 200

# ---------- Ensure demo DB exists (lightweight seed) ----------
def create_demo_db():
    dbf = Path(DB_FILE)
    if dbf.exists():
        return
    import sqlite3
    conn = sqlite3.connect(dbf)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE Sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        region TEXT,
        sales_person TEXT,
        product TEXT,
        quantity INTEGER,
        sale_date TEXT,
        amount REAL
    );
    """)
    rows = [
        ("North", "Asha", "Gadget", 10, "2025-09-10", 1000.0),
        ("South", "Ravi", "Widget", 5, "2025-09-12", 300.0),
        ("East",  "Meera", "Gadget", 2, "2025-08-01", 200.0),
        ("West",  "Sam",   "Widget", 7, "2025-07-21", 490.0),
    ]
    cur.executemany("INSERT INTO Sales (region, sales_person, product, quantity, sale_date, amount) VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit(); conn.close()
    print("seeded demo.db")

create_demo_db()

# ---------- DB helpers ----------
engine = create_engine(f"sqlite:///{DB_FILE}", pool_pre_ping=True)

def inspect_sqlite_schema(max_tables:int=20):
    insp = inspect(engine)
    tables = insp.get_table_names()[:max_tables]
    schema = {}
    for t in tables:
        cols = insp.get_columns(t)
        try:
            with engine.connect() as conn:
                row = conn.execute(text(f'SELECT * FROM "{t}" LIMIT 1')).fetchone()
                sample = dict(row) if row else None
        except Exception:
            sample = None
        schema[t] = {
            "columns": [{"name":c["name"], "type":str(c["type"])} for c in cols],
            "sample": sample
        }
    return {"db_type":"sqlite","tables":schema}

def compact_schema_for_llm(schema_inspect: Dict[str,Any], max_cols:int=8) -> str:
    parts=[]
    for table,info in schema_inspect["tables"].items():
        cols = info["columns"][:max_cols]
        cols_str = ", ".join(f"{c['name']}:{c['type']}" for c in cols)
        sample = info.get("sample")
        sample_str = f" sample:{sample}" if sample else ""
        parts.append(f"TABLE {table} (cols: {cols_str}).{sample_str}")
    s = "\n".join(parts)
    if len(s) > 3000:
        return s[:3000] + "\n...truncated..."
    return s

# ---------- Ollama client helpers ----------
client = Client(host=OLLAMA_HOST)

def extract_sql_from_llm_response(resp_text: str) -> str:
    """
    Given the raw LLM response text, return a cleaned SQL string.
    """
    # if your earlier function tried to regex SELECT/WITH, keep that as fallback:
    sql_candidate = None
    # First try fenced code extraction (clean_sql already handles)
    sql_candidate = clean_sql(resp_text)

    # If still doesn't look like SELECT/WITH, try to extract the first SELECT/WITH block
    if not re.search(r'^(SELECT|WITH)\b', sql_candidate, re.IGNORECASE):
        m = re.search(r"(SELECT|WITH)[\s\S]*", resp_text, re.IGNORECASE)
        if m:
            sql_candidate = clean_sql(m.group(0))

    return sql_candidate


SQL_PROMPT_SYSTEM = (
    "You are a SQL assistant. Return ONLY a single read-only SQL statement. "
    "Do NOT add quotation marks around the statement, do NOT add backslash-escaped newlines (\\n), "
    "and do NOT include any surrounding text like 'SQL:' or explanation. Output must begin with SELECT or WITH."
)


def generate_sql_llm(schema_str: str, nl: str, max_rows:int=MAX_ROWS_DEFAULT) -> str:
    messages = [
        {"role":"system", "content": SQL_PROMPT_SYSTEM.format(max_rows=max_rows)},
        {"role":"system", "content": f"Schema:\n{schema_str}"},
        {"role":"user", "content": nl},
    ]
    resp = client.chat(model=MODEL_NAME, messages=messages)
    # resp shape varies; often is dict with choices
    txt = None
    if isinstance(resp, dict):
        # defensive extraction
        try:
            txt = resp["choices"][0]["message"]["content"]
        except Exception:
            try:
                txt = resp.get("response") or str(resp)
            except Exception:
                txt = str(resp)
    else:
        txt = str(resp)
    return extract_sql(txt)

def explain_results_llm(schema_str:str, nl:str, sql:str, rows:List[Dict[str,Any]]) -> str:
    sample = rows[:8]
    messages = [
        {"role":"system", "content":"You are a helpful analyst. Explain the result in plain English."},
        {"role":"system", "content": f"Schema:\n{schema_str}"},
        {"role":"user", "content": f"User asked: {nl}\nSQL executed: {sql}\nSample rows: {sample}\nExplain what these results mean and any caveats."}
    ]
    resp = client.chat(model=MODEL_NAME, messages=messages)
    if isinstance(resp, dict):
        try:
            return resp["choices"][0]["message"]["content"]
        except Exception:
            return str(resp)
    return str(resp)

# ---------- SQL safety ----------
DISALLOWED = ["DROP","DELETE","UPDATE","INSERT","ALTER","ATTACH"]
def is_sql_safe(sql:str) -> bool:
    s = sql.upper()
    if not (s.strip().startswith("SELECT") or s.strip().startswith("WITH")):
        return False
    return not any(k in s for k in DISALLOWED)

def enforce_limit(sql:str, max_rows:int=200) -> str:
    if re.search(r"\bLIMIT\b", sql, re.IGNORECASE):
        return sql
    return sql.rstrip().rstrip(";") + f" LIMIT {max_rows};"

def execute_sql(sql:str, max_rows:int=200):
    sql = enforce_limit(sql, max_rows=max_rows)
    with engine.connect() as conn:
        res = conn.execute(text(sql))
        cols = res.keys()
        rows = [dict(zip(cols, r)) for r in res.fetchall()]
    return rows

# ---------- FastAPI app ----------
app = FastAPI(title="nlp-sql-agent-demo")

class QueryRequest(BaseModel):
    nl: str
    max_rows: int = MAX_ROWS_DEFAULT

@app.get("/health")
def health():
    return {"status":"ok", "db": DB_FILE}

@app.get("/schema")
def schema():
    raw = inspect_sqlite_schema()
    return {"summary": compact_schema_for_llm(raw), "raw": raw}

@app.post("/query")
def query(req: QueryRequest):
    # 1. build schema summary
    schema_raw = inspect_sqlite_schema()
    schema_summary = compact_schema_for_llm(schema_raw)
    # 2. ask LLM for SQL
    try:
        sql = generate_sql_llm(schema_summary, req.nl, max_rows=req.max_rows)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM call failed: {e}")
    # 3. validate
    if not is_sql_safe(sql):
        raise HTTPException(status_code=400, detail="Generated SQL failed safety checks")
    sql = enforce_limit(sql, max_rows=req.max_rows)
    # 4. execute
    try:
        rows = execute_sql(sql, max_rows=req.max_rows)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Query execution failed: {e}")
    # 5. explain
    try:
        explanation = explain_results_llm(schema_summary, req.nl, sql, rows)
    except Exception as e:
        explanation = f"(explanation failed: {e})"
    return {"sql": sql, "rows": rows, "explanation": explanation}
