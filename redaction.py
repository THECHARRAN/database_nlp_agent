# redaction.py
import re
from typing import List, Dict, Any

PII_KEYS = re.compile(r"(email|e-?mail|ssn|social_security|phone|mobile|credit|card|dob|date_of_birth)", re.I)

def redact_rows(rows: List[Dict[str,Any]]) -> List[Dict[str,Any]]:
    def redact_val(v):
        s = str(v)
        if len(s) > 200:  # avoid huge blobs
            return s[:200] + "...[truncated]"
        return s
    out = []
    for r in rows:
        rr = {}
        for k, v in r.items():
            if PII_KEYS.search(k):
                rr[k] = "<redacted>"
            else:
                rr[k] = redact_val(v)
        out.append(rr)
    return out
