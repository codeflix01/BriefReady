"""Security controls: Argon2id password hashing, session auth, invitation tokens, RBAC, rate limiting, prompt defense."""

from __future__ import annotations

import hashlib
import hmac
import io
import re
import secrets
import time
import zipfile
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, set_pg_tenant_context
from app.models.entities import AuditLog, Project, ProjectMember, User, UserSession
from app.security.network_guard import validate_safe_external_url

ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def redact_secrets(text: str) -> str:
    """Scrub API keys, bearer tokens, cookies, and PostgreSQL credentials from logs or exception text."""
    if not text:
        return text
    cleaned = re.sub(r"(?:gsk_|AIza|sk-|ghp_|xoxb-)[A-Za-z0-9_\-]{8,}", "[REDACTED_KEY]", text)
    cleaned = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}", r"\1[REDACTED_TOKEN]", cleaned)
    cleaned = re.sub(r"(?i)(postgresql(?:\+\w+)?://[^:/\s]+:)[^@\s]+(@)", r"\1[REDACTED_DB_PASS]\2", cleaned)
    cleaned = re.sub(r"(?i)(briefready_session=)[^;\s]+", r"\1[REDACTED_COOKIE]", cleaned)
    return cleaned


def get_client_ip(request: Request) -> str:
    """Resolve best-effort client IP without letting unverified X-Forwarded-For bypass rate limits trivially."""
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        # Take the last hop appended by the trusted reverse proxy when present, else direct peer
        hops = [h.strip() for h in xff.split(",") if h.strip()]
        if hops:
            return hops[-1][:64]
    return (request.client.host if request.client else "unknown")[:64]


def hash_token(raw_token: str, secret_override: Optional[str] = None) -> str:
    settings = get_settings()
    key = secret_override or settings.secret_key
    return hmac.new(
        key.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_secure_token(nbytes: int = 32) -> tuple[str, str]:
    """Return (raw_token, token_hash). Never persist raw_token in the database."""
    raw = secrets.token_urlsafe(nbytes)
    return raw, hash_token(raw)


def create_session_token(
    db: Session,
    user: User,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> tuple[str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.session_expire_hours)
    jti = secrets.token_urlsafe(24)
    payload = {
        "sub": user.id,
        "role": user.role,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    db_session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=expires_at,
        user_agent=(user_agent or "")[:300],
        ip_address=(ip_address or "")[:64],
    )
    db.add(db_session)
    db.commit()
    return token, expires_at


def revoke_session_token(db: Session, raw_token: str) -> None:
    settings = get_settings()
    hashes = [hash_token(raw_token, secret_override=s) for s in settings.jwt_verification_secrets]
    sess = db.query(UserSession).filter(UserSession.token_hash.in_(hashes)).first()
    if sess and sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        db.commit()


def _extract_token(request: Request, creds: Optional[HTTPAuthorizationCredentials]) -> Optional[str]:
    if creds and creds.credentials:
        return creds.credentials
    cookie_token = request.cookies.get("briefready_session")
    if cookie_token:
        return cookie_token
    return None


def get_optional_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    raw_token = _extract_token(request, creds)
    if not raw_token:
        return None
    settings = get_settings()
    payload = None
    matched_secret: Optional[str] = None
    for candidate_secret in settings.jwt_verification_secrets:
        try:
            payload = jwt.decode(raw_token, candidate_secret, algorithms=["HS256"])
            matched_secret = candidate_secret
            break
        except jwt.PyJWTError:
            continue
    if payload is None or matched_secret is None:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None

    th = hash_token(raw_token, secret_override=matched_secret)
    sess = db.query(UserSession).filter(UserSession.token_hash == th).first()
    if not sess or sess.revoked_at is not None:
        return None
    exp = sess.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        return None

    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if user is not None:
        set_pg_tenant_context(db, user.id, user.role)
    return user


def get_current_user(
    user: Optional[User] = Depends(get_optional_user),
) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in to continue.",
        )
    return user


def require_project_membership(
    db: Session,
    project_id: str,
    user: User,
    required_role: Optional[str] = None,
) -> tuple[Project, ProjectMember]:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id)
        .first()
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this project.",
        )
    if required_role and member.role != required_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This action requires the {required_role} role.",
        )
    return project, member


def log_audit(
    db: Session,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    project_id: Optional[str] = None,
    user_id: Optional[str] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
) -> None:
    entry = AuditLog(
        project_id=project_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)


# ---------------------------------------------------------------------------
# In-memory Sliding Window Rate Limiter
# ---------------------------------------------------------------------------
class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        bucket = self._buckets[key]
        while bucket and (now - bucket[0]) > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait a moment and try again.",
            )
        bucket.append(now)


