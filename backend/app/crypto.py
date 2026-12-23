import hashlib
import hmac

from cryptography.fernet import Fernet


class Crypto:
    """PII and TMS keys are encrypted; lookups use keyed hashes."""

    def __init__(self, app_secret: str, encryption_key: str):
        if len(app_secret) < 16:
            raise ValueError("APP_SECRET must be at least 16 characters")
        self._secret = app_secret.encode()
        self._fernet = Fernet(encryption_key.encode())  # raises ValueError if malformed

    def encrypt(self, text: str) -> str:
        return self._fernet.encrypt(text.encode()).decode()

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode()).decode()

    def hash(self, *parts: str) -> str:
        return hmac.new(self._secret, "\x1f".join(parts).encode(), hashlib.sha256).hexdigest()
