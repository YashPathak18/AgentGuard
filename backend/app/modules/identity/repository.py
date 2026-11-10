from typing import Optional
import uuid
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.identity.models import User


class UserRepository:
    @staticmethod
    async def get_by_id(session: AsyncSession, user_id: uuid.UUID) -> Optional[User]:
        stmt = select(User).where(User.id == user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_email(session: AsyncSession, email: str) -> Optional[User]:
        stmt = select(User).where(User.email == email.lower().strip())
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def count_users(session: AsyncSession) -> int:
        stmt = select(func.count(User.id))
        result = await session.execute(stmt)
        return result.scalar_one() or 0

    @staticmethod
    async def create(
        session: AsyncSession,
        email: str,
        hashed_password: str,
        full_name: str,
        is_admin: bool,
    ) -> User:
        user = User(
            email=email.lower().strip(),
            hashed_password=hashed_password,
            full_name=full_name.strip(),
            is_admin=is_admin,
            is_active=True,
            token_version=1,
        )
        session.add(user)
        await session.flush()
        return user

    @staticmethod
    async def increment_token_version(session: AsyncSession, user_id: uuid.UUID) -> int:
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(token_version=User.token_version + 1)
            .returning(User.token_version)
        )
        result = await session.execute(stmt)
        return result.scalar_one()
