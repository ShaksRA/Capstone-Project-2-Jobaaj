"""Load tenants.json into the local SQLite database (app.db).

Run:  python load_data.py
Idempotent: it rebuilds app.db from scratch every time, then checks the counts.
"""
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).parent
DB_PATH = HERE / "app.db"

SCHEMA = """
CREATE TABLE tenants(tenant TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE users(email TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES tenants(tenant),
                   role TEXT NOT NULL CHECK(role IN ('owner','staff')));
CREATE TABLE records(id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES tenants(tenant),
                     customer TEXT NOT NULL, note TEXT NOT NULL, private_code TEXT NOT NULL);
CREATE INDEX idx_records_tenant ON records(tenant);
"""


def load(json_path=HERE / "tenants.json", db_path=DB_PATH):
    data = json.loads(Path(json_path).read_text())
    if Path(db_path).exists():
        Path(db_path).unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    for t in data["tenants"]:
        con.execute("INSERT INTO tenants VALUES (?,?)", (t["tenant"], t["name"]))
        for u in t["users"]:
            con.execute("INSERT INTO users VALUES (?,?,?)", (u["email"], t["tenant"], u["role"]))
        for r in t["records"]:
            con.execute("INSERT INTO records VALUES (?,?,?,?,?)",
                        (r["id"], t["tenant"], r["customer"], r["note"], r["private_code"]))
    con.commit()
    n = con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    per = con.execute("SELECT tenant, COUNT(*) FROM records GROUP BY tenant").fetchall()
    con.close()
    assert n == 24, f"expected 24 records, got {n}"
    return n, per


if __name__ == "__main__":
    n, per = load()
    print(f"Loaded {n} records into {DB_PATH.name}: {dict(per)}")
