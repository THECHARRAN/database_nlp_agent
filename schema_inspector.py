# schema_inspector.py
from sqlalchemy import create_engine, inspect, text
from typing import Dict, Any

def create_engine_from_payload(payload: Dict[str, Any]):
    """Create a SQLAlchemy engine for the payload. Minimal: SQLite + SQLAlchemy URL builder fallback."""
    db_type = payload.get("db_type", "sqlite")
    if db_type == "sqlite":
        # payload['database'] should be a file path
        database = payload.get("database") or ":memory:"
        url = f"sqlite:///{database}"
    else:
        # fallback: user may have provided a complete URL in 'database' or 'url'
        url = payload.get("url") or payload.get("database") or ""
        if not url:
            raise ValueError("Non-sqlite DBs require a valid 'url' in payload for this minimal inspector.")
    return create_engine(url, pool_pre_ping=True)

def inspect_sql_schema(payload: Dict[str, Any], max_tables: int = 20) -> Dict[str, Any]:
    """
    Inspect SQL schema and return a dict:
    { "db_type": "...", "tables": { table_name: { columns: [...], primary_key: [...], sample_row: {...} } } }
    """
    engine = create_engine_from_payload(payload)
    inspector = inspect(engine)
    try:
        table_names = inspector.get_table_names()
    except Exception:
        table_names = []

    schema = {}
    for t in table_names[:max_tables]:
        try:
            cols = inspector.get_columns(t)
        except Exception:
            cols = []
        try:
            pk = inspector.get_pk_constraint(t).get("constrained_columns", [])
        except Exception:
            pk = []
        sample = None
        # safe sample row: limit 1
        try:
            with engine.connect() as conn:
                row = conn.execute(text(f'SELECT * FROM "{t}" LIMIT 1')).fetchone()
                if row:
                    # SQLAlchemy Row objects support mapping
                    sample = dict(row)
        except Exception:
            sample = None

        schema[t] = {
            "columns": [{"name": c.get("name"), "type": str(c.get("type")), "nullable": c.get("nullable")} for c in cols],
            "primary_key": pk,
            "sample_row": sample,
        }

    return {"db_type": payload.get("db_type", "sqlite"), "tables": schema, "table_count": len(table_names)}
