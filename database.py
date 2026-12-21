"""Use an embedded database on disk or one Postgres transaction per operation."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Postgres:
    """Translate only placeholder syntax for the fixed SQL in workflow.py."""
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=None):
        return self.connection.execute(sql.replace("?", "%s"), params)


def postgres_schema(db, schema):
    db.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    db.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC")
    db.execute(f"""CREATE TABLE IF NOT EXISTS {schema}.events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        body text NOT NULL, signature text NOT NULL UNIQUE)""")
    db.execute(f"""CREATE TABLE IF NOT EXISTS {schema}.images (
        digest text PRIMARY KEY, content bytea NOT NULL)""")
    db.execute(f"""CREATE OR REPLACE FUNCTION {schema}.block_edit()
        RETURNS trigger LANGUAGE plpgsql AS $fn$
        BEGIN RAISE EXCEPTION 'Review records are permanent'; END;
        $fn$""")
    for table in ("events", "images"):
        db.execute(f"""CREATE OR REPLACE TRIGGER no_edit
            BEFORE UPDATE OR DELETE OR TRUNCATE ON {schema}.{table}
            FOR EACH STATEMENT EXECUTE FUNCTION {schema}.block_edit()""")


@contextmanager
def transaction(target, *, write=True, initialize=False, demo=False, quota=False):
    # Only internal code chooses a Path or URL. Never accept one from a request.
    if isinstance(target, Path):
        db = sqlite3.connect(target, timeout=10)
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()
        return

    import psycopg
    params = psycopg.conninfo.conninfo_to_dict(target)
    tls = {}
    if params.get("host", "").lower().endswith((".pooler.supabase.com", ".pooler.supabase.co")):
        tls["sslmode"] = "verify-full"
        tls["sslrootcert"] = params.get("sslrootcert") or str(Path(__file__).with_name("supabase-root-2021.crt"))
    # Disable prepared statements for Supabase's transaction pooler.
    with psycopg.connect(target, prepare_threshold=None, connect_timeout=10, **tls) as connection:
        # Fixed schema names. Password-free sessions cannot query the private review history.
        schema = "pack_limits" if quota else ("pack_demo" if demo else "pack_review")
        db = Postgres(connection)
        db.execute("SET LOCAL lock_timeout = '12s'")
        if write:
            # Serializes the complete read-check-append across all running instances.
            lock = 357142112 if quota else (357142111 if demo else 357142110)
            db.execute("SELECT pg_advisory_xact_lock(?)", (lock,))
        if quota and initialize:
            db.execute("CREATE SCHEMA IF NOT EXISTS pack_limits")
            db.execute("REVOKE ALL ON SCHEMA pack_limits FROM PUBLIC")
        elif initialize and not db.execute("SELECT to_regclass(?)", (f"{schema}.events",)).fetchone()[0]:
            postgres_schema(db, schema)
        db.execute(f"SET LOCAL search_path TO {schema}, pg_catalog")
        yield db
