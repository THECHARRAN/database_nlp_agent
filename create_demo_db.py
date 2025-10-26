# create_demo_db.py
import sqlite3
from pathlib import Path

db_path = Path("demo.db")
conn = sqlite3.connect(db_path)
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS Sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    region TEXT,
    sales_person TEXT,
    product TEXT,
    quantity INTEGER,
    sale_date TEXT,
    amount REAL
);
""")

# seed some demo rows (id auto)
rows = [
    ("North", "Asha", "Gadget", 10, "2025-09-10", 1000.0),
    ("South", "Ravi", "Widget", 5, "2025-09-12", 300.0),
    ("East",  "Meera", "Gadget", 2, "2025-08-01", 200.0),
    ("West",  "Sam",   "Widget", 7, "2025-07-21", 490.0),
]
cur.executemany("INSERT INTO Sales (region, sales_person, product, quantity, sale_date, amount) VALUES (?, ?, ?, ?, ?, ?)", rows)
conn.commit()
conn.close()

print("demo.db created (or updated) at", db_path.resolve())
