"""Document intelligence, RAG cross-project isolation, session expiry, and edge-case tests."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import docx
import pymupdf
from fastapi.testclient import TestClient

from app.ai.agents.document_agent import extract_document
from app.ai.retrieval.rag_engine import index_project_record, retrieve_project_memory
from app.database import SessionLocal, init_db
from app.main import app
from app.models.entities import Project, User, UserSession
from app.security.auth import hash_password, hash_token

init_db()
client = TestClient(app)


def test_pdf_docx_txt_and_empty_document_extraction():
    # TXT
    r_txt = extract_document("notes.txt", b"Need a 5-page portfolio website by July 2026.")
    assert r_txt.extraction_status == "ok"
    assert "portfolio website" in r_txt.content_text

    # Empty file
    r_empty = extract_document("empty.txt", b"")
    assert r_empty.extraction_status == "error"

    # Unsupported extension
    r_bad = extract_document("archive.exe", b"MZ...")
    assert r_bad.extraction_status == "error"

    # DOCX
    doc = docx.Document()
    doc.add_paragraph("Mobile app for iOS and Android with push notifications.")
    buf = io.BytesIO()
    doc.save(buf)
    r_docx = extract_document("scope.docx", buf.getvalue())
    assert r_docx.extraction_status == "ok"
    assert "iOS and Android" in r_docx.content_text

    # PDF via PyMuPDF
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Cafe website with digital menu and table reservations.")
    pdf_bytes = pdf.tobytes()
    pdf.close()
    r_pdf = extract_document("brief.pdf", pdf_bytes)
    assert r_pdf.extraction_status == "ok"
    assert r_pdf.page_count == 1
    assert "table reservations" in r_pdf.content_text

    # Image does NOT invent text
    r_img = extract_document("mockup.png", b"\x89PNG\r\n\x1a\nfake")
    assert r_img.extraction_status == "partial_ocr"
    assert len(r_img.warnings) >= 1


def test_rag_zero_cross_project_leakage_and_visibility_isolation():
    db = SessionLocal()
    u = User(email="rag_iso@test.com", full_name="RAG Tester", password_hash=hash_password("Password123!"), role="freelancer")
    db.add(u)
    db.flush()
    p1 = Project(owner_id=u.id, title="Project Alpha", category="website_development", customer_name="Alpha")
    p2 = Project(owner_id=u.id, title="Project Beta", category="website_development", customer_name="Beta")
    db.add_all([p1, p2])
    db.flush()

    index_project_record(db, p1.id, "source_chunk", "c1", "Alpha secret pricing is $99,000 for custom ERP", visibility="shared")
    index_project_record(db, p1.id, "comment", "c2", "Private freelancer margin note: 45% markup", visibility="freelancer_only")
    index_project_record(db, p2.id, "source_chunk", "c3", "Beta cafe menu and table booking", visibility="shared")
    db.commit()

    # Querying Project Beta MUST NEVER return Project Alpha content
    beta_hits = retrieve_project_memory(db, p2.id, "Alpha secret pricing ERP markup", viewer_role="freelancer", top_k=10)
    assert all(h["project_id"] == p2.id for h in beta_hits)
    assert all("99,000" not in h["content"] for h in beta_hits)

    # Customer viewing Project Alpha MUST NEVER see freelancer_only private notes
    alpha_cust_hits = retrieve_project_memory(db, p1.id, "margin markup pricing", viewer_role="customer", top_k=10)
    assert all(h["visibility"] == "shared" for h in alpha_cust_hits)
    assert all("45% markup" not in h["content"] for h in alpha_cust_hits)
    db.close()


def test_expired_session_rejected():
    r = client.post(
        "/api/auth/register",
        json={"email": "expiry_user@test.com", "full_name": "Expiry Tester", "password": "Password123!", "role": "freelancer"},
    )
    assert r.status_code == 201
    token = r.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    # Expire session in DB
    db = SessionLocal()
    sess = db.query(UserSession).filter(UserSession.token_hash == hash_token(token)).first()
    sess.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    db.close()

    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_health_ready_and_long_request_limit():
    assert client.get("/api/health").status_code == 200
    r_ready = client.get("/api/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["database"] == "connected"

    # Over-length request rejected with 422 (Pydantic max_length=25000)
    r_long = client.post("/api/analyse", json={"request_text": "x" * 26000})
    assert r_long.status_code in {413, 422}
