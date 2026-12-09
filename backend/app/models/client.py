import uuid
from sqlalchemy import Boolean, String, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, UUIDPrimaryKey, TimestampMixin


class Client(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "clients"

    name: Mapped[str] = mapped_column(String(180), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    industry: Mapped[str | None] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    autonomy_policy: Mapped[str] = mapped_column(String(32), default="review_by_exception", nullable=False)
    monthly_budget_usd: Mapped[float] = mapped_column(Numeric(10, 2), default=100, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
