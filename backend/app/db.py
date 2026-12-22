import psycopg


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
