"""Authentication router: register, login, logout, profile settings."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import User
from app.schemas.contracts import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserOut,
    UserUpdateRequest,
)
from app.security.auth import (
    create_session_token,
    get_current_user,
    hash_password,
    log_audit,
    rate_limiter,
    revoke_session_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization=user.organization,
        is_demo=user.is_demo,
        created_at=user.created_at,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"register:{client_ip}", limit=20)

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
        password_hash=hash_password(payload.password),
        role=payload.role,
        organization=payload.organization.strip() if payload.organization else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token, expires_at = create_session_token(
        db,
        user,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip,
    )
    log_audit(db, "user_registered", "user", user.id, user_id=user.id, ip_address=client_ip)
    db.commit()

    settings = get_settings()
    is_prod = settings.app_env.lower() == "production"
    response.set_cookie(
        key="briefready_session",
        value=token,
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
        max_age=settings.session_expire_hours * 3600,
    )
    return AuthResponse(access_token=token, expires_at=expires_at, user=_user_out(user))


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"login:{client_ip}", limit=30)

    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token, expires_at = create_session_token(
        db,
        user,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip,
    )
    log_audit(db, "user_login", "user", user.id, user_id=user.id, ip_address=client_ip)
    db.commit()

    settings = get_settings()
    is_prod = settings.app_env.lower() == "production"
    response.set_cookie(
        key="briefready_session",
        value=token,
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
        max_age=settings.session_expire_hours * 3600,
    )
    return AuthResponse(access_token=token, expires_at=expires_at, user=_user_out(user))


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    auth_header = request.headers.get("authorization", "")
    bearer_tok = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else None
    cookie_tok = request.cookies.get("briefready_session")
    for raw_tok in {t for t in (bearer_tok, cookie_tok) if t}:
        revoke_session_token(db, raw_tok)
    log_audit(db, "user_logout", "user", current_user.id, user_id=current_user.id)
    db.commit()
    settings = get_settings()
    is_prod = settings.app_env.lower() == "production"
    response.delete_cookie(
        "briefready_session",
        path="/",
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
    )
    return {"ok": True, "message": "Signed out successfully."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return _user_out(current_user)


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.organization is not None:
        current_user.organization = payload.organization.strip() or None
    db.commit()
    db.refresh(current_user)
    return _user_out(current_user)
