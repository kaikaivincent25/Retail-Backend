from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def set_auth_cookie(response, name: str, token: str) -> None:
    is_production = settings.ENVIRONMENT.lower() in {"production", "prod"}
    response.set_cookie(
        name,
        token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=is_production,
        # The deployed frontend (vercel.app) and API (onrender.com) are
        # cross-site, so SameSite=Lax prevents the auth cookie from being sent
        # on browser API requests. Local development remains Lax.
        samesite="none" if is_production else "lax",
        path="/",
    )


def clear_auth_cookie(response, name: str) -> None:
    response.delete_cookie(name, path="/")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return pwd_context.verify(plain_password, password_hash)


def create_access_token(
    subject: str,
    role: str,
    scope: str = "shop",
    token_version: int = 0,
) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": subject,
        "role": role,
        "scope": scope,
        "token_version": token_version,
        "exp": expire,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
