"""SQLAlchemy models for the tables created by db/schema.sql.

The schema file stays the source of truth; these classes only map onto it.
"""
import hashlib
from datetime import datetime

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates

ADMIN_TYPE = "admin"


class Base(DeclarativeBase):
    pass


class Branch(Base):
    __tablename__ = "branches"

    branch_id: Mapped[int] = mapped_column(primary_key=True)
    branch_name: Mapped[str] = mapped_column(unique=True)


class UserType(Base):
    __tablename__ = "user_types"

    user_type_id: Mapped[int] = mapped_column(primary_key=True)
    type_name: Mapped[str] = mapped_column(unique=True)


class User(UserMixin, Base):
    __tablename__ = "users"
    # Mirrors the CHECK in db/schema.sql (where a trigger also lowercases on write).
    __table_args__ = (CheckConstraint("username = lower(username)", name="users_username_lowercase"),)

    user_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    user_type_id: Mapped[int] = mapped_column(ForeignKey("user_types.user_type_id"))
    # None for the admin, set for every common user (enforced by a trigger in db/schema.sql).
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.branch_id"), default=None)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    user_type: Mapped[UserType] = relationship()
    branch: Mapped[Branch | None] = relationship()

    @validates("username")
    def _lowercase_username(self, _key, value):
        # Usernames are stored in lowercase; capitals typed by a user are converted, not rejected.
        return value.lower() if isinstance(value, str) else value

    @property
    def is_admin(self):
        return self.user_type.type_name == ADMIN_TYPE

    @property
    def is_active(self):  # Flask-Login: soft-deleted users can't sign in
        return self.deleted_at is None

    def session_token(self):
        # Changes whenever the password changes, which ends that user's other sessions.
        return hashlib.sha256(self.password_hash.encode()).hexdigest()[:16]

    def get_id(self):
        return f"{self.user_id}:{self.session_token()}"


class BranchStock(Base):
    __tablename__ = "branch_stock"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.branch_id"), primary_key=True)
    sku: Mapped[str] = mapped_column(primary_key=True)
    quantity: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginFailure(Base):
    """One failed sign-in, kept for a short time to rate-limit password guessing (see app/ratelimit.py)."""
    __tablename__ = "login_failures"
    __table_args__ = (
        Index("idx_login_failures_ip_time", "client_ip", "failed_at"),
        Index("idx_login_failures_ip_user_time", "client_ip", "username", "failed_at"),
    )

    failure_id: Mapped[int] = mapped_column(primary_key=True)
    client_ip: Mapped[str]
    username: Mapped[str]
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
