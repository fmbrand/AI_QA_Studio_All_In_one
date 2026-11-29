"""Encrypt secrets stored in the database (integration tokens) with a Fernet key from ENCRYPTION_KEY."""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.errors import AppError


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if key is None or not key.get_secret_value():
        raise AppError(503, "encryption_not_configured",
                       "Set ENCRYPTION_KEY on the server before storing integration tokens.")  # fmt: skip
    try:
        return Fernet(key.get_secret_value())
    except ValueError as exc:
        raise AppError(503, "encryption_not_configured", "ENCRYPTION_KEY is not a valid Fernet key.") from exc


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise AppError(409, "secret_unreadable",
                       "The stored token cannot be decrypted (ENCRYPTION_KEY changed). Reconnect.",
                       ) from exc  # fmt: skip
