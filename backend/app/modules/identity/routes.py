from typing import Optional
from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.errors import UnauthorizedError
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.identity.schemas import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from backend.app.modules.identity.service import IdentityService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    data: UserRegisterRequest,
    session: AsyncSession = Depends(get_db),
) -> UserResponse:
    user = await IdentityService.register(session=session, data=data)
    return UserResponse.model_validate(user)


@router.post("/login", response_model=TokenResponse)
async def login(
    data: UserLoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "127.0.0.1"
    token_resp, refresh_token, _ = await IdentityService.login(
        session=session, data=data, client_ip=client_ip
    )

    # Set httpOnly refresh cookie
    max_age_seconds = settings.jwt_refresh_expiry_days * 86400
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=not settings.debug and settings.environment == "production",
        path="/api/v1/auth",
    )
    return token_resp


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token_endpoint(
    refresh_token: Optional[str] = Cookie(None),
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    if not refresh_token:
        raise UnauthorizedError("Missing refresh token cookie")
    return await IdentityService.refresh(session=session, refresh_token=refresh_token)


@router.post("/logout")
async def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    await IdentityService.logout(session=session, user=current_user)
    response.delete_cookie(key="refresh_token", path="/api/v1/auth")
    return {"detail": "Logged out successfully"}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
