# test_ollama_debug.py
from ollama import Client
import pprint

OLLAMA_HOST = "http://localhost:11434"
MODEL_NAME = "gemma3"   # change if you used a different model

client = Client(host=OLLAMA_HOST)

try:
    resp = client.chat(model=MODEL_NAME, messages=[{"role":"user","content":"Say hello in 3 words."}])
    print("RAW RESPONSE TYPE:", type(resp))
    pprint.pprint(resp)
    # defensive extraction:
    try:
        text = resp["choices"][0]["message"]["content"]
    except Exception:
        # fallback representation
        text = str(resp)
    print("\nEXTRACTED TEXT:\n", text)
except Exception as e:
    print("chat error:", e)
