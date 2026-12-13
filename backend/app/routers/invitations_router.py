"""Secure Freelancer–Customer Invitation System (BriefSync).

- Cryptographically random tokens; ONLY HMAC-SHA256 hashes are persisted in DB.
- Supports expiration, revocation, regeneration, recipient email binding, replay protection,
  and transactional acceptance that creates verified project membership.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import re
import secrets
import smtplib
import uuid
from email.message import EmailMessage
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import Invitation, Project, ProjectMember, User
from app.routers.demo_router import extract_demo_workspace_tag
from app.schemas.contracts import (
    AuthResponse,
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationOTPRequest,
    UserOut,
)
from app.security.auth import (
    create_session_token,
    generate_secure_token,
    get_current_user,
    get_optional_user,
    hash_password,
    hash_token,
    log_audit,
    rate_limiter,
    require_project_membership,
    verify_password,
)
from app.services.project_service import event_bus, notify_project_members

router = APIRouter(prefix="/api", tags=["Invitations (BriefSync)"])


def _normalize_dt(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _is_smtp_ready() -> bool:
    return bool(
        os.getenv("SMTP_HOST", "").strip()
        and os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "")).strip()
    )


def _is_email_otp_required(settings) -> bool:
    return (
        (settings.app_env.lower() == "production" and _is_smtp_ready())
        or os.getenv("REQUIRE_EMAIL_OTP", "").lower() in {"1", "true", "yes"}
    )


def _extract_valid_origin(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    parsed = urlparse(raw_url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    port_part = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme.lower()}://{parsed.hostname.lower()}{port_part}"


def _resolve_public_frontend_base(request: Request, settings) -> str:
    """Resolve the deployed public frontend origin for customer invitation links.

    Guarantees newly generated invitation URLs use the deployed public HTTPS frontend
    domain rather than localhost/127.0.0.1 whenever called from a hosted frontend or
    when FRONTEND_URL is configured.
    """
    configured = (settings.frontend_url or "").strip().rstrip("/")
    configured_is_loopback = settings.is_loopback_url(configured)

    req_origin = _extract_valid_origin(request.headers.get("origin")) or _extract_valid_origin(
        request.headers.get("referer")
    )
    if req_origin:
        origin_is_loopback = settings.is_loopback_url(req_origin)
        allowed_origins = set(settings.cors_origin_list)
        regex_pattern = settings.dev_cors_origin_regex
        regex_allowed = bool(regex_pattern and re.match(regex_pattern, req_origin))
        # Prefer the exact validated Origin if it is allowed by CORS (e.g., custom domain or Vercel URL)
        # OR if FRONTEND_URL was still left on localhost while the caller is on a public HTTPS origin.
        if (req_origin in allowed_origins or regex_allowed) and (not origin_is_loopback or configured_is_loopback):
            return req_origin
        if configured_is_loopback and req_origin.startswith("https://") and not origin_is_loopback:
            return req_origin

    if configured:
        return configured
    return "http://localhost:5173"


@router.get("/projects/{project_id}/invitations")
def list_invitations(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    invs = (
        db.query(Invitation)
        .filter(Invitation.project_id == project.id)
        .order_by(Invitation.created_at.desc())
        .all()
    )
    now = datetime.now(timezone.utc)
    result = []
    for inv in invs:
        exp = _normalize_dt(inv.expires_at)
        if inv.revoked_at:
            inv_status = "revoked"
        elif inv.accepted_at:
            inv_status = "accepted"
        elif exp < now:
            inv_status = "expired"
        else:
            inv_status = "active"
        result.append(
            {
                "id": inv.id,
                "project_id": inv.project_id,
                "token_prefix": inv.token_prefix,
                "recipient_email": inv.recipient_email,
                "recipient_name": inv.recipient_name,
                "passcode_protected": bool(inv.passcode_hash),
                "status": inv_status,
                "expires_at": inv.expires_at.isoformat(),
                "revoked_at": inv.revoked_at.isoformat() if inv.revoked_at else None,
                "accepted_at": inv.accepted_at.isoformat() if inv.accepted_at else None,
                "created_at": inv.created_at.isoformat(),
            }
        )
    return result


@router.post("/projects/{project_id}/invitations", status_code=status.HTTP_201_CREATED)
def create_invitation(
    project_id: str,
    payload: InvitationCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    settings = get_settings()
    raw_token, token_hash = generate_secure_token(32)
    hours = payload.expiry_hours or settings.invitation_expiry_hours
    expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)
    inv_id = str(uuid.uuid4())
    raw_passcode = (payload.passcode or "").strip()
    passcode_hash = hash_token(f"invite_pass:{inv_id}:{raw_passcode}") if raw_passcode else None

    inv = Invitation(
        id=inv_id,
        project_id=project.id,
        created_by_id=current_user.id,
        token_hash=token_hash,
        token_prefix=raw_token[:8],
        recipient_email=(payload.recipient_email.lower().strip() if payload.recipient_email else (project.customer_email.lower().strip() if project.customer_email else None)),
        recipient_name=(payload.recipient_name.strip() if payload.recipient_name else (project.customer_name or None)),
        passcode_hash=passcode_hash,
        expires_at=expires_at,
    )
    db.add(inv)
    log_audit(
        db,
        "invitation_created",
        "invitation",
        inv.id,
        project_id=project.id,
        user_id=current_user.id,
        details={
            "recipient_email": inv.recipient_email,
            "expires_at": expires_at.isoformat(),
            "passcode_protected": bool(passcode_hash),
        },
    )
    db.commit()
    db.refresh(inv)

    base_frontend = _resolve_public_frontend_base(request, settings)
    invite_url = f"{base_frontend}/invite/{raw_token}"

    return {
        "id": inv.id,
        "project_id": project.id,
        "token": raw_token,  # Shown ONCE to the freelancer to copy; never stored in plaintext!
        "invite_url": invite_url,
        "recipient_email": inv.recipient_email,
        "recipient_name": inv.recipient_name,
        "passcode_protected": bool(inv.passcode_hash),
        "expires_at": inv.expires_at.isoformat(),
        "status": "active",
    }


@router.delete("/invitations/{invitation_id}")
def revoke_invitation(
    invitation_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    inv = db.query(Invitation).filter(Invitation.id == invitation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    require_project_membership(db, inv.project_id, current_user, required_role="freelancer")
    inv.revoked_at = datetime.now(timezone.utc)
    log_audit(db, "invitation_revoked", "invitation", inv.id, project_id=inv.project_id, user_id=current_user.id)
    db.commit()
    return {"ok": True, "id": inv.id, "status": "revoked"}


@router.get("/invitations/{raw_token}")
def inspect_invitation(raw_token: str, db: Session = Depends(get_db)):
    """Public metadata lookup for an invitation link (validates token hash, expiry, revocation, replay)."""
    th = hash_token(raw_token)
    inv = db.query(Invitation).filter(Invitation.token_hash == th).first()
    if not inv:
        raise HTTPException(status_code=404, detail="This invitation link is invalid.")
    if inv.revoked_at is not None:
        raise HTTPException(status_code=410, detail="This invitation link has been revoked by the freelancer.")
    if inv.accepted_at is not None:
        raise HTTPException(status_code=410, detail="This invitation link has already been used.")
    if _normalize_dt(inv.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="This invitation link has expired. Please ask the freelancer for a new link.")

    project = db.query(Project).filter(Project.id == inv.project_id).first()
    freelancer = db.query(User).filter(User.id == inv.created_by_id).first()
    settings = get_settings()
    smtp_ready = _is_smtp_ready()
    return {
        "valid": True,
        "project_id": project.id if project else inv.project_id,
        "project_title": project.title if project else "Project",
        "project_category": project.category if project else "custom_projects",
        "freelancer_name": freelancer.full_name if freelancer else "Freelancer",
        "recipient_email_required": bool(inv.recipient_email),
        "recipient_email_hint": (
            inv.recipient_email[:2] + "***@" + inv.recipient_email.split("@", 1)[1]
            if inv.recipient_email and "@" in inv.recipient_email
            else None
        ),
        "recipient_name": inv.recipient_name,
        "expires_at": inv.expires_at.isoformat(),
        "passcode_required": bool(inv.passcode_hash),
        "email_otp_enabled": smtp_ready,
        "email_otp_required": _is_email_otp_required(settings),
    }


def _send_otp_via_smtp(recipient_email: str, otp_code: str, project_title: str) -> bool:
    """Send 6-digit verification code via configured SMTP server. Returns True ONLY if actually delivered."""
    host = os.getenv("SMTP_HOST", "").strip()
    user = os.getenv("SMTP_USER", "").strip()
    pw = os.getenv("SMTP_PASSWORD", "").strip()
    sender = os.getenv("SMTP_FROM", user).strip()
    if not (host and sender):
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    msg = EmailMessage()
    msg["Subject"] = f"BriefReady Verification Code for {project_title}"
    msg["From"] = sender
    msg["To"] = recipient_email
    msg.set_content(
        f"Your BriefReady one-time verification code is: {otp_code}\n"
        "This code expires in 10 minutes. Do not share it."
    )
    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            if user and pw:
                server.login(user, pw)
            server.send_message(msg)
        return True
    except Exception:
        return False


@router.post("/invitations/{raw_token}/request-otp")
def request_invitation_otp(
    raw_token: str,
    payload: InvitationOTPRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Issue a cryptographically generated 6-digit Email OTP (stored strictly as HMAC-SHA256 hash).

    If SMTP credentials are configured, dispatches via real SMTP. Otherwise honestly reports
    `email_delivery_mode = 'smtp_not_configured'` and does NOT fake email delivery.
    """
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"invite_otp:{client_ip}", limit=10)

    th = hash_token(raw_token)
    inv = db.query(Invitation).filter(Invitation.token_hash == th).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invalid invitation token.")
    if inv.revoked_at is not None or inv.accepted_at is not None or _normalize_dt(inv.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Invitation is no longer active.")

    email = payload.email.lower().strip()
    if inv.recipient_email and inv.recipient_email.lower().strip() != email:
        raise HTTPException(status_code=403, detail="Email does not match the invited recipient.")

    otp_code = f"{secrets.randbelow(1000000):06d}"
    inv.otp_hash = hash_token(f"{inv.id}:{email}:{otp_code}")
    inv.otp_expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    inv.otp_attempts = 0
    db.commit()

    project = db.query(Project).filter(Project.id == inv.project_id).first()
    delivered = _send_otp_via_smtp(email, otp_code, project.title if project else "BriefReady Project")
    return {
        "ok": True,
        "email_delivery_mode": "smtp_sent" if delivered else "smtp_not_configured",
        "expires_in_minutes": 10,
        "message": (
            "Verification code sent to your email."
            if delivered
            else "Outbound SMTP is not configured in this environment. You may still join with password verification (marked as unverified email ownership)."
        ),
    }


@router.post("/invitations/{raw_token}/accept")
def accept_invitation(
    raw_token: str,
    payload: InvitationAcceptRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    existing_user: User | None = Depends(get_optional_user),
):
    """Transactionally verify recipient identity (with optional Email OTP ownership verification),
    create/sign-in customer account, grant project membership, and consume single-use token."""
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"invite_accept:{client_ip}", limit=25)

    th = hash_token(raw_token)
    inv = db.query(Invitation).filter(Invitation.token_hash == th).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invalid invitation token.")
    if inv.revoked_at is not None:
        raise HTTPException(status_code=410, detail="This invitation has been revoked.")
    if inv.accepted_at is not None:
        raise HTTPException(status_code=410, detail="This invitation has already been accepted (replay blocked).")
    if _normalize_dt(inv.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="This invitation has expired.")

    email = payload.email.lower().strip()
    if inv.recipient_email and inv.recipient_email.lower().strip() != email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation is bound to a different recipient email address.",
        )

    # Verify optional shared invitation passcode when configured by the freelancer
    passcode_verified = False
    if inv.passcode_hash:
        if inv.passcode_attempts >= 5:
            raise HTTPException(
                status_code=429,
                detail="Too many invalid invitation passcode attempts. Ask the freelancer for a new invitation.",
            )
        submitted_passcode = (payload.passcode or "").strip()
        if not submitted_passcode:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invitation passcode is required to accept this project invitation.",
            )
        expected_pass_hash = hash_token(f"invite_pass:{inv.id}:{submitted_passcode}")
        if not secrets.compare_digest(inv.passcode_hash, expected_pass_hash):
            inv.passcode_attempts += 1
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid invitation passcode.")
        passcode_verified = True

    # Verify Email OTP if submitted (enforces max 5 attempts + 10-minute expiry)
    # V5 Security (Section 15): In production with SMTP configured (or REQUIRE_EMAIL_OTP=true), NEVER allow silent OTP bypass!
    require_otp = _is_email_otp_required(get_settings())
    email_ownership_verified = False
    if require_otp and not (payload.otp_code or "").strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email OTP verification is required in production. Request a 6-digit verification code first.",
        )
    if payload.otp_code:
        if not inv.otp_hash or not inv.otp_expires_at:
            raise HTTPException(status_code=400, detail="No active verification code found. Please request a new code.")
        if inv.otp_attempts >= 5:
            raise HTTPException(status_code=429, detail="Too many invalid OTP attempts. Request a new verification code.")
        if _normalize_dt(inv.otp_expires_at) < datetime.now(timezone.utc):
            raise HTTPException(status_code=410, detail="Verification code expired. Please request a new code.")
        expected = hash_token(f"{inv.id}:{email}:{payload.otp_code.strip()}")
        if not secrets.compare_digest(inv.otp_hash, expected):
            inv.otp_attempts += 1
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid verification code.")
        email_ownership_verified = True
        inv.email_verified = True

    # Identify or register the customer
    user = db.query(User).filter(User.email == email).first()
    if user:
        same_demo_pair = bool(
            user.is_demo
            and existing_user is not None
            and existing_user.is_demo
            and extract_demo_workspace_tag(user.email)
            and extract_demo_workspace_tag(user.email) == extract_demo_workspace_tag(existing_user.email)
        )
        if existing_user and existing_user.id == user.id:
            pass
        elif same_demo_pair:
            # Connected demo workspace session accepting its paired demo customer invite cleanly
            pass
        elif payload.password:
            if not verify_password(payload.password, user.password_hash):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="An account with this email already exists. Please enter the correct password to join.",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="An account with this email already exists. Please provide your password to verify identity.",
            )
    else:
        if not payload.password or len(payload.password) < 8:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please set a password (minimum 8 characters) to secure your customer portal access.",
            )
        user = User(
            email=email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            role="customer",
        )
        db.add(user)
        db.flush()

    # Grant project membership (idempotent if already a member)
    existing_member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == inv.project_id, ProjectMember.user_id == user.id)
        .first()
    )
    if not existing_member:
        db.add(ProjectMember(project_id=inv.project_id, user_id=user.id, role="customer"))

    # Consume token (prevents replay)
    inv.accepted_at = datetime.now(timezone.utc)
    inv.accepted_by_id = user.id

    project = db.query(Project).filter(Project.id == inv.project_id).first()
    notify_project_members(
        db,
        inv.project_id,
        exclude_user_id=user.id,
        kind="customer_joined",
        title=f"Customer joined {project.title if project else 'project'}",
        message=f"{user.full_name} verified their invitation and joined the project portal.",
    )
    log_audit(
        db,
        "invitation_accepted",
        "invitation",
        inv.id,
        project_id=inv.project_id,
        user_id=user.id,
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(user)

    token, expires_at = create_session_token(
        db,
        user,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip,
    )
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
    event_bus.publish(inv.project_id, "customer_joined", {"customer_name": user.full_name})

    return {
        "project_id": inv.project_id,
        "email_ownership_verified": email_ownership_verified,
        "passcode_verified": passcode_verified,
        "verification_note": (
            "Email ownership verified via one-time code."
            if email_ownership_verified
            else "Joined via invitation token + recipient email match (outbound email OTP not enabled in this environment)."
        ),
        "auth": AuthResponse(
            access_token=token,
            expires_at=expires_at,
            user=UserOut(
                id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=user.role,
                organization=user.organization,
                is_demo=user.is_demo,
                created_at=user.created_at,
            ),
        ).model_dump(),
    }
