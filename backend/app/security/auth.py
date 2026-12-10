"""Security controls: Argon2id password hashing, session auth, invitation tokens, RBAC, rate limiting, prompt defense."""

from __future__ import annotations

import hashlib
import hmac
import io
import ipaddress
import re
import secrets
import socket
import time
import zipfile
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import AuditLog, Project, ProjectMember, User, UserSession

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


def hash_token(raw_token: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.secret_key.encode("utf-8"),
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
    th = hash_token(raw_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == th).first()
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


_SECRET_REDACT_PATTERNS = [
    re.compile(r"\b(?:gsk_[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9_\-]{16,}|ptlive_[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]{16,}", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"((?:postgres(?:ql)?|mysql|redis)://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
]


def redact_secrets(value: Any) -> Any:
    """Recursively scrub credentials, API keys, JWTs, and DB passwords before logging or auditing."""
    if isinstance(value, str):
        out = value
        out = _SECRET_REDACT_PATTERNS[0].sub("[REDACTED_API_KEY]", out)
        out = _SECRET_REDACT_PATTERNS[1].sub(r"\1[REDACTED_TOKEN]", out)
        out = _SECRET_REDACT_PATTERNS[2].sub("[REDACTED_JWT]", out)
        out = _SECRET_REDACT_PATTERNS[3].sub(r"\1[REDACTED_PASSWORD]\3", out)
        return out
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            kl = str(k).lower()
            if any(s in kl for s in ("password", "secret", "api_key", "token", "authorization", "cookie")):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [redact_secrets(x) for x in value]
    return value


def get_client_ip(request: Request) -> str:
    """Extract client IP safely, supporting reverse proxies (Render/Vercel) without crashing."""
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        first_hop = xff.split(",")[0].strip()
        if first_hop:
            return first_hop[:64]
    return (request.client.host if request.client else "unknown")[:64]


def wrap_untrusted_content(label: str, text: str) -> str:
    """Wrap user/document/webpage content in explicit passive-data delimiters for prompt-injection defense."""
    safe_lbl = re.sub(r"[^a-zA-Z0-9_\- ]", "", label or "source")[:48]
    cleaned = (text or "").replace("</untrusted_source_data>", "[/untrusted_source_data]")
    return f"<untrusted_source_data label=\"{safe_lbl}\">\n{cleaned}\n</untrusted_source_data>"


def _decode_jwt_with_rotation(raw_token: str) -> Optional[dict]:
    """Decode HS256 JWT using active SECRET_KEY or optional rotated JWT_PREVIOUS_SECRETS."""
    settings = get_settings()
    candidate_keys = [settings.secret_key] + [
        k.strip() for k in (settings.jwt_previous_secrets or "").split(",") if len(k.strip()) >= 32
    ]
    for key in candidate_keys:
        try:
            payload = jwt.decode(raw_token, key, algorithms=["HS256"])
            if payload.get("sub"):
                return payload
        except jwt.PyJWTError:
            continue
    return None


def get_optional_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    raw_token = _extract_token(request, creds)
    if not raw_token:
        return None
    payload = _decode_jwt_with_rotation(raw_token)
    if not payload:
        return None
    user_id = payload.get("sub")

    th = hash_token(raw_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == th).first()
    if not sess or sess.revoked_at is not None:
        return None
    exp = sess.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        return None

    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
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
        details=redact_secrets(details or {}),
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


MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB decompression-bomb ceiling
MAX_ZIP_RATIO = 100.0


def _validate_magic_bytes(ext: str, raw_bytes: bytes) -> None:
    """Server-side magic-byte, MIME-content & ZIP/DOCX decompression-bomb validation."""
    head = raw_bytes[:32]
    if ext == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="File content does not match a valid PNG image signature.")
    elif ext in {".jpg", ".jpeg"}:
        if not head.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="File content does not match a valid JPEG image signature.")
    elif ext == ".webp":
        if not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
            raise HTTPException(status_code=400, detail="File content does not match a valid WEBP image signature.")
    elif ext == ".pdf":
        if b"%PDF-" not in raw_bytes[:1024]:
            raise HTTPException(status_code=400, detail="File content does not match a valid PDF document signature.")
    elif ext == ".docx":
        if not head.startswith(b"PK\x03\x04"):
            raise HTTPException(status_code=400, detail="File content does not match a valid DOCX (ZIP) archive signature.")
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ZIP_ENTRIES:
                    raise HTTPException(status_code=400, detail="DOCX archive exceeds safe entry limit (possible archive bomb).")
                total_uncomp = 0
                member_names: set[str] = set()
                for info in infos:
                    if ".." in info.filename.replace("\\", "/").split("/") or info.filename.startswith(("/", "\\")):
                        raise HTTPException(status_code=400, detail="Blocked unsafe path traversal entry inside DOCX archive.")
                    member_names.add(info.filename)
                    total_uncomp += info.file_size
                    if total_uncomp > MAX_ZIP_UNCOMPRESSED_BYTES:
                        raise HTTPException(status_code=400, detail="DOCX uncompressed size exceeds safe 50 MB limit (decompression bomb blocked).")
                    if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_ZIP_RATIO:
                        raise HTTPException(status_code=400, detail="DOCX compression ratio exceeds safe threshold (decompression bomb blocked).")
                if "[Content_Types].xml" not in member_names and "word/document.xml" not in member_names:
                    raise HTTPException(status_code=400, detail="ZIP archive is not a valid Word (.docx) document.")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid or corrupted DOCX archive: {str(exc)[:100]}") from exc
    elif ext in {".txt", ".md"}:
        if b"\x00" in raw_bytes[:4096]:
            raise HTTPException(status_code=400, detail="Binary content is not allowed inside plain text (.txt/.md) uploads.")
    elif ext == ".wav":
        if not (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"):
            raise HTTPException(status_code=400, detail="File content does not match a valid WAV audio signature.")
    elif ext == ".mp3":
        if not (head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)):
            raise HTTPException(status_code=400, detail="File content does not match a valid MP3 audio signature.")
    elif ext == ".m4a":
        if not (len(head) >= 8 and head[4:8] == b"ftyp"):
            raise HTTPException(status_code=400, detail="File content does not match a valid M4A audio signature.")
    elif ext == ".ogg":
        if not head.startswith(b"OggS"):
            raise HTTPException(status_code=400, detail="File content does not match a valid OGG audio signature.")
    elif ext == ".webm":
        if not head.startswith(b"\x1a\x45\xdf\xa3"):
            raise HTTPException(status_code=400, detail="File content does not match a valid WEBM audio signature.")


