"""Models the operator can switch between. OpenAI-compatible chat completions only.

Kept in the `settings` table (no migration). API keys are stored encrypted and never returned.
"""
import json
from urllib.parse import urlsplit

import httpx

from .llm import Interpreter

LOCAL = ("localhost", "127.0.0.1", "::1", "host.docker.internal")
PROVIDERS = {"api.groq.com": "Groq", "api.openai.com": "OpenAI", "openrouter.ai": "OpenRouter",
             "api.together.xyz": "Together", "api.mistral.ai": "Mistral"}
SPEC_FIELDS = {
    "context_window": ("context_window", "context_length"),
    "max_output_tokens": ("max_completion_tokens", "max_output_tokens"),
    "owned_by": ("owned_by",),
    "input_modalities": ("input_modalities",),
    "output_modalities": ("output_modalities",),
    "capabilities": ("capabilities", "supported_parameters"),
    "provider_active": ("active",),
}


def provider(base_url: str) -> str:
    host = urlsplit(base_url).hostname or ""
    if host in LOCAL:
        return "Local server"
    return PROVIDERS.get(host, host)


def check_url(base_url: str) -> str:
    """HTTPS, or plain HTTP to this machine only. No credentials or query inside the URL."""
    url = urlsplit(base_url.strip())
    safe = url.scheme == "https" or (url.scheme == "http" and url.hostname in LOCAL)
    if not url.hostname or not safe or url.username or url.password or url.query:
        raise ValueError("use an https URL (http is allowed for localhost only)")
    return base_url.strip().rstrip("/")


def read_setting(conn, key: str, default):
    row = conn.execute("SELECT value FROM settings WHERE key=%s", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def write_setting(conn, key: str, value):
    conn.execute("INSERT INTO settings VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET"
                 " value=excluded.value", (key, json.dumps(value)))


def configured(s) -> list[dict]:
    """The environment's model (if set) followed by those added in the console."""
    env = s.settings
    rows = []
    if env.llm_base_url or env.llm_model:
        rows.append({"id": "env", "label": "Environment (LLM_*)", "base_url": env.llm_base_url,
                     "model": env.llm_model, "source": "environment"})
    with s.db.tx() as conn:
        added = read_setting(conn, "llm_models", [])
    return rows + [{**m, "source": "console"} for m in added]


def key_for(s, entry: dict) -> str:
    """The environment key is only ever sent to the environment's own URL."""
    env = s.settings
    if entry.get("key_enc"):
        return s.crypto.decrypt(entry["key_enc"])
    same = entry["base_url"].rstrip("/") == env.llm_base_url.rstrip("/")
    return env.llm_api_key if entry["id"] == "env" or same else ""


def build(s, entry: dict, on_usage=None) -> Interpreter:
    return Interpreter(entry["base_url"], key_for(s, entry), entry["model"],
                       model_id=entry["id"], on_usage=on_usage or s.record_usage)


def active_interpreter(s) -> Interpreter | None:
    with s.db.tx() as conn:
        wanted = read_setting(conn, "llm_active", None)
    entry = next((m for m in configured(s) if m["id"] == wanted), None)
    return build(s, entry) if entry else None


def fetch_specs(s, entry: dict, http: httpx.Client) -> dict:
    """Whatever the provider reports about the model. Nothing is filled in by us."""
    key = key_for(s, entry)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    base = entry["base_url"].rstrip("/")
    try:
        answer = http.get(f"{base}/models/{entry['model']}", headers=headers, timeout=6)
        if answer.status_code == 404:  # some providers only offer the list
            answer = http.get(f"{base}/models", headers=headers, timeout=6)
        answer.raise_for_status()
        data = answer.json()
        if isinstance(data.get("data"), list):
            data = next((m for m in data["data"] if m.get("id") == entry["model"]), {})
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return {"specs": {}, "error": f"HTTP {status}" if status else type(exc).__name__}
    specs = {}
    for name, keys in SPEC_FIELDS.items():
        value = next((data[k] for k in keys if data.get(k) not in (None, "", [])), None)
        if value is not None:
            specs[name] = value
    return {"specs": specs, "error": None}
