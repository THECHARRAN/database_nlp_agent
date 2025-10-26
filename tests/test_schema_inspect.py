# tests/test_schema_inspect.py
def test_sqlite_inspect(tmp_path):
    from schema_inspector import inspect_sql_schema
    # create demo sqlite db file with a simple table
    dbf = tmp_path / "demo.db"
    import sqlite3
    con = sqlite3.connect(str(dbf))
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, age INTEGER);")
    con.execute("INSERT INTO users (name, age) VALUES ('Asha', 30);")
    con.commit(); con.close()
    payload = {"db_type":"sqlite", "database": str(dbf)}
    info = inspect_sql_schema(payload)
    assert "users" in info["tables"]
    assert info["tables"]["users"]["columns"][0]["name"] == "id"
