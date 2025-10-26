# db_fns.py
"""
Database connection utilities.

Usage:
    from db_fns import create_engine_from_payload
    engine = create_engine_from_payload({"db_type":"sqlite","database":"./demo.db"})
    # or for postgres:
    engine = create_engine_from_payload({
        "db_type":"postgresql",
        "host":"localhost","port":5432,"user":"me","password":"pw","database":"mydb"
    })

Notes:
- For MSSQL via pyodbc you may need to set the driver name correctly (e.g. ODBC Driver 17/18 for SQL Server).
- For production, set driver-specific connect args (timeouts), and use read-only DB users.
"""

from typing import Dict, Any, Optional
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from pymongo import MongoClient
from urllib.parse import quote_plus
import logging

logger = logging.getLogger(__name__)

DRIVER_MAP = {
    "postgresql": "postgresql+psycopg2",
    "mysql": "mysql+pymysql",
    "sqlite": "sqlite",
    "mssql": "mssql+pyodbc",
}


def build_sqlalchemy_url(payload: Dict[str, Any]) -> str:
    """
    Build a SQLAlchemy URL for supported SQL DBs.
    payload keys:
      - db_type: "sqlite" | "postgresql" | "mysql" | "mssql"
      - host, port, user, password, database
      - optionally: url (full DB URL) to skip building
    """
    # Allow passing a full URL directly
    if payload.get("url"):
        return payload["url"]

    db_type = payload.get("db_type", "sqlite")
    if db_type == "sqlite":
        # database should be a file path or ":memory:"
        database = payload.get("database") or ":memory:"
        # For Windows absolute paths, SQLAlchemy expects forward slashes or file URI.
        return f"sqlite:///{database}"

    driver = DRIVER_MAP.get(db_type)
    if not driver:
        raise ValueError(f"Unsupported db_type: {db_type}")

    user = payload.get("user") or ""
    password = payload.get("password") or ""
    host = payload.get("host") or "localhost"
    port = payload.get("port")
    database = payload.get("database") or ""

    # url-encode user/password
    if user or password:
        userinfo = f"{quote_plus(str(user))}:{quote_plus(str(password))}@"
    else:
        userinfo = ""

    port_part = f":{port}" if port else ""
    # Special handling for mssql/pyodbc: driver may need to be specified as query param
    if db_type == "mssql":
        # If payload provides a raw odbc_driver string, include it
        odbc_driver = payload.get("odbc_driver")  # e.g. "ODBC Driver 18 for SQL Server"
        if odbc_driver:
            # quote the driver
            driver_quoted = quote_plus(odbc_driver)
            return f"{driver}://{userinfo}{host}{port_part}/{database}?driver={driver_quoted}"
        # else expect user provided full url or DSN style
        return f"{driver}://{userinfo}{host}{port_part}/{database}"

    return f"{driver}://{userinfo}{host}{port_part}/{database}"


def create_engine_from_payload(
    payload: Dict[str, Any],
    pool_pre_ping: bool = True,
    pool_size: int = 5,
    max_overflow: int = 10,
    connect_timeout: int = 5,
) -> Engine:
    """
    Create a SQLAlchemy Engine from payload.
    - For Postgres/MySQL, connect_timeout will be set in connect_args.
    - For sqlite, connect_args are omitted.
    """
    url = build_sqlalchemy_url(payload)
    connect_args = {}

    db_type = payload.get("db_type", "sqlite")

    # driver-specific connect args
    if db_type == "postgresql":
        connect_args = {"connect_timeout": connect_timeout}
    elif db_type == "mysql":
        connect_args = {"connect_timeout": connect_timeout}
    elif db_type == "mssql":
        # pyodbc driver uses different params; we leave to user to add connect_args if needed
        connect_args = payload.get("connect_args", {})
    elif db_type == "sqlite":
        connect_args = payload.get("connect_args", {})

    try:
        engine = create_engine(
            url,
            pool_pre_ping=pool_pre_ping,
            pool_size=pool_size,
            max_overflow=max_overflow,
            connect_args=connect_args,
        )
    except Exception as e:
        logger.exception("Failed to create engine for URL: %s", url)
        raise
    return engine


def create_mongo_client_from_payload(payload: Dict[str, Any], serverSelectionTimeoutMS: int = 5000) -> MongoClient:
    """
    Create a pymongo.MongoClient from payload.
    payload may include:
      - uri (full connection string) OR host, port, user, password, authSource
    """
    if payload.get("uri"):
        return MongoClient(payload["uri"], serverSelectionTimeoutMS=serverSelectionTimeoutMS)

    host = payload.get("host", "localhost")
    port = int(payload.get("port", 27017))
    user = payload.get("user")
    password = payload.get("password")
    authSource = payload.get("authSource")  # e.g., "admin"
    kwargs = {"serverSelectionTimeoutMS": serverSelectionTimeoutMS}
    if user:
        kwargs.update({"username": user, "password": password})
        if authSource:
            kwargs["authSource"] = authSource
    return MongoClient(host=host, port=port, **kwargs)


# ----- quick verification helpers -----


def verify_sql_connection(payload: Dict[str, Any]) -> bool:
    """
    Attempt a minimal read-only verification for SQL DBs: SELECT 1
    Returns True on success, raises Exception on failure.
    """
    engine = create_engine_from_payload(payload)
    try:
        with engine.connect() as conn:
            conn.execute("SELECT 1")
        return True
    except SQLAlchemyError as e:
        logger.exception("SQL verification failed: %s", e)
        raise
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


def verify_mongo_connection(payload: Dict[str, Any]) -> bool:
    """
    Ping MongoDB server; returns True on success, raises on failure.
    """
    client = create_mongo_client_from_payload(payload)
    try:
        client.admin.command("ping")  # raises on failure
        return True
    finally:
        try:
            client.close()
        except Exception:
            pass


# ---------------- Example usage ----------------
if __name__ == "__main__":  # quick manual run
    logging.basicConfig(level=logging.DEBUG)
    # sqlite demo
    p = {"db_type": "sqlite", "database": "demo.db"}
    e = create_engine_from_payload(p)
    print("Engine created:", e)
    try:
        with e.connect() as c:
            r = c.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
            print("tables:", r)
    finally:
        e.dispose()
