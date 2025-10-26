# llm_client.py
from ollama import Client
import logging
from typing import Any, Dict, List

from utils import extract_sql_from_llm_response  # use the new unified extractor

OLLAMA_HOST = "http://localhost:11434"
client = Client(host=OLLAMA_HOST)
logger = logging.getLogger(__name__)

def _unpack_ollama_resp(resp: Any) -> Dict[str, Any]:
    """
    Normalize the ollama client response into a dict with keys:
      - text: assistant textual content (best effort)
      - raw: original resp
    """
    # Defensive approach: prefer shapes we've seen
    # try dict-like extraction
    if isinstance(resp, dict):
        # many shapes: {"choices":[{"message":{"content":"..."}}]}
        if "choices" in resp:
            try:
                c0 = resp["choices"][0]
                if isinstance(c0, dict) and "message" in c0 and isinstance(c0["message"], dict) and "content" in c0["message"]:
                    return {"text": c0["message"]["content"], "raw": resp}
                if isinstance(c0, dict) and "text" in c0:
                    return {"text": c0["text"], "raw": resp}
            except Exception:
                pass
        # fallback: resp may have 'response' or 'text'
        if "text" in resp and isinstance(resp["text"], str):
            return {"text": resp["text"], "raw": resp}
        if "response" in resp:
            return {"text": str(resp["response"]), "raw": resp}
        # fallback to string
        return {"text": str(resp), "raw": resp}

    # If the response is an object with attributes
    try:
        # try to read resp.message.content
        if hasattr(resp, "message") and hasattr(resp.message, "content"):
            return {"text": resp.message.content, "raw": resp}
        # choices attribute
        if hasattr(resp, "choices"):
            choices = getattr(resp, "choices")
            if choices:
                first = choices[0]
                # nested message
                if hasattr(first, "message") and hasattr(first.message, "content"):
                    return {"text": first.message.content, "raw": resp}
                # direct content
                if hasattr(first, "content"):
                    return {"text": getattr(first, "content"), "raw": resp}
        # fallback
        return {"text": str(resp), "raw": resp}
    except Exception:
        logger.debug("Unable to unpack response object shape; falling back to str", exc_info=True)
        return {"text": str(resp), "raw": resp}

def chat_generate(model: str, messages: List[Dict[str,str]], stream: bool=False) -> Dict[str, Any]:
    """
    Call ollama.Client.chat and return normalized dict: {"text": "...", "raw": resp}.
    """
    resp = client.chat(model=model, messages=messages, stream=stream)
    out = _unpack_ollama_resp(resp)
    logger.debug("LLM chat unpacked text: %s", out["text"])
    return out

# Deprecated helper removed: use extract_sql_from_llm_response from utils.py
