from cryptography.fernet import Fernet
from pathlib import Path
KEY_FILE = Path(".fernet_key")
def load_or_create_key() -> bytes:
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()
    k=Fernet.generate_keys()
    KEY_FILE.write_bytes(k)
    return k
FERNET_KEY =load_or_create_key()
fernet=Fernet(FERNET_KEY)

def encrypt_json(obj:dict)->str:
    return fernet.encrypt(json.dumps(obj).encode()).decode()

def decrypt_json(token:str)->dict:
    return json.loads(fernet.decrypt(token.encode()).decode())