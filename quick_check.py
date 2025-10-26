from db_fns import create_engine_from_payload
from db_exec import execute_sql_with_retry

engine = create_engine_from_payload({"db_type":"sqlite","database":"demo.db"})
sql = "SELECT region, SUM(amount) as total_sales FROM Sales GROUP BY region"
rows = execute_sql_with_retry(engine, sql, max_rows=50)
print("rows:", rows)
