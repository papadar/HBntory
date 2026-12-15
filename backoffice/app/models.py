"""SQLAlchemy models for the tables created by db/schema.sql.

The schema file stays the source of truth; these classes only map onto it.
"""
from flask_login import UserMixin
from sqlalchemy import ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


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

    user_type: Mapped[UserType] = relationship()
    branch: Mapped[Branch] = relationship()

    def get_id(self):
        return str(self.user_id)
