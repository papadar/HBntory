"""SQLAlchemy models for the tables created by db/schema.sql.

The schema file stays the source of truth; these classes only map onto it.
"""
import hashlib
from datetime import datetime

from flask_login import UserMixin
from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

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

    user_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    user_type_id: Mapped[int] = mapped_column(ForeignKey("user_types.user_type_id"))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.branch_id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    user_type: Mapped[UserType] = relationship()
    branch: Mapped[Branch] = relationship()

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
