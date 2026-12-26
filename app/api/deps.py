from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import User, UserRole
from app.models.platform import PlatformUser
from app.models.shop import Shop

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)
platform_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/platform/auth/login", auto_error=False)


def _cookie_or_bearer_token(request: Request, token: str | None, cookie_name: str) -> str | None:
    return token or request.cookies.get(cookie_name)


def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(_cookie_or_bearer_token(request, token, "retail_access_token") or "")
    if payload is None:
        raise credentials_error

    try:
        subject = payload.get("sub")
        if not isinstance(subject, (str, int)):
            raise ValueError
        user_id = int(subject)
    except (TypeError, ValueError):
        raise credentials_error

    user = db.scalar(
        select(User).join(Shop, Shop.id == User.shop_id).where(User.id == user_id, Shop.is_suspended.is_(False))
    )
    if (
        user is None
        or not user.is_active
        or payload.get("scope", "shop") != "shop"
        or payload.get("token_version", 0) != user.auth_token_version
    ):
        raise credentials_error
    return user


def get_current_user_for_billing(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(_cookie_or_bearer_token(request, token, "retail_access_token") or "")
    if payload is None or payload.get("scope", "shop") != "shop":
        raise credentials_error
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise credentials_error
    user = db.scalar(select(User).join(Shop, Shop.id == User.shop_id).where(User.id == user_id))
    if user is None or not user.is_active or payload.get("token_version", 0) != user.auth_token_version:
        raise credentials_error
    return user


def get_current_platform_user(
    request: Request,
    token: str | None = Depends(platform_oauth2_scheme),
    db: Session = Depends(get_db),
) -> PlatformUser:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate platform credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(_cookie_or_bearer_token(request, token, "platform_access_token") or "")
    if payload is None or payload.get("scope") != "platform" or payload.get("role") != "platform_owner":
        raise credentials_error
    try:
        platform_user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise credentials_error
    platform_user = db.get(PlatformUser, platform_user_id)
    if (
        platform_user is None
        or not platform_user.is_active
        or payload.get("token_version", 0) != platform_user.auth_token_version
    ):
        raise credentials_error
    return platform_user


def require_roles(*allowed: UserRole):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action",
            )
        return user

    return checker


require_admin = require_roles(UserRole.ADMIN)
require_manager = require_roles(UserRole.ADMIN, UserRole.MANAGER)
require_cashier = require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.CASHIER)


def require_platform_owner(
    user: PlatformUser = Depends(get_current_platform_user),
) -> PlatformUser:
    return user
