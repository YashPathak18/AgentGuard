from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import time
from typing import Any, Dict, Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import jwt

from backend.app.core.config import settings
from backend.app.core.errors import RateLimitError, UnauthorizedError

ph = PasswordHasher(
    time_cost=2,
    memory_cost=19456,  # 19 MiB
    parallelism=1,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return ph.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_access_token(
    user_id: str,
    email: str,
    is_admin: bool,
    token_version: int,
    expires_delta: Optional[timedelta] = None,
) -> str:
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=settings.jwt_access_expiry_minutes)
    expire = now + delta
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "is_admin": is_admin,
        "token_version": token_version,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(
        payload,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(
    user_id: str,
    token_version: int,
    expires_delta: Optional[timedelta] = None,
) -> str:
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(days=settings.jwt_refresh_expiry_days)
    expire = now + delta
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "token_version": token_version,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(
        payload,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_token(token: str, expected_type: str = "access") -> Dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
        )
        if payload.get("type") != expected_type:
            raise UnauthorizedError(f"Invalid token type: expected {expected_type}")
        return payload
    except jwt.ExpiredSignatureError:
        raise UnauthorizedError("Token has expired")
    except (jwt.InvalidTokenError, Exception):
        raise UnauthorizedError("Invalid authentication token")


def generate_api_key() -> tuple[str, str, str]:
    """Generates (raw_key, key_prefix, hashed_key).

    raw_key is displayed once to the user.
    key_prefix is used for display.
    hashed_key is stored in DB.
    """
    raw_key = f"ag_live_{secrets.token_hex(24)}"
    key_prefix = raw_key[:12]
    hashed_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    return raw_key, key_prefix, hashed_key


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


class LoginThrottle:
    def __init__(self) -> None:
        # key -> list of failure timestamps
        self._failures: Dict[str, list[float]] = {}

    def check_throttle(self, key: str) -> None:
        now = time.time()
        window = settings.login_throttle_window_seconds
        limit = settings.login_throttle_limit

        if key in self._failures:
            # Filter out timestamps outside window
            self._failures[key] = [t for t in self._failures[key] if now - t < window]
            if len(self._failures[key]) >= limit:
                raise RateLimitError(
                    f"Too many failed login attempts. Please wait {window} seconds."
                )

    def record_failure(self, key: str) -> None:
        now = time.time()
        if key not in self._failures:
            self._failures[key] = []
        self._failures[key].append(now)

    def clear(self, key: str) -> None:
        self._failures.pop(key, None)


login_throttle = LoginThrottle()
