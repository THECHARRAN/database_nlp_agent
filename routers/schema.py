# routes/schema.py
from fastapi import APIRouter, HTTPException, Depends
from sqlmodel import Session
from models import ConnectionMeta
from crypto_utils import decrypt_json
from schema_inspector import inspect_sql_schema
from mongo_inspector import inspect_mongo_schema
from schema_summary import compact_sql_schema_for_llm, compact_mongo_schema_for_llm

router = APIRouter()
# routers/schema.py
@router.get("/schema/{connection_id}")
def get_schema(connection_id: int, session: Session = Depends(get_meta_session)):
    meta = session.get(ConnectionMeta, connection_id)
    if not meta:
        raise HTTPException(404, "connection not found")
    payload = decrypt_json(meta.encrypted_payload)
    if payload["db_type"] == "mongodb":
        raw = inspect_mongo_schema(payload)
        summary = compact_mongo_schema_for_llm(raw)
    else:
        raw = inspect_sql_schema(payload, max_tables=50)
        summary = compact_sql_schema_for_llm(raw)
    return {"connection_id": connection_id, "summary": summary, "raw": raw}
