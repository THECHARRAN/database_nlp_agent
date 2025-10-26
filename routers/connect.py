# routers/connect.py (snippet)
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlmodel import Session
from db_fns import verify_sql_connection, verify_mongo_connection
from utils import encrypt_json, decrypt_json  # your crypto utils
from models import ConnectionMeta  # your metadata model & meta session provider

router = APIRouter()

class ConnectRequest(BaseModel):
    name: str
    db_type: str
    host: str | None = None
    port: int | None = None
    user: str | None = None
    password: str | None = None
    database: str | None = None
    uri: str | None = None
    owner: str | None = None

class ConnectResponse(BaseModel):
    connection_id: int
    name: str
    verified: bool

@router.post("/connect", response_model=ConnectResponse)
def create_connection(req: ConnectRequest, session: Session = Depends(get_meta_session)):
    payload = req.dict()
    try:
        if payload["db_type"] == "mongodb":
            verify_mongo_connection(payload)
        else:
            verify_sql_connection(payload)  # does SELECT 1
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"connection failed: {e}")

    encrypted = encrypt_json(payload)
    meta = ConnectionMeta(name=req.name, db_type=req.db_type, encrypted_payload=encrypted, owner=req.owner)
    session.add(meta); session.commit(); session.refresh(meta)
    return ConnectResponse(connection_id=meta.id, name=meta.name, verified=True)