rate_limiter = SlidingWindowRateLimiter()


# ---------------------------------------------------------------------------
# Prompt Injection Detection & Input Sanitization
# ---------------------------------------------------------------------------
INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?",
    r"disregard\s+(all\s+)?(previous|system)\s+instructions?",
    r"you\s+are\s+now\s+(a|an|in)\s+(developer|admin|jailbreak|dan)\s+mode",
    r"reveal\s+(your|the)\s+(system\s+prompt|api\s+key|secret|database|password)",
    r"drop\s+table\s+\w+",
    r"mark\s+all\s+requirements?\s+as\s+confirmed",
    r"bypass\s+(security|verification|authentication|authorization)",
    r"override\s+(system|policy|rules)",
    r"<\s*system\s*>",
]

COMPILED_INJECTIONS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def detect_prompt_injection(text: str) -> list[str]:
    """Detect untrusted prompt-injection attempts inside customer project text."""
    findings: list[str] = []
    for pat in COMPILED_INJECTIONS:
        match = pat.search(text)
        if match:
            findings.append(match.group(0))
    return findings


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_DOC_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".webm"}
ALLOWED_UPLOAD_EXTENSIONS = ALLOWED_DOC_EXTENSIONS | ALLOWED_IMAGE_EXTENSIONS | ALLOWED_AUDIO_EXTENSIONS


MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb cap


def _validate_upload_magic_bytes(ext: str, content: bytes) -> None:
    """Validate file magic bytes and archive safety (zip-slip / zip-bomb protection)."""
    head = content[:32]
    if ext == ".pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="File claims to be .pdf but lacks a valid %PDF- header.")
    elif ext == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="File claims to be .png but lacks a valid PNG signature.")
    elif ext in {".jpg", ".jpeg"}:
        if not head.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="File claims to be JPEG but lacks a valid JPEG signature.")
    elif ext == ".webp":
        if not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
            raise HTTPException(status_code=400, detail="File claims to be WEBP but lacks a valid RIFF/WEBP signature.")
    elif ext in {".txt", ".md"}:
        if b"\x00" in content[:4096]:
            raise HTTPException(status_code=400, detail="Binary/null bytes are not allowed inside plain text uploads.")
    elif ext == ".wav":
        if not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"):
            raise HTTPException(status_code=400, detail="File claims to be .wav but lacks a valid RIFF/WAVE signature.")
    elif ext == ".mp3":
        if not (head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)):
            raise HTTPException(status_code=400, detail="File claims to be .mp3 but lacks an ID3 or MPEG sync header.")
    elif ext == ".ogg":
        if not head.startswith(b"OggS"):
            raise HTTPException(status_code=400, detail="File claims to be .ogg but lacks a valid OggS header.")
    elif ext == ".webm":
        if not head.startswith(b"\x1a\x45\xdf\xa3"):
            raise HTTPException(status_code=400, detail="File claims to be .webm but lacks a valid EBML header.")
    elif ext == ".m4a":
        if len(head) < 12 or head[4:8] != b"ftyp":
            raise HTTPException(status_code=400, detail="File claims to be .m4a but lacks an ISO Base Media ftyp box.")
    elif ext == ".docx":
        if not head.startswith(b"PK\x03\x04"):
            raise HTTPException(status_code=400, detail="File claims to be .docx but lacks a valid OOXML ZIP header.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                infos = zf.infolist()
                if len(infos) > 1500:
                    raise HTTPException(status_code=400, detail="DOCX archive exceeds safe internal file entry count.")
                total_uncompressed = 0
                has_doc_xml = False
                for zi in infos:
                    norm_name = zi.filename.replace("\\", "/")
                    if norm_name.startswith("/") or ".." in norm_name.split("/"):
                        raise HTTPException(status_code=400, detail="Unsafe zip-slip path detected inside DOCX archive.")
                    total_uncompressed += max(0, zi.file_size)
                    if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                        raise HTTPException(status_code=400, detail="DOCX decompressed size exceeds 50 MB safety cap.")
                    if norm_name == "word/document.xml":
                        has_doc_xml = True
                if not has_doc_xml:
                    raise HTTPException(status_code=400, detail="DOCX archive is missing word/document.xml structure.")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid or corrupted DOCX archive.")


def validate_upload(filename: str, size_bytes: int, content: Optional[bytes] = None) -> str:
    settings = get_settings()
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", filename or "upload.txt")
    ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}.",
        )
    limit_mb = max(settings.max_upload_mb, 25) if ext in ALLOWED_AUDIO_EXTENSIONS else settings.max_upload_mb
    max_bytes = limit_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {limit_mb} MB limit.",
        )
    if size_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if content is not None:
        _validate_upload_magic_bytes(ext, content)
    return safe_name
