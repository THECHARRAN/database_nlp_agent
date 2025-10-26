# schema_summary.py
def compact_sql_schema_for_llm(schema_inspect: Dict[str,Any], max_cols:int=8) -> str:
    parts = []
    for table, info in schema_inspect["tables"].items():
        cols = info["columns"][:max_cols]
        cols_str = ", ".join([f\"{c['name']}:{c['type']}\" for c in cols])
        pk = info.get("primary_key") or []
        sample = info.get("sample_row")
        sample_str = f\" sample: {sample}\" if sample else \"\"
        parts.append(f\"TABLE {table} (cols: {cols_str}) pk={pk}.{sample_str}\")
    # join but ensure not too long
    text = \"\\n\".join(parts)
    if len(text) > 4000:
        return text[:4000] + \"\\n...truncated...\\n\"\n    return text

def compact_mongo_schema_for_llm(mongo_inspect: Dict[str,Any]) -> str:
    parts = []
    for coll, info in mongo_inspect["collections"].items():
        sample = info["sample_docs"][0] if info["sample_docs"] else None
        parts.append(f\"COLL {coll}: avg_docs~{info['estimated_count']}, sample_keys={list(sample.keys()) if sample else []}\")
    return \"\\n\".join(parts)
