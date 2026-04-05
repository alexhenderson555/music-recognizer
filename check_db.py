import sqlite3

conn = sqlite3.connect('recognized_tracks.db')
c = conn.cursor()

c.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [t[0] for t in c.fetchall()]
print("Tables:", tables)

for t in tables:
    c.execute(f"SELECT COUNT(*) FROM [{t}]")
    count = c.fetchone()[0]
    print(f"\n  {t}: {count} rows")
    c.execute(f"PRAGMA table_info([{t}])")
    cols = c.fetchall()
    print(f"  Columns: {[col[1] for col in cols]}")
    c.execute(f"SELECT * FROM [{t}] LIMIT 3")
    for row in c.fetchall():
        print(f"    {row}")

conn.close()
