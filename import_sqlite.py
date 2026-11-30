"""One-time offline import of a stopped SQLite installation into empty PostgreSQL."""
import argparse
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from psycopg import sql

from storage import connect, prepare

TABLES = {
    "leads": ("id","created","contact","project","ready","consent_version","source","qualified","profile"),
    "events": ("created","visit","event","source"),
    "site_state": ("key","value"),
    "admin_sessions": ("token","expires"),
    "login_limits": ("client","attempts","expires"),
}


def import_database(source):
    with closing(sqlite3.connect(source)) as old, connect() as db:
        if old.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("The source database did not pass its integrity check")
        tables = {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "leads" not in tables:
            raise ValueError("The source is missing the leads table")
        prepare(db)
        if db.execute("SELECT 1 FROM site_state WHERE key='sqlite_import_complete'").fetchone():
            print("Import already completed.")
            return
        counts = {}
        for name, columns in TABLES.items():
            table = sql.Identifier(name)
            if db.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(table)).fetchone():
                raise ValueError(f"Destination table {name} already contains data; import cancelled")
            if name not in tables:
                continue
            selected = list(columns)
            if name == "leads" and "profile" not in {row[1] for row in old.execute("PRAGMA table_info(leads)")}:
                selected[-1] = "NULL"
            rows = old.execute(f"SELECT {','.join(selected)} FROM {name}")
            statement = sql.SQL("COPY {} ({}) FROM STDIN").format(table,sql.SQL(",").join(map(sql.Identifier,columns)))
            with db.cursor() as cursor, cursor.copy(statement) as writer:
                for row in rows:
                    writer.write_row(row)
            count = db.execute(sql.SQL("SELECT count(*) FROM {}").format(table)).fetchone()[0]
            if count != old.execute(f"SELECT count(*) FROM {name}").fetchone()[0]:
                raise ValueError(f"Incomplete import of {name}")
            counts[name] = count
        db.execute("""SELECT setval(pg_get_serial_sequence('leads','id'),
                   COALESCE(max(id),1),count(*)>0) FROM leads""")
        db.execute("INSERT INTO site_state VALUES ('sqlite_import_complete',1)")
    print("Imported and verified:", counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    path = parser.parse_args().source
    # Recover the WAL on a disposable copy, keeping the legacy volume read-only.
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / path.name
        shutil.copyfile(path,snapshot)
        wal = path.with_name(path.name+"-wal")
        if wal.exists():
            shutil.copyfile(wal,Path(tmp)/wal.name)
        import_database(snapshot)
