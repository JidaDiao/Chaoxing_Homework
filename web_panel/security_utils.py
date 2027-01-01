import base64
import hashlib
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet
from jose import jwt


def _key(variable: str, filename: str) -> str:
    if value := os.getenv(variable):
        return value
    directory = Path(os.getenv("WEB_PANEL_DATA_DIR", Path.home() / ".local/share/chaoxing"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / filename
    if not target.exists():
        # Publish only a fully written, mode-0600 key. Concurrent workers share the winner.
        with tempfile.NamedTemporaryFile(dir=directory) as temp:
            temp.write(secrets.token_urlsafe(48).encode())
            temp.flush()
            os.fsync(temp.fileno())
            try:
                os.link(temp.name, target)
            except FileExistsError:
                pass
    value = target.read_text(encoding="utf-8").strip()
    if not value:
        raise RuntimeError(f"Empty key file: {filename}")
    return value


SECRET_KEY = _key("SECRET_KEY", "jwt.key")
ALGORITHM = "HS256"
_PREFIX = "fernet:v1:"
_cipher = Fernet(
    base64.urlsafe_b64encode(hashlib.sha256(_key("ENCRYPTION_KEY", "storage.key").encode()).digest())
)


def encrypt(value: str) -> str:
    return _PREFIX + _cipher.encrypt(value.encode()).decode()


def is_encrypted(value: str) -> bool:
    return value.startswith(_PREFIX)


def decrypt(value: str) -> str:
    if not is_encrypted(value):
        return value  # Legacy JSON. Never silently treat corrupt ciphertext as plaintext.
    return _cipher.decrypt(value[len(_PREFIX) :].encode()).decode()


def create_access_token(data: dict, expires_delta: timedelta = timedelta(minutes=30)):
    expire = datetime.now(timezone.utc) + expires_delta
    return jwt.encode({**data, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)
