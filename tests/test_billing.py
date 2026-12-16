from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user_for_billing
from app.core.database import Base, get_db
from app.main import app
from app.models.billing import (
    BillingPayment,
    BillingPaymentStatus,
    BillingPlan,
    Subscription,
    SubscriptionStatus,
)
from app.models.shop import Shop
from app.models.user import User, UserRole


@pytest.fixture
def billing_client() -> Generator[tuple[TestClient, sessionmaker[Session], User], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with test_session() as db:
        shop = Shop(name="Billing Test Shop")
        db.add(shop)
        db.flush()
        free_plan = BillingPlan(
            code="free",
            name="Free",
            monthly_price=0,
            features={"reports.basic": True},
        )
        business_plan = BillingPlan(
            code="business",
            name="Business",
            monthly_price=999,
            six_month_price=5994,
            annual_price=9990,
            features={"online_store": True, "reports.full": True},
        )
        starter_plan = BillingPlan(
            code="starter",
            name="Starter",
            monthly_price=499,
            features={"expenses": True},
        )
        db.add_all([free_plan, business_plan, starter_plan])
        db.flush()
        now = datetime.now(timezone.utc)
        subscription = Subscription(
            shop_id=shop.id,
            plan_id=free_plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=now,
            current_period_end=now + timedelta(days=365),
        )
        user = User(
            shop_id=shop.id,
            full_name="Billing Admin",
            username="billing_test_admin",
            password_hash="unused",
            role=UserRole.ADMIN,
        )
        db.add_all([subscription, user])
        db.commit()
        db.refresh(user)

    def override_db() -> Generator[Session, None, None]:
        with test_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user_for_billing] = lambda: user
    try:
        yield TestClient(app), test_session, user
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user_for_billing, None)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_trial_can_be_canceled_and_resumed_without_unlocking_checkout(billing_client):
    client, _, _ = billing_client
    started = client.post("/billing/start-trial")
    assert started.status_code == 200, started.text
    original_end = started.json()["trial_ends_at"]

    canceled = client.post("/billing/cancel")
    assert canceled.status_code == 200, canceled.text
    assert canceled.json()["status"] == "trialing"
    assert canceled.json()["canceled_at"] is not None
    assert canceled.json()["trial_ends_at"] == original_end

    checkout = client.post(
        "/billing/mpesa/checkout",
        json={"plan_code": "starter", "phone_number": "0712345678"},
    )
    assert checkout.status_code == 409

    resumed = client.post("/billing/resume-trial")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["canceled_at"] is None
    assert resumed.json()["trial_ends_at"] == original_end


def test_checkout_becomes_available_only_after_trial_expiry(billing_client, monkeypatch):
    client, test_session, user = billing_client
    started = client.post("/billing/start-trial")
    assert started.status_code == 200, started.text

    with test_session() as db:
        subscription = db.scalar(select(Subscription).where(Subscription.shop_id == user.shop_id))
        subscription.trial_ends_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        subscription.current_period_end = subscription.trial_ends_at
        db.commit()

    def fake_checkout(db, *, shop_id, user_id, plan, phone_number, amount=None, billing_cycle="monthly"):
        return SimpleNamespace(
            id=1,
            phone_number=phone_number,
            status=BillingPaymentStatus.PENDING,
        )

    monkeypatch.setattr("app.api.routes.billing.create_billing_payment", fake_checkout)
    checkout = client.post(
        "/billing/mpesa/checkout",
        json={"plan_code": "business", "phone_number": "0712345678"},
    )

    assert checkout.status_code == 202, checkout.text


@pytest.mark.parametrize(
    ("billing_cycle", "amount", "months"),
    [
        ("monthly", 999, 1),
        ("six_month", 5994, 6),
        ("annual", 9990, 12),
    ],
)
def test_checkout_selects_price_and_activates_the_matching_term(
    billing_client, monkeypatch, billing_cycle, amount, months
):
    client, test_session, user = billing_client
    with test_session() as db:
        subscription = db.scalar(select(Subscription).where(Subscription.shop_id == user.shop_id))
        subscription.current_period_end = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    def fake_checkout(db, *, shop_id, user_id, plan, phone_number, amount=None, billing_cycle="monthly"):
        payment = BillingPayment(
            id=42,
            shop_id=shop_id,
            user_id=user_id,
            plan_id=plan.id,
            amount=amount,
            phone_number="254712345678",
            status=BillingPaymentStatus.PENDING,
            checkout_request_id="checkout-request",
            merchant_request_id="merchant-request",
            billing_cycle=billing_cycle,
        )
        db.add(payment)
        db.commit()
        return payment

    monkeypatch.setattr("app.api.routes.billing.create_billing_payment", fake_checkout)
    checkout = client.post(
        "/billing/mpesa/checkout",
        json={
            "plan_code": "business",
            "phone_number": "0712345678",
            "billing_cycle": billing_cycle,
        },
    )
    assert checkout.status_code == 202, checkout.text
    assert checkout.json()["amount"] == amount

    callback = client.post(
        "/billing/mpesa/callback",
        json={
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "checkout-request",
                    "MerchantRequestID": "merchant-request",
                    "ResultCode": 0,
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "Amount", "Value": amount},
                            {"Name": "MpesaReceiptNumber", "Value": "RIS123"},
                            {"Name": "PhoneNumber", "Value": 254712345678},
                        ]
                    },
                }
            }
        },
    )
    assert callback.status_code == 200, callback.text

    with test_session() as db:
        subscription = db.scalar(select(Subscription).where(Subscription.shop_id == user.shop_id))
        assert subscription.billing_cycle == billing_cycle
        expected_end = subscription.current_period_start
        month_index = expected_end.month - 1 + months
        year = expected_end.year + month_index // 12
        month = month_index % 12 + 1
        from calendar import monthrange

        expected_end = expected_end.replace(
            year=year,
            month=month,
            day=min(expected_end.day, monthrange(year, month)[1]),
        )
        assert subscription.current_period_end == expected_end
