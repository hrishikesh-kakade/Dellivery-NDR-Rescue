"""Tenants, events and settings."""
import uuid

from psycopg.types.json import Jsonb

from .crypto import Crypto


def add_event(conn, tenant_id, case_id, type_: str, data: dict | None = None,
              actor: str = "system"):
    """`data` must hold no names, phones, addresses or message text."""
    conn.execute("INSERT INTO events (tenant_id, case_id, type, data, actor)"
                 " VALUES (%s,%s,%s,%s,%s)",
                 (tenant_id, case_id, type_, Jsonb(data or {}), actor))


def webhook_token(crypto: Crypto, tenant_id) -> str:
    return crypto.hash("webhook", str(tenant_id))


def ensure_tenant(db, crypto: Crypto, api_key: str):
    key_hash = crypto.hash("tms_key", api_key)
    new_id = uuid.uuid4()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO tenants (id, key_hash, tms_key, webhook_token_hash)"
            " VALUES (%s,%s,%s,%s) ON CONFLICT (key_hash) DO NOTHING",
            (new_id, key_hash, crypto.encrypt(api_key),
             crypto.hash("webhook_hash", webhook_token(crypto, new_id))))
        return conn.execute("SELECT id FROM tenants WHERE key_hash=%s",
                            (key_hash,)).fetchone()["id"]


def tenant_for_webhook(db, crypto: Crypto, token: str):
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM tenants WHERE webhook_token_hash=%s",
                           (crypto.hash("webhook_hash", token),)).fetchone()
    return row["id"] if row else None


def is_opted_out(conn, tenant_id, phone_hash: str) -> bool:
    return conn.execute("SELECT 1 FROM opt_outs WHERE tenant_id=%s AND phone_hash=%s",
                        (tenant_id, phone_hash)).fetchone() is not None


def record_opt_out(conn, tenant_id, phone_hash: str):
    """The block is per phone number. There is deliberately no way to remove it."""
    conn.execute("INSERT INTO opt_outs (tenant_id, phone_hash) VALUES (%s,%s)"
                 " ON CONFLICT DO NOTHING", (tenant_id, phone_hash))


def backfill_opt_outs(db, tenant_id):
    """Cases closed as opted out before the block was recorded for every source."""
    with db.tx() as conn:
        conn.execute("INSERT INTO opt_outs (tenant_id, phone_hash)"
                     " SELECT DISTINCT tenant_id, phone_hash FROM cases"
                     " WHERE tenant_id=%s AND close_reason='opted_out' ON CONFLICT DO NOTHING",
                     (tenant_id,))


def is_paused(conn, tenant_id, brand: str) -> bool:
    """Global kill switch, or this brand paused."""
    return conn.execute(
        "SELECT 1 FROM settings WHERE key='kill_switch' AND value='on' UNION ALL "
        "SELECT 1 FROM brand_config WHERE tenant_id=%s AND brand=%s AND paused",
        (tenant_id, brand)).fetchone() is not None