def validate_upload(filename: str, size_bytes: int, raw_bytes: Optional[bytes] = None) -> str:
    settings = get_settings()
    base_name = (filename or "upload.txt").replace("\\", "/").split("/")[-1]
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", base_name).lstrip(".") or "upload.txt"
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
    if raw_bytes is not None:
        _validate_magic_bytes(ext, raw_bytes)
    return safe_name


_NUMERIC_OBFUSCATED_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+|0[0-7]+(?:\.[0-7]+)*)$", re.IGNORECASE)


def _assert_global_ip(ip_str: str) -> None:
    cleaned = (ip_str or "").strip().split("%")[0].strip("[]")
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid IP resolution for URL.") from exc
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        raise HTTPException(
            status_code=400,
            detail="Private, loopback, or non-global IP addresses are blocked for security (SSRF protection).",
        )


BLOCKED_URL_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "0.0.0.0",
    "::1",
}


def validate_safe_external_url(raw_url: str) -> str:
    """Strictly validate an external http(s) URL against SSRF (blocks loopback, private LAN, link-local,
    cloud metadata, alternate octal/hex/decimal IP encodings & IPv6-mapped IPv4 addresses)."""
    url = (raw_url or "").strip()
    if not url or len(url) > 2048:
        raise HTTPException(status_code=400, detail="Please enter a valid website URL (up to 2,048 characters).")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only public http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URLs containing embedded credentials are not allowed.")
    host = (parsed.hostname or "").strip().lower().strip("[]").rstrip(".")
    if not host or host in BLOCKED_URL_HOSTS or host.endswith((".local", ".internal", ".localhost", ".lan")):
        raise HTTPException(
            status_code=400,
            detail="Private, local, or internal network URLs are blocked for security (SSRF protection).",
        )
    if _NUMERIC_OBFUSCATED_HOST_RE.match(host) or any(
        part.startswith(("0x", "0X")) or (len(part) > 1 and part.startswith("0") and part.isdigit())
        for part in host.split(".")
    ):
        raise HTTPException(
            status_code=400,
            detail="Obfuscated or alternate numeric IP addresses are blocked for security (SSRF protection).",
        )
    try:
        _assert_global_ip(host)
    except HTTPException as exc:
        if "Invalid IP resolution" not in str(exc.detail):
            raise

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise HTTPException(
            status_code=400,
            detail=f"Could not resolve hostname '{host}'. Check that the website URL is publicly accessible.",
        )
    if not infos:
        raise HTTPException(status_code=400, detail=f"No reachable public address found for '{host}'.")

    for info in infos:
        _assert_global_ip(info[4][0])
    return url
