from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets

from dotenv import load_dotenv
import jwt
from pwdlib import PasswordHash

from app.core.logging import get_logger

logger = get_logger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_BACKEND_ROOT / ".env")

_ENV_MODE = os.getenv("AIRZA_ENV", "development").strip().lower()
_RAW_SECRET = (
    os.getenv("AIRZA_JWT_SECRET_KEY")
    or os.getenv("SECRET_KEY")
    or ""
).strip()


def _load_or_create_dev_secret() -> str:
    secret_file = _BACKEND_ROOT / ".dev_jwt_secret"
    try:
        if secret_file.exists():
            existing = secret_file.read_text(encoding="utf-8").strip()
            if existing:
                return existing
        generated = secrets.token_urlsafe(32)
        secret_file.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return secrets.token_urlsafe(32)


if _RAW_SECRET:
    SECRET_KEY = _RAW_SECRET
elif _ENV_MODE == "production":
    raise RuntimeError(
        "AIRZA_JWT_SECRET_KEY (or SECRET_KEY) must be set when AIRZA_ENV=production."
    )
else:
    SECRET_KEY = _load_or_create_dev_secret()
    logger.warning(
        "AIRZA_JWT_SECRET_KEY is not set; using persisted development key in .dev_jwt_secret."
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("AIRZA_ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7))
)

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
