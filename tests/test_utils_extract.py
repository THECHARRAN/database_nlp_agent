# tests/test_utils_extract.py
from utils import extract_sql_from_llm_response

def test_extract_from_quoted_and_escaped():
    raw = r'"\nSQL: SELECT * FROM Sales WHERE sale_date BETWEEN \'2023-01-01\' AND \'2023-12-31\' LIMIT 200;\n"'
    cleaned = extract_sql_from_llm_response(raw)
    assert cleaned.strip().upper().startswith("SELECT")
    assert "LIMIT 200" in cleaned

def test_extract_from_fenced_block():
    raw = "Here is the query:\n```sql\nSELECT id, region FROM Sales;\n```"
    assert extract_sql_from_llm_response(raw).strip().upper().startswith("SELECT")
