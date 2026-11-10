import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.core.errors import ConflictError, UnauthorizedError
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    login_throttle,
    verify_password,
)
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.identity.repository import UserRepository
from backend.app.modules.identity.schemas import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
)


class IdentityService:
    @staticmethod
    async def register(session: AsyncSession, data: UserRegisterRequest) -> User:
        existing = await UserRepository.get_by_email(session, data.email)
        if existing:
            raise ConflictError("A user with this email address already exists")

        user_count = await UserRepository.count_users(session)
        is_admin = user_count == 0

        hashed_pw = hash_password(data.password)
        user = await UserRepository.create(
            session=session,
            email=data.email,
            hashed_password=hashed_pw,
            full_name=data.full_name,
            is_admin=is_admin,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user" if is_admin else "system",
            actor_id=str(user.id),
            action="user.registered",
            target_type="user",
            target_id=str(user.id),
            payload={"email": user.email, "is_admin": is_admin},
        )
        await session.commit()
        await session.refresh(user)
        return user

    @staticmethod
    async def login(
        session: AsyncSession, data: UserLoginRequest, client_ip: str
    ) -> tuple[TokenResponse, str, User]:
        throttle_key = f"{client_ip}:{data.email.lower()}"
        login_throttle.check_throttle(throttle_key)

        user = await UserRepository.get_by_email(session, data.email)
        if not user or not verify_password(data.password, user.hashed_password):
            login_throttle.record_failure(throttle_key)
            await AuditWriter.record_event(
                session=session,
                actor_type="system",
                actor_id="anonymous",
                action="user.login_failed",
                target_type="user",
                payload={"email": data.email.lower(), "client_ip": client_ip},
            )
            await session.commit()
            raise UnauthorizedError("Invalid email or password")

        if not user.is_active:
            raise UnauthorizedError("User account is inactive")

        login_throttle.clear(throttle_key)

        access_token = create_access_token(
            user_id=str(user.id),
            email=user.email,
            is_admin=user.is_admin,
            token_version=user.token_version,
        )
        refresh_token = create_refresh_token(
            user_id=str(user.id),
            token_version=user.token_version,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(user.id),
            action="user.login",
            target_type="user",
            target_id=str(user.id),
            payload={"email": user.email},
        )
        await session.commit()

        token_resp = TokenResponse(
            access_token=access_token,
            token_type="bearer",
            expires_in=settings.jwt_access_expiry_minutes * 60,
        )
        return token_resp, refresh_token, user

    @staticmethod
    async def refresh(session: AsyncSession, refresh_token: str) -> TokenResponse:
        payload = decode_token(refresh_token, expected_type="refresh")
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise UnauthorizedError("Invalid token subject")

        try:
            user_id = uuid.UUID(user_id_str)
        except ValueError:
            raise UnauthorizedError("Invalid user ID in token")

        user = await UserRepository.get_by_id(session, user_id)
        if not user or not user.is_active:
            raise UnauthorizedError("User account not found or inactive")

        if user.token_version != payload.get("token_version"):
            raise UnauthorizedError("Token has been revoked")

        access_token = create_access_token(
            user_id=str(user.id),
            email=user.email,
            is_admin=user.is_admin,
            token_version=user.token_version,
        )
        return TokenResponse(
            access_token=access_token,
            token_type="bearer",
            expires_in=settings.jwt_access_expiry_minutes * 60,
        )

    @staticmethod
    async def logout(session: AsyncSession, user: User) -> None:
        await UserRepository.increment_token_version(session, user.id)
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(user.id),
            action="user.logout",
            target_type="user",
            target_id=str(user.id),
        )
        await session.commit()
