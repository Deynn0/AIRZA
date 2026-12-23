from datetime import datetime, timedelta, timezone
import os
import secrets

import jwt
from pwdlib import PasswordHash

from app.core.logging import get_logger

logger = get_logger(__name__)

_DEFAULT_DEV_SECRET = "airza-dev-only-change-before-production"
_ENV_MODE = os.getenv("AIRZA_ENV", "development").strip().lower()
_RAW_SECRET = (
    os.getenv("AIRZA_JWT_SECRET_KEY")
    or os.getenv("SECRET_KEY")
    or ""
).strip()

if _RAW_SECRET:
    SECRET_KEY = _RAW_SECRET
elif _ENV_MODE == "production":
    raise RuntimeError(
        "AIRZA_JWT_SECRET_KEY (or SECRET_KEY) must be set when AIRZA_ENV=production."
    )
else:
    # Ephemeral per-process key in development if unset avoids shipping static credentials
    SECRET_KEY = secrets.token_urlsafe(32)
    logger.warning(
        "AIRZA_JWT_SECRET_KEY is not set; using ephemeral development key."
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("AIRZA_ACCESS_TOKEN_EXPIRE_MINUTES", "30"))

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(subject: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": subject,
        "exp": expires,
        "iat": datetime.now(timezone.utc),
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGORITHM],
    )
