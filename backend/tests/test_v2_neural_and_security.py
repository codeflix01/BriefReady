"""V2 Upgrade Tests: Pretrained BGE Embeddings, BM25+RRF Hybrid RAG, DeBERTa NLI, RapidOCR, OTP Verification."""

from __future__ import annotations

import asyncio
import io

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.ai.agents.document_agent import extract_document
from app.ai.agents.evidencetrace_agent import verify_single_requirement
from app.ai.models.neural_models import EMBEDDING_DIM, embedding_engine, nli_engine
from app.ai.orchestrator import orchestrator
from app.ai.retrieval.rag_engine import cosine_sim, retrieve_domain_knowledge
from app.database import SessionLocal, init_db
from app.main import app
from app.models.entities import Invitation
from app.schemas.contracts import RequirementOut
from app.security.auth import hash_token

init_db()
client = TestClient(app)


def test_pretrained_neural_embeddings_semantic_similarity():
    assert embedding_engine.is_neural is True
    assert "bge-small-en-v1.5" in embedding_engine.model_name.lower()
    vecs = embedding_engine.embed_batch(
        [
            "Customers should be able to reserve tables online at our cafe",
            "Restaurant table booking functionality for guests",
            "Edit 10 vertical TikTok videos with color grading",
        ]
    )
    assert len(vecs) == 3
    assert all(len(v) == EMBEDDING_DIM == 384 for v in vecs)
    sim_related = cosine_sim(vecs[0], vecs[1])
    sim_unrelated = cosine_sim(vecs[0], vecs[2])
    assert sim_related > 0.72
    assert sim_related > sim_unrelated + 0.25


def test_hybrid_bm25_neural_rrf_domain_retrieval():
    hits = retrieve_domain_knowledge("Cafe website where guests can book tables and view menu", "website_development", top_k=5)
    assert len(hits) >= 3
    assert all("bm25_score" in h and "semantic_score" in h for h in hits)
    assert any("reservation" in h["title"].lower() or "booking" in h["title"].lower() for h in hits)


def test_pretrained_neural_nli_blocks_negation_and_school_hallucination():
    assert nli_engine.is_neural is True
    assert "deberta" in nli_engine.model_name.lower()

    # Case 1: Negated online payment MUST be contradicted & rejected
    orig_cafe = "Customers can reserve tables, but online payment is not required."
    bad_pay = RequirementOut(
        id="REQ-N1",
        title="Online payment",
        description="Online payment is needed.",
        requirement_type="functional",
        status="confirmed",
        source_quote="online payment",
    )
    v_pay = verify_single_requirement(bad_pay, orig_cafe, use_neural_nli=True)
    assert v_pay.semantic_support == "contradicted"
    assert v_pay.status == "rejected"

    # Case 2: Unstated school examination portal MUST NOT enter confirmed deliverables
    orig_school = "We need a website for our school."
    hallucinated_exam = RequirementOut(
        id="REQ-N2",
        title="Examination portal",
        description="Students can take exams online.",
        requirement_type="functional",
        status="confirmed",
        source_quote="website for our school",
    )
    v_exam = verify_single_requirement(hallucinated_exam, orig_school, use_neural_nli=True)
    assert v_exam.status != "confirmed"
    assert v_exam.requires_human_review is True


def test_real_rapidocr_on_png_and_scanned_pdf():
    # Create crisp high-contrast PNG screenshot
    img = Image.new("RGB", (620, 140), "white")
    draw = ImageDraw.Draw(img)
    draw.text((24, 50), "Cafe Website Budget USD 2500", fill="black")
    png_buf = io.BytesIO()
    img.save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    res_img = extract_document("client_mockup.png", png_bytes)
    assert res_img.extraction_status in {"ocr_verified", "partial_ocr"}
    assert res_img.ocr_confidence is not None and res_img.ocr_confidence > 0.5
    assert "cafe" in res_img.content_text.lower()

    # Embed PNG into an image-only scanned PDF (zero text layer!) and verify PyMuPDF -> RapidOCR extracts it
    pdf = pymupdf.open()
    page = pdf.new_page(width=620, height=200)
    page.insert_image(pymupdf.Rect(0, 20, 620, 160), stream=png_bytes)
    scanned_pdf_bytes = pdf.tobytes()
    pdf.close()

    res_pdf = extract_document("scanned_brief.pdf", scanned_pdf_bytes)
    assert res_pdf.extraction_status in {"ocr_verified", "partial_ocr"}
    assert "cafe" in res_pdf.content_text.lower()


def test_v2_orchestrator_exposes_neural_metadata_and_processing_mode():
    res = asyncio.run(
        orchestrator.run_analysis(
            "We need a website for our school. It should look modern and launch ASAP.",
            allow_llm=False,
        )
    )
    assert res.metadata.processing_mode == "deterministic_fallback"
    assert res.metadata.embedding_is_neural is True
    assert res.metadata.nli_is_neural is True
    # Must NEVER auto-confirm student login, attendance, fee payments, exam portal
    conf_blob = " ".join(r.title.lower() for r in res.confirmed_requirements)
    for forbidden in ["student login", "attendance", "fee", "exam"]:
        assert forbidden not in conf_blob


def test_invitation_otp_challenge_and_ready_endpoints():
    r_ready = client.get("/api/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["neural_models"]["embedding_is_neural"] is True
    assert body["neural_models"]["nli_is_neural"] is True
    assert "adaption_ai" in body

    r_reg = client.post(
        "/api/auth/register",
        json={"email": "otp_freelancer@test.com", "full_name": "OTP Freelancer", "password": "Password123!", "role": "freelancer"},
    )
    assert r_reg.status_code == 201
    tok = r_reg.json()["access_token"]

    r_proj = client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "title": "School Website",
            "customer_name": "Principal Rao",
            "customer_email": "rao@schooltest.com",
            "category": "website_development",
            "initial_request": "We need a website for our school.",
            "analyse_immediately": False,
        },
    )
    pid = r_proj.json()["project"]["id"]
    r_inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers={"Authorization": f"Bearer {tok}"},
        json={"recipient_email": "rao@schooltest.com"},
    )
    raw_token = r_inv.json()["token"]
    inv_id = r_inv.json()["id"]

    # Request OTP -> hashes OTP in DB, reports smtp_not_configured honestly
    r_otp = client.post(f"/api/invitations/{raw_token}/request-otp", json={"email": "rao@schooltest.com"})
    assert r_otp.status_code == 200
    assert r_otp.json()["email_delivery_mode"] == "smtp_not_configured"

    # Set a known OTP hash directly in DB to verify valid vs invalid OTP check
    db = SessionLocal()
    inv_row = db.query(Invitation).filter(Invitation.id == inv_id).first()
    assert inv_row.otp_hash is not None
    inv_row.otp_hash = hash_token(f"{inv_id}:rao@schooltest.com:654321")
    db.commit()
    db.close()

    # Wrong OTP fails 401
    r_bad = client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": "rao@schooltest.com", "full_name": "Principal Rao", "password": "Password123!", "otp_code": "111111"},
    )
    assert r_bad.status_code == 401

    # Correct OTP succeeds with email_ownership_verified = True
    r_ok = client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": "rao@schooltest.com", "full_name": "Principal Rao", "password": "Password123!", "otp_code": "654321"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["email_ownership_verified"] is True
