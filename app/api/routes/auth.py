import logging
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import clear_auth_cookie, create_access_token, hash_password, set_auth_cookie, verify_password
from app.models.activity_log import ActivityAction
from app.models.billing import BillingPlan, Subscription, SubscriptionStatus
from app.models.shop import Shop
from app.models.user import User, UserRole
from app.schemas.auth import Token
from app.schemas.shop import ShopSignup
from app.schemas.user import PasswordChange, ProfileUpdate, UserRead
from app.services.audit import log_activity
from app.services.billing import TRIAL_DAYS, utc_now

router = APIRouter(prefix="/auth", tags=["Auth"])
logger = logging.getLogger(__name__)


def make_shop_slug(name: str, db: Session) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "shop"
    slug = base
    suffix = 2
    while db.scalar(select(Shop.id).where(Shop.slug == slug)) is not None:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


@router.post("/signup", response_model=Token, status_code=201)
def signup(payload: ShopSignup, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(Shop).where(Shop.name == payload.shop_name)):
        raise HTTPException(
            status_code=409,
            detail=f"A shop named '{payload.shop_name}' already exists",
        )

    if db.scalar(select(User).where(User.username == payload.admin_username)):
        raise HTTPException(
            status_code=409,
            detail=f"Username '{payload.admin_username}' is already taken",
        )

    shop = Shop(
        name=payload.shop_name,
        slug=make_shop_slug(payload.shop_name, db),
        location=payload.shop_location,
        currency="KES",
        business_type=payload.business_type,
    )
    db.add(shop)
    db.flush()

    admin = User(
        shop_id=shop.id,
        full_name=payload.admin_full_name,
        username=payload.admin_username,
        password_hash=hash_password(payload.admin_password),
        role=UserRole.ADMIN,
    )
    db.add(admin)
    db.flush()

    business_plan = db.scalar(select(BillingPlan).where(BillingPlan.code == "business"))
    if business_plan is None:
        raise HTTPException(status_code=503, detail="Billing plans are not configured yet")
    trial_start = utc_now()
    db.add(
        Subscription(
            shop_id=shop.id,
            plan_id=business_plan.id,
            status=SubscriptionStatus.TRIALING,
            trial_ends_at=trial_start + timedelta(days=TRIAL_DAYS),
            trial_used=True,
            current_period_start=trial_start,
            current_period_end=trial_start + timedelta(days=TRIAL_DAYS),
        )
    )

    log_activity(
        db,
        user_id=admin.id,
        action=ActivityAction.LOGIN,
        description="Account created (new shop signup)",
    )
    db.commit()

    token = create_access_token(
        subject=str(admin.id), role=admin.role.value, token_version=admin.auth_token_version
    )
    set_auth_cookie(response, "retail_access_token", token)
    return Token(access_token=token, role=admin.role.value)


@router.post("/login", response_model=Token)
def login(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    # Keep authentication independent of unrelated user columns. This also gives
    # deployments with a partially-applied schema a useful database error rather
    # than an opaque browser CORS failure.
    try:
        user_row = db.execute(
            text(
                "SELECT id, password_hash, role, is_active, auth_token_version "
                "FROM users WHERE username = :username LIMIT 1"
            ),
            {"username": form_data.username},
        ).mappings().first()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Authentication query failed")
        raise HTTPException(
            status_code=503,
            detail="Authentication database schema is unavailable. Check the Render migration logs.",
        )

    try:
        if user_row is None or not user_row["is_active"] or not verify_password(form_data.password, user_row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        role = user_row["role"].value if hasattr(user_row["role"], "value") else str(user_row["role"])
        token = create_access_token(
            subject=str(user_row["id"]),
            role=role,
            token_version=user_row["auth_token_version"],
        )
        if response is not None:
            set_auth_cookie(response, "retail_access_token", token)
        log_activity(db, user_id=user_row["id"], action=ActivityAction.LOGIN)
        db.commit()
        return Token(access_token=token, role=role)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        logger.exception("Authentication processing failed")
        raise HTTPException(
            status_code=503,
            detail="Authentication could not be completed. Check the Render service logs.",
        )


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    current_user.auth_token_version += 1
    db.commit()
    clear_auth_cookie(response, "retail_access_token")


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserRead)
def update_me(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.username and payload.username != current_user.username:
        if db.scalar(select(User).where(User.username == payload.username)):
            raise HTTPException(
                status_code=409,
                detail=f"Username '{payload.username}' is already taken",
            )
        current_user.username = payload.username

    if payload.full_name:
        current_user.full_name = payload.full_name

    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/change-password", status_code=204)
def change_password(
    payload: PasswordChange,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=422, detail="Current password is incorrect")

    current_user.password_hash = hash_password(payload.new_password)
    current_user.auth_token_version += 1
    db.commit()
