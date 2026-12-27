import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def ping(database_url: str) -> bool:
    """True if Postgres answers. The URL holds a password, so errors are not echoed."""
    if not database_url:
        return False
    try:
        with psycopg.connect(database_url, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


class Db:
    """Small pool. min_size=0 lets a free-tier database sleep when nothing is happening."""

    def __init__(self, database_url: str):
        self.pool = ConnectionPool(
            database_url,
            min_size=0,
            max_size=8,
            max_idle=60,
            open=True,
            check=ConnectionPool.check_connection,
            # prepare_threshold=None: connection poolers (Neon) reject prepared statements.
            kwargs={
                "row_factory": dict_row,
                "autocommit": True,
                "prepare_threshold": None,
                "connect_timeout": 10,
            },
        )

    def tx(self):
        """One transaction. Never call the TMS or an LLM inside it."""
        return _Tx(self.pool)

    def close(self):
        self.pool.close()


class _Tx:
    def __init__(self, pool):
        self._conn_cm = pool.connection()

    def __enter__(self):
        conn = self._conn_cm.__enter__()
        self._tx_cm = conn.transaction()
        self._tx_cm.__enter__()
        return conn

    def __exit__(self, *exc):
        try:
            self._tx_cm.__exit__(*exc)
        finally:
            self._conn_cm.__exit__(*exc)
