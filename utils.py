# utils.py
import re
from typing import Any, Dict, List

def clean_sql(text: str) -> str:
    """
    Tight sanitize the LLM-produced SQL.
    """
    if text is None:
        return ""
    s = text.strip()

    # Extract fenced SQL if present
    m = re.search(r"```(?:sql)?\n([\s\S]*?)```", s, re.IGNORECASE)
    if m:
        s = m.group(1).strip()

    # Unwrap whole-string quoted responses
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        s = s[1:-1].strip()

    # Remove leading labels
    s = re.sub(r'^(sql:|query:)\s*', '', s, flags=re.IGNORECASE)

    # Convert escaped sequences
    s = s.replace('\\n', '\n').replace('\\t', '\t')
    s = s.replace('\\"', '"').replace("\\'", "'")

    # Collapse newlines and whitespace to a single space
    s = re.sub(r'[\r\n]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()

    return s


def extract_sql_from_llm_response(resp: Any) -> str:
    """
    Accepts raw LLM response (dict/object/string), extracts assistant text robustly,
    then returns cleaned SQL string (via clean_sql). Will attempt several heuristics.
    """
    # 1) Get textual assistant content from common shapes
    text = None

    # If caller passed a dict-like response
    if isinstance(resp, dict):
        # common shapes
        if "text" in resp and isinstance(resp["text"], str):
            text = resp["text"]
        elif "choices" in resp and isinstance(resp["choices"], (list, tuple)) and resp["choices"]:
            c0 = resp["choices"][0]
            # try nested forms
            if isinstance(c0, dict):
                # new shape: {'message': {'content': '...'}}
                if "message" in c0 and isinstance(c0["message"], dict) and "content" in c0["message"]:
                    text = c0["message"]["content"]
                # older shape: {'text': '...'}
                elif "text" in c0:
                    text = c0["text"]
            else:
                # fallback to string conversion
                text = str(c0)
        elif "response" in resp:
            text = str(resp["response"])
        else:
            # fallback: maybe resp has stringifiable info
            text = str(resp)

    # If resp is an object (not a dict), try attribute access
    elif hasattr(resp, "__dict__") or hasattr(resp, "message") or hasattr(resp, "choices"):
        # try several attributes safely
        try:
            if hasattr(resp, "choices"):
                choices = getattr(resp, "choices")
                if choices:
                    first = choices[0]
                    # nested message maybe
                    if hasattr(first, "message") and hasattr(first.message, "content"):
                        text = first.message.content
                    elif hasattr(first, "content"):
                        text = getattr(first, "content")
                    else:
                        text = str(first)
            elif hasattr(resp, "message") and hasattr(resp.message, "content"):
                text = resp.message.content
            else:
                text = str(resp)
        except Exception:
            text = str(resp)

    else:
        # resp is likely a string
        text = str(resp)

    # 2) Clean using clean_sql
    cleaned = clean_sql(text)

    # 3) If cleaned doesn't start with SELECT/WITH, try to extract first SELECT/WITH from original text
    if not re.search(r'^(SELECT|WITH)\b', cleaned, re.IGNORECASE):
        # fallback: pull the first SELECT|WITH from the raw text (not cleaned)
        raw_text = text or ""
        m = re.search(r"(SELECT|WITH)[\s\S]*", raw_text, re.IGNORECASE)
        if m:
            cleaned = clean_sql(m.group(0))

    return cleaned
