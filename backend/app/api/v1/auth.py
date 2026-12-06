from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.deps import bearer_scheme, get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import auth_rate_limiter, rate_limit_dependency
from app.core.security import (
    create_access_token,
    decode_access_token,
    encrypt_secret,
    hash_password,
    verify_password,
)
from app.models.user import User, UserSession
from app.schemas.auth import (
    AuthTokenResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetResponse,
    UserLoginRequest,
    UserProfileUpdateRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        github_username=user.github_username,
        has_github_token=bool(user.encrypted_github_token),
        created_at=user.created_at,
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency(auth_rate_limiter, "auth_register"))],
)
def register(
    payload: UserRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="developer",
    )
    db.add(user)
    db.flush()

    token, jti, expires_at = create_access_token(subject=user.id)
    session = UserSession(
        user_id=user.id,
        token_jti=jti,
        ip_address=request.client.host if request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:250],
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(user)

    record_audit_log(
        db,
        user_id=user.id,
        action="user.register",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )

    return AuthTokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=_to_user_response(user),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_dependency(auth_rate_limiter, "auth_login"))],
)
def login(
    payload: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    token, jti, expires_at = create_access_token(subject=user.id)
    session = UserSession(
        user_id=user.id,
        token_jti=jti,
        ip_address=request.client.host if request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:250],
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()

    record_audit_log(
        db,
        user_id=user.id,
        action="user.login",
        resource_type="session",
        resource_id=session.id,
        request=request,
    )

    return AuthTokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=_to_user_response(user),
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if credentials and credentials.credentials:
        decoded = decode_access_token(credentials.credentials)
        jti = decoded.get("jti") if decoded else None
        if jti:
            session = (
                db.query(UserSession)
                .filter(UserSession.token_jti == jti, UserSession.user_id == user.id)
                .first()
            )
            if session:
                session.is_revoked = True
                db.commit()

    record_audit_log(
        db,
        user_id=user.id,
        action="user.logout",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)):
    return _to_user_response(user)


@router.patch("/me", response_model=UserResponse)
def update_profile(
    payload: UserProfileUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.github_username is not None:
        user.github_username = payload.github_username.strip() or None
    if payload.github_token is not None:
        token_val = payload.github_token.strip()
        user.encrypted_github_token = encrypt_secret(token_val) if token_val else None

    db.commit()
    db.refresh(user)
    record_audit_log(
        db,
        user_id=user.id,
        action="user.profile_update",
        resource_type="user",
        resource_id=user.id,
        request=request,
        details={"github_token_updated": payload.github_token is not None},
    )
    return _to_user_response(user)


@router.post(
    "/password-reset/request",
    response_model=PasswordResetResponse,
    dependencies=[Depends(rate_limit_dependency(auth_rate_limiter, "auth_reset"))],
)
def request_password_reset(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    preview = None
    if user:
        raw_token = secrets.token_urlsafe(24)
        user.reset_token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.commit()
        if settings.APP_ENV == "development":
            preview = raw_token

    return PasswordResetResponse(
        message="If an account matches that email, a password reset token has been generated.",
        reset_token_preview=preview,
    )


@router.post(
    "/password-reset/confirm",
    dependencies=[Depends(rate_limit_dependency(auth_rate_limiter, "auth_reset_confirm"))],
)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.reset_token_hash or not user.reset_token_expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token.",
        )

    expires = user.reset_token_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token has expired.",
        )

    candidate_hash = hashlib.sha256(payload.reset_token.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(candidate_hash, user.reset_token_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token.",
        )

    user.hashed_password = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    # Revoke active sessions on password reset
    db.query(UserSession).filter(UserSession.user_id == user.id).update(
        {"is_revoked": True}
    )
    db.commit()

    record_audit_log(
        db,
        user_id=user.id,
        action="user.password_reset",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    return {"message": "Password reset successfully. Please log in with your new password."}
