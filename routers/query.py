# routers/query.py
from pydantic import BaseModel

class QueryRequest(BaseModel):
    connection_id: int
    nl: str
    max_rows: int = 200

@router.post("/query")
def query_nl(req: QueryRequest, session: Session = Depends(get_meta_session)):
    meta = session.get(ConnectionMeta, req.connection_id)
    if not meta:
        raise HTTPException(404, "connection not found")
    payload = decrypt_json(meta.encrypted_payload)

    # Create a compact schema summary to send to the LLM
    if payload["db_type"] == "mongodb":
        raw = inspect_mongo_schema(payload, max_samples_per_collection=1)
        schema_summary = compact_mongo_schema_for_llm(raw)
    else:
        raw = inspect_sql_schema(payload, max_tables=30)
        schema_summary = compact_sql_schema_for_llm(raw)

    try:
        result = run_agent(payload, schema_summary, req.nl, max_rows=req.max_rows)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return result
