from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config

pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=False,
                      kwargs={"row_factory": dict_row})


def init() -> None:
    pool.open(wait=True)
    with pool.connection() as conn:
        # Several processes start together; the lock stops them creating tables at once.
        conn.execute("SELECT pg_advisory_xact_lock(1)")
        conn.execute(Path(__file__).with_name("schema.sql").read_text())
