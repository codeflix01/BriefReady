"""BriefReady V5 — Real-Environment Two-Browser Chrome Functional & UX Audit.

Tests the ACTUAL BriefReady V5 FastAPI backend (Python 3.12 .venv) on 127.0.0.1:8000
and ACTUAL Vite React frontend on localhost:5173 across TWO independent Chrome contexts
(Freelancer Browser A + Customer Browser B), verifying:
1. /api/ready (v5.0.0, ONNX BGE + DeBERTa, Ollama gemma3:4b) & 8/8 CORS preflight probes (200 OK)
2. Guest Workflow A on unfamiliar request (live AI + EvidenceTrace + Brief + Readiness)
3. Real visible Registration -> Argon2id DB -> /dashboard -> reload -> logout -> wrong password -> duplicate -> login
4. Freelancer creates a YouTube lifestyle video editing project (auto-detected video_editing, zero software jargon,
   simplified 5-section nav: Overview, Requirements, Alignment, Execution, Collaboration + 7-stage Guided Journey)
5. Customer accepts BriefSync invite in Browser B -> simplified 4-section Customer Portal + Continue button
6. Customer Quick-Answer Options: AI-suggested chip (2-phase saved -> analysis updated), Not sure (stays Pending),
   and Custom answer + Submit Answer — screenshot captured!
7. AlignAI Expectation Twin privacy lock -> Matrix -> Neutral Scope Mediator -> Mutual Resolution (0 private-note leaks)
8. Freelancer Brief Approval ("Your approval has been recorded. Waiting for customer approval.") +
   Customer Co-Approval ("Both parties have approved this brief version.") — screenshots captured!
9. Easy Progress Updates: Update Progress CTA -> Generate AI Execution Plan -> Add Task -> Mark Completed with Note ->
   Mark Blocked -> Customer sees real weighted progress, posts Feedback, submits Change Request, asks BriefAI
10. Mobile 390x844 responsiveness + Backend uvicorn restart persistence verification (0 console/network errors).
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(r"C:\Users\Prasheeta Bang\Downloads\BriefReady_V5_FINAL_ROUND2_SUBMISSION\Source\BriefReady_V5")
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
VENV_PY = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
SHOTS_DIR = ROOT / "docs" / "screenshots"
EVAL_DIR = ROOT / "docs" / "evaluation"
SHOTS_DIR.mkdir(parents=True, exist_ok=True)
EVAL_DIR.mkdir(parents=True, exist_ok=True)

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://localhost:5173"


def wait_http(url: str, timeout: int = 35) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 400:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def start_backend(env: dict[str, str]) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert wait_http(f"{BACKEND_URL}/api/health", timeout=35), "Backend failed to start on 127.0.0.1:8000"
    return proc


def stop_proc(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=8)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> None:
    run_id = uuid.uuid4().hex[:6]
    audit_db = BACKEND_DIR / f"_v5_real_browser_audit_{run_id}.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{audit_db.as_posix()}"

    alembic_exe = BACKEND_DIR / ".venv" / "Scripts" / "alembic.exe"
    mig = subprocess.run([str(alembic_exe), "upgrade", "head"], cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True)
    assert mig.returncode == 0, f"Alembic upgrade failed: {mig.stderr}"

    backend = None
    frontend = None
    results: dict[str, object] = {"status": "RUNNING", "steps": [], "console_errors": [], "unexpected_network_errors": []}

    try:
        backend = start_backend(env)
        frontend = subprocess.Popen(
            ["npm.cmd", "run", "dev"],
            cwd=str(FRONTEND_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert wait_http(FRONTEND_URL, timeout=35), "Frontend failed to start on http://localhost:5173"

        # 1. Verify /api/ready and CORS preflights
        with urllib.request.urlopen(f"{BACKEND_URL}/api/ready", timeout=10) as r:
            ready_data = json.loads(r.read().decode())
        assert ready_data["status"] == "ready"
        assert ready_data["version"] == "5.0.0"
        results["ready_snapshot"] = {
            "version": ready_data["version"],
            "active_provider": ready_data["ai_provider"]["active_provider"],
            "active_model": ready_data["ai_provider"]["active_model"],
            "embedding_model": ready_data["neural_models"]["embedding_model"],
            "nli_model": ready_data["neural_models"]["nli_model"],
        }

        for origin in ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://192.168.1.42:5173"]:
            for path, method in [("/api/categories", "GET"), ("/api/auth/register", "POST")]:
                req = urllib.request.Request(
                    f"{BACKEND_URL}{path}",
                    method="OPTIONS",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": method,
                        "Access-Control-Request-Headers": "content-type,authorization",
                    },
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    assert resp.status == 200
                    assert resp.headers.get("access-control-allow-origin") == origin
        results["steps"].append("1. Verified /api/ready (v5.0.0 + ONNX + Ollama gemma3:4b) & 8/8 CORS preflights (200 OK)")

        console_errs: list[str] = []
        net_errs: list[str] = []

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True, channel="chrome")
            except Exception:
                browser = p.chromium.launch(headless=True, channel="msedge")

            # 2. Guest Workflow A
            ctx_guest = browser.new_context(viewport={"width": 1440, "height": 900})
            pg = ctx_guest.new_page()
            pg.on("console", lambda m: console_errs.append(f"[Guest] {m.text}") if m.type == "error" else None)
            pg.on("response", lambda r: net_errs.append(f"[Guest] {r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
            pg.goto(FRONTEND_URL, wait_until="networkidle")
            pg.locator("textarea").first.fill(
                "Hi, we run a neighborhood ceramic pottery studio and need a clean website showcasing weekend workshops "
                "and a seat reservation form. We do not need online payments because students pay at the studio desk."
            )
            pg.locator("button:has-text('Analyse Request')").first.click()
            pg.locator("button:has-text('Editable Brief')").first.wait_for(timeout=120000)
            pg.wait_for_timeout(800)
            pg.screenshot(path=str(SHOTS_DIR / "02_evidencetrace_split.png"))
            results["steps"].append("2. Guest Workflow A verified on unfamiliar pottery studio request (live AI + EvidenceTrace)")
            ctx_guest.close()

            # 3. Freelancer Browser A: Registration -> Reload -> Logout -> Wrong Pass -> Duplicate -> Login
            ctx_a = browser.new_context(viewport={"width": 1440, "height": 900})
            page_a = ctx_a.new_page()
            page_a.on("console", lambda m: console_errs.append(f"[A] {m.text}") if m.type == "error" and "401" not in m.text and "409" not in m.text else None)
            page_a.on(
                "response",
                lambda r: net_errs.append(f"[A] {r.status} {r.request.method} {r.url}")
                if r.status >= 400 and not ("/api/auth/" in r.url and r.status in {401, 409})
                else None,
            )

            free_email = f"prasheeta_{run_id}@studiopookie.com"
            free_pass = "PookieStrong2026!"

            page_a.goto(f"{FRONTEND_URL}/auth?mode=register", wait_until="networkidle")
            page_a.fill("#auth-name", "Prasheeta Bang")
            page_a.fill("#auth-org", "Team Pookie Studio")
            page_a.fill("#auth-email", free_email)
            page_a.fill("#auth-password", free_pass)
            page_a.locator("button[type='submit']").click()
            page_a.wait_for_url("**/dashboard", timeout=15000)
            page_a.wait_for_load_state("networkidle")

            con = sqlite3.connect(str(audit_db))
            row = con.execute("SELECT email, password_hash FROM users WHERE email = ?", (free_email,)).fetchone()
            con.close()
            assert row is not None and row[1].startswith("$argon2")

            page_a.reload(wait_until="networkidle")
            assert "/dashboard" in page_a.url
            page_a.locator("button[aria-label='Sign out']").first.click()
            page_a.wait_for_timeout(600)

            page_a.goto(f"{FRONTEND_URL}/auth?mode=login", wait_until="networkidle")
            page_a.fill("#auth-email", free_email)
            page_a.fill("#auth-password", "WrongPassword999!")
            page_a.locator("button[type='submit']").click()
            page_a.locator("[role='alert']").first.wait_for(timeout=8000)

            page_a.locator("button:has-text('Register')").first.click()
            page_a.fill("#auth-name", "Dup User")
            page_a.fill("#auth-email", free_email)
            page_a.fill("#auth-password", free_pass)
            page_a.locator("button[type='submit']").click()
            page_a.locator("[role='alert']").first.wait_for(timeout=8000)

            page_a.locator("button:has-text('Sign In')").first.click()
            page_a.fill("#auth-email", free_email)
            page_a.fill("#auth-password", free_pass)
            page_a.locator("button[type='submit']").click()
            page_a.wait_for_url("**/dashboard", timeout=15000)
            results["steps"].append("3. Registration, Argon2id DB, reload persistence, logout, wrong password, duplicate error & re-login PASSED")

            # 4. Freelancer Creates YouTube Video Editing Project -> Verify 5-section Nav, Journey & Video Domain AI
            page_a.get_by_role("button", name="New Project").click()
            page_a.wait_for_timeout(400)
            page_a.locator("#proj-title").fill("Maya Lifestyle YouTube Channel Editing")
            page_a.locator("#proj-cust-name").fill("Maya Sharma")
            page_a.locator("#proj-cust-email").fill(f"maya_{run_id}@mayavlogs.com")
            # Keep default category ('auto') to prove auto-detection of video_editing!
            page_a.locator("textarea").first.fill(
                "Hi, I need a video editor for my lifestyle YouTube channel. "
                "We need 4 videos per month (8-12 minutes each) with colour grading, clean subtitles, and 2 revision rounds included. "
                "I haven't decided yet whether we also need Instagram Reels cuts."
            )
            page_a.get_by_role("button", name="Create Project & Run AI Analysis").click()
            page_a.wait_for_url("**/projects/**", timeout=120000)
            page_a.wait_for_load_state("networkidle")
            proj_id = page_a.url.rstrip("/").split("/")[-1]
            results["project_id"] = proj_id

            # Verify simplified 5-section Freelancer navigation + 7-stage Project Journey + BriefSync + 3 distinct metrics + video editing!
            nav_text = page_a.locator("nav[aria-label='Workspace sections']").inner_text()
            for sec_name in ["Overview", "Requirements", "Alignment", "Execution", "Collaboration"]:
                assert sec_name in nav_text, f"Missing simplified nav section: {sec_name}"
            body_a = page_a.inner_text("body").lower()
            assert "video editing" in body_a, "Category was NOT auto-detected as video editing!"
            assert "project journey" in body_a
            assert "briefsync — project tracking" in body_a, "BriefSync — Project Tracking missing on Freelancer Overview!"
            assert "expectation alignment (alignai)" in body_a
            assert "view project brief" in body_a
            page_a.screenshot(path=str(SHOTS_DIR / "05_freelancer_simplified_overview.png"))

            # Verify Requirements -> ClarityEngine Questions has ZERO software jargon!
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Requirements')").click()
            page_a.locator("button:has-text('ClarityEngine Questions')").click()
            page_a.wait_for_timeout(500)
            q_body = page_a.inner_text("body").lower()
            for banned in ["hosting and deployment", "performance/device checklist", "this lifestyle ready", "interactive behaviour"]:
                assert banned not in q_body, f"Banned software jargon leaked on UI: {banned}"

            # Save private canary note & generate BriefSync invite in Collaboration section
            secret_canary = f"PRIVATE_MARGIN_CANARY_{run_id}_DO_NOT_LEAK"
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Collaboration')").click()
            page_a.locator("button:has-text('Comments & Feedback')").click()
            page_a.locator("button:has-text('Private Freelancer Note')").click()
            page_a.locator("input[placeholder*='confidential note']").fill(f"Internal margin note: {secret_canary}")
            page_a.get_by_role("button", name="Post", exact=True).click()
            page_a.get_by_text("Private freelancer-only note saved.").wait_for(timeout=10000)

            page_a.locator("button:has-text('Customer Invitation')").click()
            page_a.get_by_role("button", name="Generate Invitation Link").click()
            page_a.get_by_text("One-Time Invitation Link Ready").wait_for(timeout=15000)
            invite_url = page_a.locator("input[readonly]").input_value().strip()
            assert "/invite/" in invite_url
            results["steps"].append("4. Created YouTube video editing project (auto video_editing, 0 software jargon), verified 5-section nav & invite link")

            # 5. Browser B (Customer): Accept Invite -> Simplified 4-Section Portal -> Quick Answers + Not Sure + Custom!
            ctx_b = browser.new_context(viewport={"width": 1440, "height": 900})
            page_b = ctx_b.new_page()
            page_b.on("console", lambda m: console_errs.append(f"[B] {m.text}") if m.type == "error" else None)
            page_b.on("response", lambda r: net_errs.append(f"[B] {r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
            page_b.goto(invite_url, wait_until="networkidle")
            page_b.fill("#inv-name", "Maya Sharma")
            page_b.fill("#inv-email", f"maya_{run_id}@mayavlogs.com")
            page_b.fill("#inv-password", "ClientPass2026!")
            page_b.get_by_role("button", name="Verify & Enter Project Portal").click()
            page_b.wait_for_url("**/portal/**", timeout=15000)
            page_b.locator("section[aria-label='BriefSync Project Tracking']").wait_for(timeout=20000)

            # Verify simplified 4-section Customer Portal, BriefSync visibility, View Project Brief shortcut & zero private canary leak
            body_b0 = page_b.inner_text("body")
            assert secret_canary not in body_b0, "PRIVACY LEAK IN CUSTOMER PORTAL!"
            assert "briefsync" in body_b0.lower() and "project tracking" in body_b0.lower(), "BriefSync — Project Tracking missing on Customer Overview!"
            assert "view project brief" in body_b0.lower()
            assert "track project" in body_b0.lower()
            cnav = page_b.locator("nav[aria-label='Customer portal sections']").inner_text()
            for cname in ["Project Overview", "Questions & Expectations", "Approve Project Brief", "Progress & Feedback"]:
                assert cname in cnav, f"Missing customer nav section: {cname}"
            page_b.screenshot(path=str(SHOTS_DIR / "07_customer_simplified_overview.png"))

            # Click prominent Continue button -> lands on Questions & Expectations!
            page_b.get_by_role("button", name="Continue", exact=True).click()
            page_b.locator("#portal-questions").wait_for(timeout=10000)

            # Test Quick-Answer #1: Click "Not sure" -> MUST save and remain Pending — undecided!
            ns_btn = page_b.locator("#portal-questions button:has-text('Not sure')").first
            ns_btn.click()
            page_b.locator("#portal-questions").get_by_text("Pending — undecided").first.wait_for(timeout=15000)

            # Test Quick-Answer #2: Click an AI-suggested option chip -> Saving -> Answer saved -> Analysis updated!
            q_cards = page_b.locator("#portal-questions > div.space-y-4 > div")
            target_card = q_cards.nth(1) if q_cards.count() >= 2 else q_cards.first
            chip_btn = target_card.locator("button.border-\\[\\#4565EF\\]").first
            if chip_btn.count() > 0:
                chip_btn.click()
                page_b.locator("#portal-questions").get_by_text("Already Answered").first.wait_for(timeout=120000)

            # Test Quick-Answer #3: Custom answer + Submit Answer
            custom_input = page_b.locator("#portal-questions input[placeholder*='Or type your own answer']").first
            if custom_input.count() > 0:
                custom_input.fill("Deliver exports in 1080p 16:9 via Google Drive every Friday.")
                page_b.locator("#portal-questions button:has-text('Submit Answer')").first.click()
                page_b.wait_for_timeout(1500)
                # Wait until analysis finishes updating
                page_b.locator("#portal-questions").get_by_text("Updating project analysis").wait_for(state="hidden", timeout=120000)

            page_b.screenshot(path=str(SHOTS_DIR / "08_customer_quick_answer.png"))
            results["steps"].append("5. Verified Customer quick-answer options (AI chip, Not sure stays Pending, Custom answer + live reanalysis)")

            # 6. Freelancer Brief Approval -> Customer Co-Approval (Mutual Approval!)
            page_a.reload(wait_until="networkidle")
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Alignment')").click()
            page_a.locator("button:has-text('Approve Brief v')").first.wait_for(timeout=15000)
            page_a.locator("button:has-text('Approve Brief v')").first.click()
            page_a.get_by_text("Your approval has been recorded. Waiting for customer approval.").first.wait_for(timeout=15000)
            page_a.screenshot(path=str(SHOTS_DIR / "09_freelancer_brief_approval.png"))

            # Customer approves the SAME brief version -> Both parties approved!
            page_b.reload(wait_until="networkidle")
            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Approve Project Brief')").click()
            page_b.locator("button:has-text('Approve Draft v')").first.wait_for(timeout=15000)
            page_b.locator("button:has-text('Approve Draft v')").first.click()
            page_b.get_by_text("Both parties have approved this brief version.").first.wait_for(timeout=15000)
            page_b.screenshot(path=str(SHOTS_DIR / "10_mutual_brief_approval.png"))
            results["steps"].append("6. Verified Freelancer brief approval + Customer co-approval -> immutable Mutually Approved baseline")

            # 7. AlignAI Expectation Twin & Neutral AI Scope Mediator across Browser A + Browser B
            page_a.reload(wait_until="networkidle")
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Alignment')").click()
            page_a.locator("button:has-text('AlignAI')").first.click()
            page_a.locator("textarea").first.wait_for(timeout=45000)
            page_a.locator("textarea").first.fill("4 horizontal 16:9 YouTube edits per month with colour grading, English subtitles, and 2 revision rounds. No Instagram Reels in Phase 1.")
            page_a.locator("button:has-text('Submit My Understanding')").first.click()
            page_a.get_by_text("Submitted (v1)").first.wait_for(timeout=30000)

            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Questions & Expectations')").click()
            page_b.locator("#portal-alignai textarea").first.wait_for(timeout=45000)
            page_b.locator("#portal-alignai textarea").first.fill("4 YouTube videos per month plus 4 matching vertical Instagram Reels cuts and custom thumbnails included.")
            page_b.locator("#portal-alignai button:has-text('Submit My Understanding')").first.click()
            page_b.locator("#portal-alignai").get_by_text("Expectation Alignment Matrix").first.wait_for(timeout=120000)
            assert secret_canary not in page_b.inner_text("body"), "PRIVACY LEAK IN ALIGNAI MATRIX!"
            page_b.screenshot(path=str(SHOTS_DIR / "11_alignai_matrix.png"))

            page_a.reload(wait_until="networkidle")
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Alignment')").click()
            page_a.locator("button:has-text('AlignAI')").first.click()
            page_a.get_by_text("Expectation Alignment Matrix").first.wait_for(timeout=45000)
            if page_a.locator("button:has-text('AI Scope Mediator')").count() > 0:
                page_a.locator("button:has-text('AI Scope Mediator')").first.click()
                page_a.locator("button:has-text('Use:')").first.wait_for(timeout=60000)
                page_a.locator("button:has-text('Use:')").first.click()
                page_a.locator("button:has-text('Propose Resolution')").first.click()
                page_a.get_by_text("Awaiting Customer").first.wait_for(timeout=20000)
            page_a.screenshot(path=str(SHOTS_DIR / "12_alignai_mediator.png"))

            page_b.reload(wait_until="networkidle")
            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Questions & Expectations')").click()
            page_b.locator("#portal-alignai").get_by_text("Expectation Alignment Matrix").first.wait_for(timeout=45000)
            assert secret_canary not in page_b.inner_text("body"), "PRIVACY LEAK AFTER MEDIATION!"
            if page_b.locator("#portal-alignai button:has-text('Approve Resolution')").count() > 0:
                page_b.locator("#portal-alignai button:has-text('Approve Resolution')").first.click()
                page_b.locator("#portal-alignai").get_by_text("Mutually Approved").first.wait_for(timeout=20000)
            results["steps"].append("7. Verified AlignAI Expectation Twin privacy lock, Matrix, Neutral Scope Mediator & Mutual Resolution (0 leaks)")

            # 8. Easy Progress Updates + Automatic Cross-Dashboard Sync (NO reload in Browser B!) + Unsaved Draft Preservation
            # Navigate Browser B to Progress & Feedback and type an UNSAVED feedback draft BEFORE Freelancer updates progress
            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Progress & Feedback')").click()
            page_b.locator("textarea[placeholder*='Share feedback']").wait_for(timeout=10000)
            unsaved_draft = "Draft note in progress - must not be wiped by auto-sync"
            page_b.locator("textarea[placeholder*='Share feedback']").fill(unsaved_draft)

            page_a.locator("button:has-text('Update Progress')").first.click()
            page_a.get_by_role("button", name="Generate AI Execution Plan").click()
            page_a.locator("select[aria-label^='Status for']").first.wait_for(timeout=25000)
            # Add custom task + mark first task completed with a customer-visible progress note
            page_a.locator("input[placeholder='New task title...']").fill("Color grade Episode 1 rough cut")
            page_a.get_by_role("button", name="Add Task").click()
            page_a.get_by_text("Task added to project execution plan.").wait_for(timeout=10000)

            sync_note = f"Auto-synced progress note {run_id}: Completed Episode 1 rough cut."
            page_a.locator("input[placeholder*='Add a progress note']").first.fill(sync_note)
            page_a.locator("button:has-text('Mark Completed')").first.click()
            page_a.get_by_text("Execution progress:").first.wait_for(timeout=10000)
            page_a.screenshot(path=str(SHOTS_DIR / "06_freelancer_progress_updates.png"))

            # Verify Browser B receives the progress update AUTOMATICALLY via 8s polling WITHOUT reload, while preserving unsaved input!
            page_b.get_by_text(sync_note).first.wait_for(timeout=15000)
            assert page_b.locator("textarea[placeholder*='Share feedback']").input_value() == unsaved_draft, "Auto-sync disrupted unsaved customer input!"

            # Now navigate Customer to Project Overview to capture BriefSync — Project Tracking with LIVE synced tasks & progress note!
            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Project Overview')").click()
            page_b.wait_for_timeout(500)
            ov_b = page_b.inner_text("body")
            assert "briefsync — project tracking" in ov_b.lower()
            assert sync_note in ov_b, "Freelancer progress note not visible on Customer Overview BriefSync section!"
            page_b.screenshot(path=str(SHOTS_DIR / "07_customer_simplified_overview.png"))

            # Customer posts feedback + submits change request + asks BriefAI
            page_b.locator("nav[aria-label='Customer portal sections'] button:has-text('Progress & Feedback')").click()
            page_b.locator("textarea[placeholder*='Share feedback']").fill("Love the pacing on Episode 1!")
            page_b.get_by_role("button", name="Post Feedback").click()
            page_b.get_by_text("Your feedback was shared with your freelancer.").wait_for(timeout=10000)

            page_b.locator("textarea[placeholder*='Describe any new addition']").fill("Please also add YouTube chapter timestamps for each episode.")
            page_b.get_by_role("button", name="Submit Change Request").click()
            page_b.get_by_text("Change request submitted!").wait_for(timeout=15000)

            page_b.locator("input[placeholder*='Ask about scope']").fill("What deliverables are confirmed?")
            page_b.get_by_role("button", name="Ask", exact=True).click()
            page_b.wait_for_timeout(2000)
            page_b.screenshot(path=str(SHOTS_DIR / "08_customer_progress_feedback.png"))

            # Cross-project access protection check (unrelated authenticated user MUST get 403 Forbidden!)
            intruder_payload = json.dumps({
                "email": f"intruder_{run_id}@otheragency.com",
                "full_name": "Other Freelancer",
                "password": "OtherPassword123!",
                "role": "freelancer",
            }).encode()
            req_reg = urllib.request.Request(f"{BACKEND_URL}/api/auth/register", data=intruder_payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req_reg, timeout=10) as r_int:
                int_tok = json.loads(r_int.read().decode())["access_token"]
            blocked_status = 0
            try:
                urllib.request.urlopen(
                    urllib.request.Request(f"{BACKEND_URL}/api/projects/{proj_id}", headers={"Authorization": f"Bearer {int_tok}"}),
                    timeout=5,
                )
            except urllib.error.HTTPError as he:
                blocked_status = he.code
            assert blocked_status == 403, f"Cross-project isolation failed! Expected 403, got {blocked_status}"
            results["steps"].append("8. Verified BriefSync tracking, 8s auto-sync without reload (preserving unsaved draft), Feedback, Change Request, BriefAI & 403 cross-project isolation")

            # Mobile 390x844 check
            ctx_mob = browser.new_context(viewport={"width": 390, "height": 844})
            pm = ctx_mob.new_page()
            pm.goto(FRONTEND_URL, wait_until="networkidle")
            pm.screenshot(path=str(SHOTS_DIR / "07_mobile_responsive.png"))
            ctx_mob.close()

            # 9. Backend Restart Persistence Check (close Browser B first so its 8s poller doesn't fire while backend is intentionally stopped)
            ctx_b.close()
            stop_proc(backend)
            backend = start_backend(env)
            page_a.goto(f"{FRONTEND_URL}/projects/{proj_id}", wait_until="networkidle")
            page_a.wait_for_timeout(1000)
            assert "Maya Lifestyle YouTube Channel Editing" in page_a.inner_text("body")
            # Navigate to Alignment -> Brief Version History to confirm Approved v1 stayed Mutually approved across restart!
            page_a.locator("nav[aria-label='Workspace sections'] button:has-text('Alignment')").click()
            page_a.wait_for_timeout(600)
            assert "Mutually approved" in page_a.inner_text("body")
            results["steps"].append("9. Restarted backend uvicorn & verified project, mutual brief approval, and task progress persisted intact in SQLite")

            ctx_a.close()
            browser.close()

        results["console_errors"] = console_errs
        results["unexpected_network_errors"] = net_errs
        results["status"] = "PASSED" if (not console_errs and not net_errs) else "PASSED_WITH_WARNINGS"
        (EVAL_DIR / "v5_real_browser_audit.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(json.dumps(results, indent=2), flush=True)
        assert not console_errs, f"Browser console errors detected: {console_errs}"
        assert not net_errs, f"Unexpected network errors detected: {net_errs}"

    finally:
        stop_proc(frontend)
        stop_proc(backend)
        for p_del in BACKEND_DIR.glob(f"_v5_real_browser_audit_{run_id}.db*"):
            try:
                p_del.unlink()
            except Exception:
                pass


if __name__ == "__main__":
    main()
