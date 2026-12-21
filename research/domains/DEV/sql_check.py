"""Executed by guest.py in a disposable guest only."""
from collections import Counter
from pathlib import Path
import sqlite3


def query(db, sql):
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(db)
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100000)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 100)
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        conn.set_authorizer(lambda op, a, b, *_: sqlite3.SQLITE_OK if op in
                            (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION)
                            and b not in ("load_extension", "writefile", "readfile") else sqlite3.SQLITE_DENY)
        steps = iter(range(5000))
        conn.set_progress_handler(lambda: next(steps, None) is None, 1000)
        cursor = conn.execute(sql)
        rows = cursor.fetchmany(1001)
        if len(rows) > 1000:
            raise ValueError("row limit")
        return rows
    finally:
        conn.close()


def run():
    db = Path("database.sqlite").read_bytes()
    sql = Path("/gold.sql").read_text()
    expected = query(db,sql)
    if not expected:
        raise RuntimeError("empty oracle")
    try:
        result = query(db,Path("answer.sql").read_text(encoding="utf-8-sig"))
        ok = expected == result if "order by" in sql.lower() else Counter(expected) == Counter(result)
    except (sqlite3.Error, ValueError, FileNotFoundError):
        ok = False
    return dict(ok=ok,total=1,passed=int(ok))
