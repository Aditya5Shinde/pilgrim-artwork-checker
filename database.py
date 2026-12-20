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


def postgres_schema(db):
    db.execute("CREATE SCHEMA IF NOT EXISTS pack_review")
    db.execute("REVOKE ALL ON SCHEMA pack_review FROM PUBLIC")
    db.execute("""CREATE TABLE IF NOT EXISTS pack_review.events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        body text NOT NULL, signature text NOT NULL UNIQUE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pack_review.images (
        digest text PRIMARY KEY, content bytea NOT NULL)""")
    db.execute("""CREATE OR REPLACE FUNCTION pack_review.block_edit()
        RETURNS trigger LANGUAGE plpgsql AS $fn$
        BEGIN RAISE EXCEPTION 'Review records are permanent'; END;
        $fn$""")
    for table in ("events", "images"):
        db.execute(f"""CREATE OR REPLACE TRIGGER no_edit
            BEFORE UPDATE OR DELETE OR TRUNCATE ON pack_review.{table}
            FOR EACH STATEMENT EXECUTE FUNCTION pack_review.block_edit()""")


@contextmanager
def transaction(target, *, write=True, initialize=False):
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
        db = Postgres(connection)
        db.execute("SET LOCAL lock_timeout = '12s'")
        if write:
            # Serializes the complete read-check-append across all running instances.
            db.execute("SELECT pg_advisory_xact_lock(357142110)")
        if initialize and not db.execute("SELECT to_regclass('pack_review.events')").fetchone()[0]:
            postgres_schema(db)
        db.execute("SET LOCAL search_path TO pack_review, pg_catalog")
        yield db
