import enum
from decimal import Decimal
from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, Date, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin
from app.models.shop import Shop
from app.models.user import User

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.customer_payment import CustomerPayment


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    MPESA = "mpesa"
    POCHI = "pochi"
    TILL = "till"
    PAYBILL = "paybill"


class SaleStatus(str, enum.Enum):
    COMPLETED = "completed"
    VOIDED = "voided"   # used from Phase 13 onward; not created by any code yet
    PENDING = "pending"
    FAILED = "failed"


class Sale(TimestampMixin, Base):
    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("shop_id", "client_id", name="uq_sales_shop_client_id"),
        UniqueConstraint("mpesa_receipt_number", name="uq_sales_mpesa_receipt_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), nullable=False, index=True)
    cashier_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    client_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=True)

    subtotal: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    amount_received: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    change: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, name="payment_method", values_callable=lambda e: [m.value for m in e]),
        default=PaymentMethod.CASH,
        nullable=False,
    )
    status: Mapped[SaleStatus] = mapped_column(
        Enum(SaleStatus, name="sale_status", values_callable=lambda e: [m.value for m in e]),
        default=SaleStatus.COMPLETED,
        nullable=False,
    )
    mpesa_checkout_request_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    mpesa_merchant_request_id: Mapped[str | None] = mapped_column(String(100))
    mpesa_phone_number: Mapped[str | None] = mapped_column(String(12))
    mpesa_receipt_number: Mapped[str | None] = mapped_column(String(30))
    payment_destination_number: Mapped[str | None] = mapped_column(String(50))
    payment_account_number: Mapped[str | None] = mapped_column(String(100))

    shop: Mapped[Shop] = relationship()
    cashier: Mapped[User] = relationship()
    items: Mapped[list["SaleItem"]] = relationship(back_populates="sale", cascade="all, delete-orphan")
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("cash_sessions.id"), nullable=True, index=True
    )
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    is_credit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    customer: Mapped["Customer | None"] = relationship()
    payments: Mapped[list["CustomerPayment"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan"
    )


class SaleItem(TimestampMixin, Base):
    __tablename__ = "sale_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"), nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"), nullable=False)

    # Snapshot at time of sale — never re-derived from the live variant later
    variant_name: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    unit_cost_at_sale: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    cost_is_known_at_sale: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    sale: Mapped[Sale] = relationship(back_populates="items")
