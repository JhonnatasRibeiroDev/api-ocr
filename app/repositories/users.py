import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.users import UserRole
from app.models import User


def get(session: Session, user_id: uuid.UUID) -> User | None:
    return session.get(User, user_id)


def get_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


def create(session: Session, *, email: str, password_hash: str, role: UserRole) -> User:
    user = User(email=email, password_hash=password_hash, role=role, is_active=True)
    session.add(user)
    session.flush()
    return user


def list_page(session: Session, *, limit: int, offset: int) -> tuple[list[User], int]:
    total = session.scalar(select(func.count()).select_from(User)) or 0
    rows = session.scalars(
        select(User).order_by(User.created_at.desc(), User.id).limit(limit).offset(offset)
    ).all()
    return list(rows), total
