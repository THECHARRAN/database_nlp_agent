# db_fns.py (snippet)
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from typing import Dict, Any

DRIVER_MAP = {
    "postgresql": "postgresql+psycopg2",
    "mysql": "mysql+pymysql",
    "sqlite": "sqlite",
    "mssql": "mssql+pyodbc",  # requires ODBC driver configured
}

def build_sqlalchemy_url(payload: Dict[str,Any]) -> str:
    db_type = payload["db_type"]
    if db_type == "sqlite":
        return f"sqlite:///{payload.get('database') or ':memory:'}"
    driver = DRIVER_MAP.get(db_type)
    if not driver:
        raise ValueError("unsupported db_type")
    user = payload.get("user", "")
    password = payload.get("password", "")
    auth = f"{user}:{password}@" if user or password else ""
    host = payload.get("host", "localhost")
    port = f":{payload['port']}" if payload.get("port") else ""
    db = payload.get("database", "")
    return f"{driver}://{auth}{host}{port}/{db}"

def create_engine_from_payload(payload: Dict[str,Any], pool_size:int=5, max_overflow:int=5, connect_timeout:int=5) -> Engine:
    url = build_sqlalchemy_url(payload)
    connect_args = {}
    # driver specific connect args (psycopg2 example)
    if payload.get("db_type") == "postgresql":
        connect_args = {"connect_timeout": connect_timeout}
    if payload.get("db_type") == "mysql":
        connect_args = {"connect_timeout": connect_timeout}
    # for sqlite, no connect_args needed
    engine = create_engine(url, pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow, connect_args=connect_args)
    return engine

def verify_connection(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
