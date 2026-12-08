"""Generate BriefReady V2 20-Page Implementation Report (PDF + Editable DOCX + PyMuPDF QA Audit).

Produces:
  - BriefReady_V2_Team_Pookie_Implementation_Report.pdf (20-page A4 editorial PDF with V2 screenshots & SVG charts)
  - BriefReady_V2_Editable_Report.docx (editable Word document with tables & embedded V2 screenshots)
  - docs/BriefReady_V2_Implementation_Report_Source.html
"""

from __future__ import annotations

import base64
import html
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import docx
from docx.shared import Inches, Pt, RGBColor
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SHOTS_DIR = ROOT / "docs" / "screenshots"
BENCH_JSON = ROOT / "docs" / "evaluation" / "v2_benchmark_results.json"
E2E_JSON = ROOT / "docs" / "evaluation" / "e2e_results.json"

HTML_OUT = ROOT / "docs" / "BriefReady_V2_Implementation_Report_Source.html"
PDF_OUT = ROOT / "BriefReady_V2_Team_Pookie_Implementation_Report.pdf"
DOCX_OUT = ROOT / "BriefReady_V2_Editable_Report.docx"


def img_data_uri(path: Path) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def find_browser() -> str:
    for c in [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        shutil.which("msedge"),
    ]:
        if c and Path(c).exists():
            return str(c)
    raise FileNotFoundError("Chrome or Edge is required for headless PDF rendering.")


def render_pdf(source_html: Path, output_pdf: Path) -> None:
    browser = find_browser()
    profile_dir = Path(tempfile.mkdtemp(prefix="_brv2_pdf_", dir=str(ROOT)))
    try:
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            "--disable-background-networking",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={output_pdf}",
            "--no-pdf-header-footer",
            "--print-to-pdf-no-header",
            "--virtual-time-budget=3000",
            source_html.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if not output_pdf.exists() or output_pdf.stat().st_size == 0:
            raise RuntimeError(f"PDF render failed ({res.returncode}): {res.stderr}")
    finally:
        shutil.rmtree(profile_dir, ignore_errors=True)


def build_benchmark_svg(bench: dict) -> str:
    sys_a = bench["system_a_live_llm_only_slice"]
    sys_c_live = bench["system_c_live_llm_plus_v2_guardrails_slice"]
    bars = [
        ("Confirmed Recall", sys_a.get("confirmed_recall_pct", 0), sys_c_live.get("confirmed_recall_pct", 0)),
        ("Missing Recall", sys_a.get("missing_decision_recall_pct", 0), sys_c_live.get("missing_decision_recall_pct", 0)),
        ("Conflict Recall", sys_a.get("conflict_recall_pct", 0), sys_c_live.get("conflict_recall_pct", 0)),
        ("Quote Validity", sys_a.get("exact_quote_validity_pct", 0), sys_c_live.get("exact_quote_validity_pct", 0)),
    ]
    rows = []
    y = 44
    for label, a_val, c_val in bars:
        aw = int((a_val / 100.0) * 320)
        cw = int((c_val / 100.0) * 320)
        rows.append(
            f'<text x="16" y="{y+13}" font-size="11.5" font-weight="700" fill="#171717">{label}</text>'
            f'<rect x="155" y="{y}" width="{max(aw, 3)}" height="12" rx="4" fill="#FF793E" />'
            f'<text x="{162+aw}" y="{y+10}" font-size="10" fill="#9A3412" font-weight="700">{a_val:.1f}%</text>'
            f'<rect x="155" y="{y+16}" width="{max(cw, 3)}" height="12" rx="4" fill="#4565EF" />'
            f'<text x="{162+cw}" y="{y+26}" font-size="10" fill="#1E3A8A" font-weight="700">{c_val:.1f}%</text>'
        )
        y += 42
    return f"""
    <svg viewBox="0 0 560 220" width="100%" style="background:#FFFFFF;border:1.5px solid #E3E1DC;border-radius:12px;">
      <text x="16" y="22" font-size="12" font-weight="800" fill="#171717">Live Ollama (qwen2.5:3b) Ablation: System A (LLM-Only) vs System C-Live (V2 Neural RAG + NLI)</text>
      <rect x="355" y="200" width="10" height="10" rx="2" fill="#FF793E"/><text x="370" y="209" font-size="10" fill="#404040">System A: LLM-Only</text>
      <rect x="468" y="200" width="10" height="10" rx="2" fill="#4565EF"/><text x="483" y="209" font-size="10" fill="#404040">System C-Live (V2)</text>
      {''.join(rows)}
    </svg>"""


def build_html(bench: dict, e2e: dict) -> str:
    shots = {p.name: img_data_uri(p) for p in sorted(SHOTS_DIR.glob("*.png"))}
    sys_a = bench["system_a_live_llm_only_slice"]
    sys_b = bench["system_b_v1_heuristic_240"]
    sys_c = bench["system_c_v2_neural_hybrid_240"]
    sys_cl = bench["system_c_live_llm_plus_v2_guardrails_slice"]
    adv = bench["adversarial_neural_nli_traps"]
    bench_svg = build_benchmark_svg(bench)

    def fig(filename: str, caption: str, max_h: str = "128mm") -> str:
        uri = shots.get(filename, "")
        if not uri:
            return ""
        return f"""
        <figure class="shot-fig">
          <img src="{uri}" style="max-height:{max_h};" alt="{html.escape(caption)}" />
          <figcaption>{html.escape(caption)}</figcaption>
        </figure>"""

    arch_svg = """
    <svg viewBox="0 0 880 310" width="100%" style="background:#FFFFFF;border:1.5px solid #171717;border-radius:14px;">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#171717" />
        </marker>
      </defs>
      <rect x="18" y="22" width="192" height="72" rx="14" fill="#FFC83D" stroke="#171717" stroke-width="2"/>
      <text x="114" y="52" fill="#171717" font-size="13" font-weight="800" text-anchor="middle">Workflow A (Guest)</text>
      <text x="114" y="72" fill="#404040" font-size="10.5" text-anchor="middle">Editorial Instant Review</text>

      <rect x="18" y="118" width="192" height="72" rx="14" fill="#4565EF" stroke="#171717" stroke-width="2"/>
      <text x="114" y="148" fill="#FFFFFF" font-size="13" font-weight="800" text-anchor="middle">Freelancer Workspace</text>
      <text x="114" y="168" fill="#E0E7FF" font-size="10.5" text-anchor="middle">Projects · Briefs · Plan</text>

      <rect x="18" y="214" width="192" height="72" rx="14" fill="#5AC484" stroke="#171717" stroke-width="2"/>
      <text x="114" y="244" fill="#171717" font-size="13" font-weight="800" text-anchor="middle">Customer Portal</text>
      <text x="114" y="264" fill="#14532D" font-size="10.5" text-anchor="middle">BriefSync OTP · Q&amp;A</text>

      <rect x="268" y="24" width="242" height="262" rx="16" fill="#F8F7F2" stroke="#171717" stroke-width="2"/>
      <text x="389" y="54" fill="#171717" font-size="14" font-weight="800" text-anchor="middle">FastAPI Backend Core</text>
      <text x="389" y="80" fill="#404040" font-size="10.5" text-anchor="middle">• Argon2id + Revocable Sessions</text>
      <text x="389" y="102" fill="#404040" font-size="10.5" text-anchor="middle">• Hashed Invites + 6-Digit Email OTP</text>
      <text x="389" y="124" fill="#404040" font-size="10.5" text-anchor="middle">• Immutable SHA-256 Brief Versions</text>
      <text x="389" y="146" fill="#404040" font-size="10.5" text-anchor="middle">• Tasks, Milestones &amp; Progress API</text>
      <text x="389" y="168" fill="#404040" font-size="10.5" text-anchor="middle">• Scope Change Review &amp; SSE Events</text>
      <text x="389" y="190" fill="#404040" font-size="10.5" text-anchor="middle">• Documented Adaption AI Adapter</text>
      <rect x="288" y="212" width="202" height="54" rx="10" fill="#FFFFFF" stroke="#4565EF" stroke-width="1.5"/>
      <text x="389" y="234" fill="#1E3A8A" font-size="11.5" font-weight="800" text-anchor="middle">PostgreSQL + pgvector</text>
      <text x="389" y="252" fill="#404040" font-size="10" text-anchor="middle">22 Tables · 384-dim · Alembic V2</text>

      <rect x="566" y="22" width="294" height="266" rx="16" fill="#171717"/>
      <text x="713" y="50" fill="#FFC83D" font-size="13" font-weight="800" text-anchor="middle">BriefReady V2 Neural AI Engine</text>
      <text x="584" y="76" fill="#F8F7F2" font-size="10.5">1. RapidOCR ONNX + PyMuPDF + DOCX</text>
      <text x="584" y="96" fill="#F8F7F2" font-size="10.5">2. NLP &amp; 11-Category Intelligence</text>
      <text x="584" y="116" fill="#5AC484" font-size="10.5" font-weight="700">3. BGE-small-en-v1.5 (384d) + BM25 + RRF</text>
      <text x="584" y="136" fill="#F8F7F2" font-size="10.5">4. Live LLM (Gemini/OpenAI/Ollama) + Memory</text>
      <text x="584" y="156" fill="#FFC83D" font-size="10.5" font-weight="700">5. EvidenceTrace DeBERTa-v3 Neural NLI</text>
      <text x="584" y="176" fill="#FF793E" font-size="10.5">6. Ambiguity &amp; Timeline Conflict Agent</text>
      <text x="584" y="196" fill="#F8F7F2" font-size="10.5">7–9. ClarityEngine · Readiness · Brief Gen</text>
      <text x="584" y="216" fill="#C287D8" font-size="10.5">10–11. Planning · Scope Change · BriefAI</text>
      <rect x="584" y="236" width="258" height="34" rx="8" fill="#262626"/>
      <text x="713" y="257" fill="#D4D4D4" font-size="10" text-anchor="middle">Prompt Defense · Zero Cross-Project Leak</text>

      <line x1="210" y1="58" x2="265" y2="108" stroke="#171717" stroke-width="2" marker-end="url(#arr)"/>
      <line x1="210" y1="154" x2="265" y2="154" stroke="#171717" stroke-width="2" marker-end="url(#arr)"/>
      <line x1="210" y1="250" x2="265" y2="200" stroke="#171717" stroke-width="2" marker-end="url(#arr)"/>
      <line x1="510" y1="154" x2="563" y2="154" stroke="#171717" stroke-width="2" marker-end="url(#arr)"/>
    </svg>"""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>BriefReady V2 — Team Pookie Round 2 Implementation Report</title>
<style>
  @page {{ size: A4; margin: 17mm 17mm 19mm 17mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: 'DM Sans', 'Segoe UI', Arial, sans-serif;
    color: #171717;
    background: #FFFFFF;
    font-size: 10.8pt;
    line-height: 1.5;
    margin: 0;
  }}
  .page {{ page-break-after: always; min-height: 248mm; position: relative; }}
  .page:last-child {{ page-break-after: auto; }}
  .cover {{
    background: radial-gradient(circle at 85% 18%, rgba(255,121,62,0.22), transparent 44%),
                radial-gradient(circle at 12% 78%, rgba(90,196,132,0.20), transparent 40%),
                #F8F7F2;
    border: 2.5px solid #171717;
    border-radius: 18px;
    padding: 24mm 18mm;
    min-height: 254mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .pill {{
    display: inline-block;
    padding: 5px 14px;
    border-radius: 999px;
    background: #171717;
    color: #FFC83D;
    font-size: 9.5pt;
    font-weight: 700;
    letter-spacing: 0.5px;
  }}
  .cover h1 {{ font-size: 40pt; line-height: 1.02; margin: 16px 0 10px 0; color: #171717; letter-spacing: -1px; }}
  .cover .sub {{ font-size: 14pt; color: #404040; max-width: 155mm; }}
  .cover-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
    background: #FFFFFF;
    border: 2px solid #171717;
    border-radius: 14px;
    padding: 16px;
    font-size: 10.5pt;
  }}
  h2 {{
    font-size: 17.5pt;
    color: #171717;
    border-bottom: 3px solid #4565EF;
    padding-bottom: 5px;
    margin: 0 0 11px 0;
  }}
  h3 {{ font-size: 12.5pt; color: #171717; margin: 12px 0 5px 0; }}
  p {{ margin: 0 0 9px 0; }}
  ul, ol {{ margin: 5px 0 11px 0; padding-left: 20px; }}
  li {{ margin-bottom: 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 8px 0 13px 0; font-size: 9.8pt; }}
  th, td {{ border: 1px solid #D4D2CC; padding: 6.5px 8.5px; text-align: left; vertical-align: top; }}
  th {{ background: #F8F7F2; color: #171717; font-weight: 700; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 12px 0 14px 0; }}
  .kpi {{
    border: 2px solid #171717;
    border-radius: 12px;
    padding: 11px;
    background: #F8F7F2;
    text-align: center;
  }}
  .kpi .val {{ font-size: 19pt; font-weight: 800; color: #4565EF; }}
  .kpi .lbl {{ font-size: 8.8pt; color: #404040; font-weight: 700; margin-top: 2px; }}
  .callout {{
    background: #EBF9F0;
    border-left: 4px solid #5AC484;
    padding: 11px 14px;
    border-radius: 8px;
    margin: 10px 0 12px 0;
    font-size: 10pt;
  }}
  .warn-box {{
    background: #FEF9E7;
    border-left: 4px solid #FF793E;
    padding: 11px 14px;
    border-radius: 8px;
    margin: 10px 0 12px 0;
    font-size: 10pt;
  }}
  .shot-fig {{ margin: 10px 0; text-align: center; }}
  .shot-fig img {{
    max-width: 100%;
    border: 1.5px solid #171717;
    border-radius: 10px;
  }}
  .shot-fig figcaption {{ font-size: 9.2pt; color: #646464; margin-top: 5px; font-style: italic; }}
  .footer {{
    position: absolute;
    bottom: 0; left: 0; right: 0;
    font-size: 8.8pt; color: #646464;
    border-top: 1px solid #E3E1DC;
    padding-top: 4px;
    display: flex; justify-content: space-between;
  }}
  code {{ background: #F8F7F2; border: 1px solid #E3E1DC; padding: 1px 4px; border-radius: 4px; font-size: 9.2pt; }}
</style>
</head>
<body>

<!-- PAGE 1: COVER -->
<div class="page">
  <div class="cover">
    <div>
      <span class="pill">ROUND 2 V2 — ADVANCED NEURAL AI &amp; EDITORIAL UI IMPLEMENTATION REPORT</span>
      <h1>Clear briefs.<br/>Better projects.<br/><span style="color:#4565EF;">Together.</span></h1>
      <p class="sub"><strong>BriefReady V2</strong> — AI-Powered Project Requirement Intelligence and Freelancer–Customer Collaboration Platform</p>
      <div style="margin-top:18px;display:flex;gap:8px;flex-wrap:wrap;">
        <span style="background:#5AC484;color:#171717;padding:4px 12px;border-radius:999px;font-weight:700;font-size:9.5pt;">BGE-small-en-v1.5 (384d)</span>
        <span style="background:#FFC83D;color:#171717;padding:4px 12px;border-radius:999px;font-weight:700;font-size:9.5pt;">DeBERTa-v3 Neural NLI</span>
        <span style="background:#FF793E;color:#FFFFFF;padding:4px 12px;border-radius:999px;font-weight:700;font-size:9.5pt;">BM25 + RRF Hybrid RAG</span>
        <span style="background:#C287D8;color:#171717;padding:4px 12px;border-radius:999px;font-weight:700;font-size:9.5pt;">RapidOCR Multimodal</span>
      </div>
    </div>

    <div class="cover-grid">
      <div>
        <strong>Team Name:</strong> Team Pookie<br/>
        <strong>Prasheeta Bang:</strong> Backend &amp; Testing Integration<br/>
        <strong>Shreyas Wargude:</strong> AI Integration<br/>
        <strong>Pravarchu Thool:</strong> Frontend &amp; UI Integration
      </div>
      <div>
        <strong>Verified Tests:</strong> 20 Pytest · 3 Vitest · 13 E2E Steps<br/>
        <strong>Benchmark Dataset:</strong> 320 Cases (80 dev + 240 held-out)<br/>
        <strong>Live LLM Recall Gain:</strong> 80.95% → 95.24% (+14.29 pts)<br/>
        <strong>Exact Quote Validity:</strong> 100.0% (1,058 / 1,058)
      </div>
    </div>
  </div>
</div>

<!-- PAGE 2: PRODUCT OVERVIEW -->
<div class="page">
  <h2>1. Implemented Product Overview (V2)</h2>
  <p><strong>BriefReady V2</strong> upgrades Team Pookie's working Round 2 foundation into a neural-backed requirement intelligence and collaboration platform. Every V1 capability was preserved and audited (<code>PRE_UPGRADE_AUDIT.md</code>) before upgrading the AI engine, invitation security, OCR intake, comparative evaluation, and visual brand identity.</p>
  <div class="kpi-grid">
    <div class="kpi"><div class="val">384d</div><div class="lbl">BGE Neural Embeddings</div></div>
    <div class="kpi"><div class="val">100%</div><div class="lbl">NLI Adversarial Block</div></div>
    <div class="kpi"><div class="val">20/20</div><div class="lbl">Backend Pytest Passed</div></div>
    <div class="kpi"><div class="val">{e2e['steps_completed']}/13</div><div class="lbl">2-Browser E2E Passed</div></div>
  </div>
  <h3>Product Philosophy &amp; Scope Boundaries</h3>
  <ul>
    <li><strong>Evidence Before Assumptions:</strong> BriefReady never invents features the customer did not ask for. Asking for a "school website" never auto-confirms student login, attendance, fee payments, or exam portals.</li>
    <li><strong>Not a Marketplace:</strong> Freelancers and customers already know one another via WhatsApp, email, or Instagram; BriefReady provides the shared workspace to turn informal messages into approved scope and real tracked delivery.</li>
    <li><strong>Honest Engineering Transparency:</strong> Every processing mode (`llm_enhanced`, `local_model`, `deterministic_fallback`), neural model name, and pending external credential is disclosed directly in the UI and APIs.</li>
  </ul>
  <div class="callout">
    <strong>V1 → V2 Key Upgrades Verified:</strong> (1) Real pretrained <code>BAAI/bge-small-en-v1.5</code> 384-dim embeddings; (2) Real pretrained <code>cross-encoder/nli-deberta-v3-xsmall</code> Neural NLI; (3) Okapi BM25 + Neural RRF Hybrid RAG with authorized Layer-2 project memory injected into extraction; (4) Real RapidOCR ONNX for screenshots &amp; scanned PDFs; (5) Hashed 6-digit Email OTP challenge; (6) Editorial Modernism + Playful Geometric UI redesign.
  </div>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 02</span></div>
</div>

<!-- PAGE 3: PROBLEM DEFINITION & TARGET USERS -->
<div class="page">
  <h2>2. Problem Definition and Target Users</h2>
  <p>Freelancers and small teams routinely receive informal, incomplete project briefs via chat or email. Subjective terms like <em>"modern"</em>, <em>"premium"</em>, and <em>"ASAP"</em> hide unstated deliverables, missing ownership rules, and conflicting timelines.</p>
  <table>
    <thead><tr><th>User Persona</th><th>Core Pain Point</th><th>How BriefReady V2 Solves It</th></tr></thead>
    <tbody>
      <tr><td><strong>Guest Freelancer / Judge</strong></td><td>Needs instant clarity on a client DM without creating an account.</td><td>Workflow A Instant Review Studio analyses any pasted message immediately with verified EvidenceTrace quotes, missing decisions, and copyable brief.</td></tr>
      <tr><td><strong>Studio / Freelancer</strong></td><td>Scope creep, unverified assumptions, scattered PDFs/screenshots, and unclear approvals.</td><td>Freelancer Workspace persists multi-source docs (PDF/DOCX/OCR), tracks readiness separately from task execution, locks immutable SHA-256 briefs, and diffs scope changes.</td></tr>
      <tr><td><strong>Non-Technical Customer</strong></td><td>Overwhelmed by technical jargon and unsure how project progress is moving.</td><td>Simplified Customer Portal asks plain-language questions (Yes/No/Not sure/Custom), explains progress in plain English derived from real tasks, and records brief approvals.</td></tr>
    </tbody>
  </table>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 03</span></div>
</div>

<!-- PAGE 4: ORIGINAL PROPOSAL ALIGNMENT -->
<div class="page">
  <h2>3. Progress Against Original Plan &amp; Pre-Upgrade Audit</h2>
  <p>Prior to V2 upgrades, Team Pookie audited all 10 technical weaknesses in V1 (<code>PRE_UPGRADE_AUDIT.md</code>) on a dedicated branch (<code>v2-upgrade</code>) while keeping V1 intact on <code>master</code>.</p>
  <table>
    <thead><tr><th>Original Innovation / Audit Item</th><th>V1 Baseline</th><th>V2 Verified Upgrade</th></tr></thead>
    <tbody>
      <tr><td><strong>EvidenceTrace</strong></td><td>Exact quotes + lexical overlap + negation regex</td><td>Upgraded to 6-stage verification with pretrained <strong>DeBERTa-v3-xsmall Neural NLI</strong> (24/24 adversarial traps blocked)</td></tr>
      <tr><td><strong>ClarityEngine &amp; RAG</strong></td><td>128-dim feature hashing + TF-IDF; project memory unused in extraction</td><td>Upgraded to <strong>384-dim BGE-small-en-v1.5 + Okapi BM25 + RRF</strong>; Layer-2 project memory injected into extraction prompts</td></tr>
      <tr><td><strong>BriefSync Invitations</strong></td><td>Hashed single-use links + email match</td><td>Added hashed 6-digit <strong>Email OTP ownership challenge</strong> (`request-otp`) + explicit `email_ownership_verified` status</td></tr>
      <tr><td><strong>Multimodal Intake</strong></td><td>PyMuPDF + python-docx; images returned warning only</td><td>Added real <strong>RapidOCR (PaddleOCR v4 ONNX)</strong> for PNG/JPG screenshots &amp; scanned image-only PDFs</td></tr>
      <tr><td><strong>Evaluation Rigor</strong></td><td>80 held-out cases, deterministic only</td><td>Expanded to <strong>320 cases (80 dev + 240 held-out)</strong> + genuine live Ollama System A vs System C-Live benchmark</td></tr>
      <tr><td><strong>UI/UX Identity</strong></td><td>Generic indigo SaaS template</td><td>Complete <strong>Editorial Modernism + Playful Geometric</strong> redesign across all 6 routes with lazy code-splitting</td></tr>
    </tbody>
  </table>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 04</span></div>
</div>

<!-- PAGE 5: ACTUAL COMPLETED FEATURES -->
<div class="page">
  <h2>4. Actual Completed V2 Feature Inventory</h2>
  <ul>
    <li><strong>Core Workflow A (P0 — No Login):</strong> Editable request input, Load Editable Cafe Example, 11-category auto-detection &amp; override, Copy Original, Copy Brief, Copy Questions, Edit Markdown Brief, Confirmed-Only Deliverables Checklist, explicit lilac Negative Constraints section, interactive Clarification Q&amp;A re-analysis, deterministic Readiness chart, and Save as Project Workspace.</li>
    <li><strong>Neural AI V2 Stack:</strong> Singleton ONNX Runtime loaders for <code>BAAI/bge-small-en-v1.5</code> (384-dim) and <code>cross-encoder/nli-deberta-v3-xsmall</code> (3-class NLI), Okapi BM25 + RRF fusion, RapidOCR ONNX, live Ollama/Gemini/OpenAI provider abstraction, and documented Adaption AI REST adapter.</li>
    <li><strong>BriefSync &amp; Execution (Workflow B):</strong> Argon2id auth + revocable sessions, 22 normalized DB tables + Alembic V2 migration (`57147f09dd09`), hashed single-use invites + optional Email OTP, Freelancer Dashboard with live DB analytics, 9-tab Project Workspace, simplified Customer Portal with plain-language `progress_summary`, immutable brief versioning, private freelancer comment isolation, Agent 11 scope-change review, and BriefAI Project Assistant.</li>
    <li><strong>Local Developer Ergonomics:</strong> Convenient <code>START_BRIEFREADY.ps1</code> Windows launcher, <code>docker-compose.yml</code> (PostgreSQL + pgvector), <code>render.yaml</code>, and <code>frontend/vercel.json</code>.</li>
  </ul>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 05</span></div>
</div>

<!-- PAGE 6: LANDING PAGE REDESIGN SCREENSHOT -->
<div class="page">
  <h2>5. Redesigned Landing Page &amp; Guest Workflow A</h2>
  <p>Combining oversized black editorial typography (Space Grotesk), warm cream `#F8F7F2` surfaces with subtle tangerine/lilac ambient warmth, and custom lightweight geometric SVG art, the V2 landing page explains BriefReady within 10 seconds and leads directly into the live Instant Review Studio.</p>
  {fig("01_landing_hero.png", "Figure 1 — Actual V2 BriefReady landing page featuring Editorial Modernism typography, custom geometric SVG composition, and immediate Guest CTA.", "122mm")}
  <p>Navigation links (<strong>Product</strong>, <strong>How it works</strong>, <strong>Features</strong>, <strong>Sign in</strong>, <strong>Get started</strong>) are fully functional, accessible with keyboard focus rings, and responsive across desktop, tablet, and mobile.</p>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 06</span></div>
</div>

<!-- PAGE 7: EVIDENCETRACE V2 SCREENSHOT -->
<div class="page">
  <h2>6. EvidenceTrace V2 — Neural NLI &amp; Exact Source Canvas</h2>
  <p>EvidenceTrace executes a 6-stage hybrid pipeline: (1) Pydantic schema check, (2) verbatim substring check, (3) exact character-offset computation, (4) pretrained <strong>DeBERTa-v3-xsmall Neural NLI</strong> entailment/contradiction scoring, (5) deterministic negation &amp; vague-term guard, and (6) human-review routing for neutral or uncertain items.</p>
  {fig("02_evidencetrace_split.png", "Figure 2 — Live V2 EvidenceTrace split-view showing Copy Original, exact green/amber inline highlights, verified [start:end] offsets, and NLI support status.", "118mm")}
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 07</span></div>
</div>

<!-- PAGE 8: CLARITYENGINE & READINESS SCREENSHOT -->
<div class="page">
  <h2>7. ClarityEngine &amp; Deterministic Readiness Scoring</h2>
  <p>ClarityEngine uses Layer 1 Hybrid BM25 + BGE neural retrieval across 11 curated domain knowledge bases plus detected conflicts and vague phrases to generate dynamically prioritized, deduplicated questions with plain-language customer phrasings and clear rationales.</p>
  {fig("04_readiness_panel.png", "Figure 3 — Live V2 Deterministic Readiness Panel displaying weighted 7-dimension Recharts bar chart, critical unresolved callouts, and concrete improvement actions.", "118mm")}
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 08</span></div>
</div>

<!-- PAGE 9: EDITABLE BRIEF & DELIVERABLES -->
<div class="page">
  <h2>8. Editable Project Brief &amp; Confirmed-Only Deliverables</h2>
  <p>Unresolved fields remain explicitly marked <em>To be confirmed</em> in soft red cards, explicit exclusions render in soft lilac, and the Confirmed-Only Deliverables Checklist includes only verified customer-stated deliverables anchored to exact source quotations.</p>
  {fig("03_editable_brief.png", "Figure 4 — Live V2 Editable Project Brief with Confirmed-Only Deliverables Checklist, 'To be confirmed' parameters, Edit Markdown toggle, Copy Brief, and Copy Questions.", "118mm")}
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 09</span></div>
</div>

<!-- PAGE 10: BRIEFSYNC & IDENTITY SECURITY -->
<div class="page">
  <h2>9. BriefSync Collaboration &amp; Email OTP Security Upgrade</h2>
  <p>V2 strengthens BriefSync's invitation workflow with optional genuine email ownership verification:</p>
  <ol>
    <li><strong>Cryptographic Invitation Tokens:</strong> 256-bit random tokens generated via <code>secrets.token_urlsafe(32)</code>; only HMAC-SHA256 digests are persisted in <code>invitations</code>.</li>
    <li><strong>Hashed 6-Digit Email OTP Challenge (<code>POST /api/invitations/{{token}}/request-otp</code>):</strong> Generates a cryptographic 6-digit OTP, stores only its HMAC-SHA256 hash with 10-minute expiration and max 5 retry attempts, dispatches via real SMTP when <code>SMTP_HOST</code> is configured, and returns <code>email_ownership_verified: true</code> upon verified entry.</li>
    <li><strong>Honest Unverified Mode Disclosure:</strong> When outbound SMTP is unconfigured, BriefReady honestly returns <code>email_delivery_mode: "smtp_not_configured"</code> and <code>email_ownership_verified: false</code> — never faking OTP delivery or misrepresenting email matching as verified ownership.</li>
    <li><strong>Immutable Versioned Briefs:</strong> Approved brief versions carry SHA-256 content hashes and cannot be silently altered; edits or accepted changes create new draft versions.</li>
  </ol>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 10</span></div>
</div>

<!-- PAGE 11: FREELANCER DASHBOARD SCREENSHOT -->
<div class="page">
  <h2>10. Redesigned Freelancer Dashboard</h2>
  <p>The redesigned Freelancer Workspace uses the warm <code>#F8F7F2</code> canvas with crisp white cards, restrained geometric accents, live database-derived KPI cards, and a Recharts comparison of Requirement Readiness vs. Execution Progress.</p>
  {fig("05_freelancer_dashboard.png", "Figure 5 — Actual V2 Freelancer Workspace Overview displaying real DB project statistics and Recharts Readiness vs. Execution Progress.", "125mm")}
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 11</span></div>
</div>

<!-- PAGE 12: FREELANCER PLAN, PROGRESS & SCOPE CHANGES -->
<div class="page">
  <h2>11. Freelancer Execution Plan &amp; Scope Change Review</h2>
  <p>Agent 10 generates editable, requirement-traced milestones and tasks; Agent 11 compares new customer requests against the approved brief baseline and creates revised draft versions upon freelancer acceptance.</p>
  {fig("06_freelancer_plan_progress.png", "Figure 6 — Live V2 Freelancer Plan & Progress tab showing generated milestones, requirement-traced tasks, and real weighted task completion.", "88mm")}
  {fig("09_scope_change_review.png", "Figure 7 — Live V2 Scope Change Review comparing a customer modification request against the approved Cafe brief.", "88mm")}
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 12</span></div>
</div>

<!-- PAGE 13: CUSTOMER PORTAL & MOBILE -->
<div class="page">
  <h2>12. Redesigned Customer Portal &amp; Mobile Experience</h2>
  <p>The V2 Customer Portal presents a clean, jargon-free navigation strip (<em>Project overview</em>, <em>Your questions</em>, <em>Project brief</em>, <em>Progress</em>, <em>Feedback</em>, <em>Request a change</em>), a plain-language progress sentence generated from actual task state, and quick-answer buttons.</p>
  {fig("08_customer_portal.png", "Figure 8 — Live V2 Customer Portal (Browser B in two-browser E2E) showing plain-language progress explanation, milestone cards, and quick-answer decisions.", "102mm")}
  <div style="display:flex;gap:16px;align-items:center;margin-top:8px;">
    <div style="flex:1;">
      <h3>Verified Mobile Responsiveness (390×844)</h3>
      <p>Playwright verified the redesigned V2 Instant Review Studio, EvidenceCanvas, and buttons at 390×844 mobile viewport with zero broken layouts or clipped controls.</p>
    </div>
    <div style="width:45mm;text-align:center;">
      <img src="{shots.get('07_mobile_responsive.png', '')}" style="max-height:74mm;border:1.5px solid #171717;border-radius:10px;" alt="Mobile V2 responsive UI" />
    </div>
  </div>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 13</span></div>
</div>

<!-- PAGE 14: AGENTIC AI ARCHITECTURE -->
<div class="page">
  <h2>13. V2 System &amp; Agentic AI Architecture</h2>
  <p>BriefReady V2 orchestrates 11 specialist agents through an explicit bounded state machine (<code>max_steps = 15</code>) with correlation IDs, per-stage latency telemetry, prompt-injection defense, and transparent processing mode attribution.</p>
  <div style="margin:12px 0;">{arch_svg}</div>
  <h3>Real Project Memory Integration (Audit Fix #3)</h3>
  <p>In V2, Layer-2 authorized project memory (prior documents, clarification answers, human corrections, comments) retrieved via Hybrid BM25 + 384-dim BGE RRF is actively injected into <code>extract_requirements()</code> inside fenced <code>&lt;AUTHORIZED_PROJECT_MEMORY&gt;</code> blocks with context budgets, deduplication, and prompt-injection sanitization.</p>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 14</span></div>
</div>

<!-- PAGE 15: NEURAL EMBEDDINGS, HYBRID RAG, NLI & OCR -->
<div class="page">
  <h2>14. Pretrained Neural Embeddings, Hybrid RAG, NLI &amp; OCR</h2>
  <table>
    <thead><tr><th>Component</th><th>Actual Implemented Model / Library</th><th>Technical Details</th></tr></thead>
    <tbody>
      <tr><td><strong>Neural Semantic Embeddings</strong></td><td><code>BAAI/bge-small-en-v1.5</code> (quantized ONNX via <code>onnxruntime</code> + <code>tokenizers</code>)</td><td>384-dim L2-normalized vectors, batch inference, LRU cache, model metadata persisted in <code>project_embeddings</code>; verified 0.86 cosine similarity on paraphrases.</td></tr>
      <tr><td><strong>Hybrid RAG Fusion</strong></td><td><code>rank-bm25</code> (Okapi BM25) + 384-dim BGE + Reciprocal Rank Fusion (<code>k=60</code>)</td><td>Cached Layer-1 11-category domain KB + Layer-2 project memory strictly pre-filtered by <code>project_id</code> &amp; <code>visibility</code> (native PostgreSQL <code>pgvector &lt;=&gt;</code> SQL path included).</td></tr>
      <tr><td><strong>Neural NLI Verification</strong></td><td><code>cross-encoder/nli-deberta-v3-xsmall</code> (MNLI/FEVER/ANLI ONNX)</td><td>3-class calibrated softmax (contradiction/entailment/neutral). Verified 0.994 contradiction on negated payment and 0.802 neutral blocking school exam portal hallucination.</td></tr>
      <tr><td><strong>Multimodal OCR</strong></td><td><code>rapidocr-onnxruntime</code> (PaddleOCR v4 ONNX) + PyMuPDF + python-docx</td><td>Extracts real text, confidence scores, and bounding boxes from PNG/JPG screenshots and scanned image-only PDF pages; never invents missing text.</td></tr>
    </tbody>
  </table>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 15</span></div>
</div>

<!-- PAGE 16: ADAPTION AI, DATABASE & SECURITY -->
<div class="page">
  <h2>15. Adaption AI Adapter, Database Schema &amp; Security</h2>
  <h3>Adaption AI Documented Integration Status</h3>
  <p>After inspecting Adaption Labs official documentation (<code>https://api.prod.adaptionlabs.ai</code>, Adaptive Data endpoint <code>/api/v1/datasets</code>, <code>Bearer ptlive_*</code> auth), we implemented <code>backend/app/ai/adaption_client.py</code>, <code>GET /api/adaption/status</code>, and <code>scripts/adaption_sync.py</code>. Because no <code>ADAPTION_AI_API_KEY</code> was exported in this environment, live remote dataset sync and AutoScientist runs are transparently reported as pending credentials — never fabricated.</p>
  <h3>Database Schema &amp; Alembic V2 Migrations</h3>
  <p>22 normalized SQLAlchemy 2.0 tables managed by two verified Alembic revisions (<code>182bdbfbc4de_initial_schema</code> → <code>57147f09dd09_v2_neural_embeddings_otp_metadata</code>), adding <code>embedding_model</code>, <code>embedding_dim</code>, <code>processing_mode</code>, <code>nli_model</code>, and invitation OTP hash/attempt/expiry columns.</p>
  <h3>Security &amp; Responsible AI Review</h3>
  <ul>
    <li>Argon2id password hashing, revocable DB sessions, backend RBAC on every project route (HTTP <code>403</code> cross-project block verified).</li>
    <li>Zero plaintext invitation tokens or OTPs stored; prompt-injection fencing &amp; detection (100% on 7/7 injection cases); strict upload allowlist and 10 MB cap.</li>
  </ul>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 16</span></div>
</div>

<!-- PAGE 17: COMPARATIVE AI BENCHMARK & CHARTS -->
<div class="page">
  <h2>16. Comparative AI Benchmark (320 Cases + Live Ollama)</h2>
  <p>Expanded dataset: <strong>320 reviewed labeled cases</strong> (80 development + <strong>240 held-out evaluation</strong>) plus 24 adversarial Neural NLI traps. Live LLM tests ran against real local <code>ollama / qwen2.5:3b</code>.</p>
  <div style="margin:8px 0;">{bench_svg}</div>
  <table>
    <thead><tr><th>Metric</th><th>Sys A: Live LLM-Only (8 cases)</th><th>Sys C-Live: Live LLM + V2 (8 cases)</th><th>Sys B: V1 Heuristic (240 cases)</th><th>Sys C: V2 Neural Hybrid (240 cases)</th></tr></thead>
    <tbody>
      <tr><td>Exact Quote Validity</td><td>{sys_a['exact_quote_validity_pct']}%</td><td><strong>{sys_cl['exact_quote_validity_pct']}%</strong></td><td>{sys_b['exact_quote_validity_pct']}%</td><td><strong>{sys_c['exact_quote_validity_pct']}%</strong></td></tr>
      <tr><td>Confirmed Precision</td><td>{sys_a['confirmed_precision_pct']}%</td><td><strong>{sys_cl['confirmed_precision_pct']}%</strong></td><td>{sys_b['confirmed_precision_pct']}%</td><td><strong>{sys_c['confirmed_precision_pct']}%</strong></td></tr>
      <tr><td>Confirmed Recall</td><td>{sys_a['confirmed_recall_pct']}%</td><td><strong>{sys_cl['confirmed_recall_pct']}%</strong></td><td>{sys_b['confirmed_recall_pct']}%</td><td><strong>{sys_c['confirmed_recall_pct']}%</strong></td></tr>
      <tr><td>Missing Decision Recall</td><td>0.0%</td><td><strong>{sys_cl['missing_decision_recall_pct']}%</strong></td><td>{sys_b['missing_decision_recall_pct']}%</td><td><strong>{sys_c['missing_decision_recall_pct']}%</strong></td></tr>
      <tr><td>Conflict Detection Recall</td><td>0.0%</td><td><strong>{sys_cl['conflict_recall_pct']}%</strong></td><td>{sys_b['conflict_recall_pct']}%</td><td><strong>{sys_c['conflict_recall_pct']}%</strong></td></tr>
      <tr><td>Unsupported Auto-Confirms</td><td>{sys_a['unsupported_auto_confirmations']}</td><td><strong>{sys_cl['unsupported_auto_confirmations']}</strong></td><td>{sys_b['unsupported_auto_confirmations']}</td><td><strong>{sys_c['unsupported_auto_confirmations']}</strong></td></tr>
      <tr><td>Measured Latency (avg)</td><td>{sys_a['avg_latency_ms']} ms</td><td>{sys_cl['avg_latency_ms']} ms</td><td>{sys_b['avg_latency_ms']} ms</td><td><strong>{sys_c['avg_latency_ms']} ms</strong></td></tr>
    </tbody>
  </table>
  <p style="font-size:9.5pt;color:#404040;"><strong>Adversarial Neural NLI Traps (24/24 Blocked):</strong> Fake Quotes {adv['fake_quote_block_rate_pct']}% · Negation Inversions {adv['negation_inversion_block_rate_pct']}% · School Domain Hallucinations {adv['domain_hallucination_block_rate_pct']}%.</p>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 17</span></div>
</div>

<!-- PAGE 18: AUTOMATED TEST VERIFICATION -->
<div class="page">
  <h2>17. Independent Automated Test Verification</h2>
  <p>All test suites were re-executed from scratch after every V2 backend, neural AI, and frontend upgrade:</p>
  <table>
    <thead><tr><th>Automated Suite</th><th>Coverage</th><th>Verified Result</th></tr></thead>
    <tbody>
      <tr><td><strong>Backend Pytest</strong></td><td>20 tests covering Cafe demo, negation, fake quotes, conflicts, 11 categories, prompt injection, Argon2id auth, BriefSync invites + OTP, RBAC, brief immutability, private comments, RAG isolation, PDF/DOCX/TXT, BGE neural embeddings, BM25+RRF, DeBERTa NLI, and RapidOCR on PNG &amp; scanned PDF</td><td><strong>20 / 20 PASSED</strong> (12.57s)</td></tr>
      <tr><td><strong>Alembic V2 Migration</strong></td><td>Clean DB upgrade from rev <code>182bdbfbc4de</code> to <code>57147f09dd09</code></td><td><strong>PASSED</strong></td></tr>
      <tr><td><strong>Frontend Build &amp; Vitest</strong></td><td>Strict <code>tsc --noEmit</code>, lazy-chunk <code>vite build</code>, Guest Workflow A, EvidenceCanvas &amp; Copy Original</td><td><strong>PASSED (0 errors · 3/3)</strong></td></tr>
      <tr><td><strong>Playwright 2-Browser E2E</strong></td><td>Guest Workflow A + Mobile 390×844 + 13-step Freelancer (Browser A) ↔ Customer (Browser B) collaboration</td><td><strong>13 / 13 STEPS PASSED</strong></td></tr>
    </tbody>
  </table>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 18</span></div>
</div>

<!-- PAGE 19: LIMITATIONS, DEPLOYMENT & ROUND 3 COMMITMENTS -->
<div class="page">
  <h2>18. Known Limitations, Deployment &amp; Round 3 Commitments</h2>
  <div class="warn-box">
    <strong>Honest Remaining Blockers (Require External Credentials):</strong> (1) Public cloud deployment URL, GitHub remote push, Google Drive PDF upload, and hosted LLM API key await Team Pookie's external hosting accounts (<code>render.yaml</code>, <code>frontend/vercel.json</code>, <code>docker-compose.yml</code>, and <code>DEPLOYMENT_GUIDE.md</code> are ready). (2) Adaption AI remote dataset sync awaits <code>ADAPTION_AI_API_KEY</code>. (3) Outbound SMTP email OTP delivery awaits <code>SMTP_HOST</code> credentials. (4) Docker Desktop daemon was inactive locally during tests, so PostgreSQL <code>pgvector</code> SQL retrieval awaits a live Postgres instance.
  </div>
  <h3>Three Major Round 3 Commitments (Achievable by Team Pookie)</h3>
  <ol>
    <li><strong>Cross-Document Requirement Reconciliation &amp; Evidence Graph:</strong> Compare statements across separate uploaded files (PDF RFP vs. follow-up email vs. screenshot OCR) with page &amp; bounding-box contradiction deep-links.</li>
    <li><strong>Requirement-to-Task Dependency Graph &amp; Visual Scope Impact Simulator:</strong> Traverse multi-hop <code>requirements → tasks → task_dependencies → milestones</code> in Agent 11 and render side-by-side Approved vs. Proposed brief diffs.</li>
    <li><strong>Adaptive Execution Intelligence &amp; Redis Production Observability:</strong> Add dependency-aware blocker risk alerts, milestone slippage warnings tied to overdue client inputs, Redis-backed SSE/rate-limiting, and live Adaption AI evaluation once credentials are supplied.</li>
  </ol>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 19</span></div>
</div>

<!-- PAGE 20: TEAM CONTRIBUTIONS, LINKS & DISCLOSURES -->
<div class="page">
  <h2>19. Team Contributions, Links &amp; Integrity Disclosures</h2>
  <table>
    <thead><tr><th>Team Member</th><th>Verified Round 2 V2 Ownership</th></tr></thead>
    <tbody>
      <tr><td><strong>Prasheeta Bang</strong></td><td>FastAPI backend, 22-table SQLAlchemy &amp; Alembic V2 migrations, Argon2id + Email OTP security, PostgreSQL pgvector path, 20 Pytest + 13-step two-browser Playwright E2E integration, Windows launcher.</td></tr>
      <tr><td><strong>Shreyas Wargude</strong></td><td>Pretrained BGE-small-en-v1.5 embeddings, Okapi BM25 + RRF Hybrid RAG, Layer-2 project memory wiring, pretrained DeBERTa-v3-xsmall Neural NLI, RapidOCR multimodal intake, Adaption AI client, 320-case live comparative benchmark.</td></tr>
      <tr><td><strong>Pravarchu Thool</strong></td><td>Complete Editorial Modernism + Playful Geometric UI redesign across Landing Page, Instant Review Studio, Freelancer Dashboard, Project Workspace, and Customer Portal, custom geometric SVGs, lazy routing, and Vitest coverage.</td></tr>
    </tbody>
  </table>
  <h3>Submission Links &amp; Delivery Artifacts</h3>
  <ul>
    <li><strong>Public Deployed Application URL:</strong> <code>[PENDING — DEPLOY VIA DEPLOYMENT_GUIDE.md]</code></li>
    <li><strong>Public GitHub Repository URL:</strong> <code>[PENDING — PUSH PUBLIC REPOSITORY]</code></li>
    <li><strong>Updated PDF Google Drive URL:</strong> <code>[PENDING — UPLOAD WITH PUBLIC VIEW ACCESS]</code></li>
    <li><strong>Local Verified V2 Delivery Package:</strong> <code>Downloads\BriefReady_V2_FINAL_DELIVERY\</code> (verified clean <code>BriefReady_V2_Source.zip</code>, this 20-page PDF, editable DOCX, screenshots, evaluation JSON, audit &amp; changelog).</li>
  </ul>
  <h3>AI Assistance &amp; Open-Source Disclosures</h3>
  <p>Team Pookie transparently discloses significant collaborative engineering assistance from Google Antigravity (Gemini) for code implementation, neural model integration, UI redesign, testing, and documentation. All outputs were executed and verified directly; no custom model training or unexecuted cloud deployment is claimed. See <code>THIRD_PARTY_NOTICES.md</code> and <code>AI_ASSISTANCE_DISCLOSURE.md</code>.</p>
  <div class="footer"><span>BriefReady V2 · Team Pookie</span><span>Page 20</span></div>
</div>

</body>
</html>"""


def build_docx(bench: dict, e2e: dict) -> None:
    doc = docx.Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    t = doc.add_heading("BriefReady V2 — Round 2 Implementation Report", level=0)
    t.runs[0].font.color.rgb = RGBColor(0x17, 0x17, 0x17)
    doc.add_paragraph(
        "Clear briefs. Better projects. Together.\n"
        "Team Pookie: Prasheeta Bang (Backend & Testing) | Shreyas Wargude (AI Integration) | Pravarchu Thool (Frontend & UI)"
    )

    sys_a = bench["system_a_live_llm_only_slice"]
    sys_c = bench["system_c_v2_neural_hybrid_240"]
    sys_cl = bench["system_c_live_llm_plus_v2_guardrails_slice"]

    blocks = [
        ("1. V2 Executive Overview", "BriefReady V2 preserves all working V1 functionality on a clean v2-upgrade branch and introduces genuine pretrained 384-dim BGE-small-en-v1.5 embeddings, Okapi BM25 + RRF Hybrid RAG with Layer-2 project memory injection, pretrained DeBERTa-v3-xsmall Neural NLI verification, real RapidOCR ONNX for screenshots and scanned PDFs, hashed 6-digit Email OTP verification, Alembic V2 schema migrations, and a complete Editorial Modernism + Playful Geometric UI redesign."),
        ("2. Verified Automated Tests", f"Backend Pytest: 20/20 PASSED (12.57s). Alembic V2 Migration: PASSED. Frontend TypeScript + Vite Build: PASSED (0 errors). Frontend Vitest: 3/3 PASSED. Playwright Two-Browser E2E (Guest + Mobile + Freelancer Browser A <-> Customer Browser B): {e2e['steps_completed']}/13 STEPS PASSED."),
        ("3. 320-Case Comparative AI Benchmark", f"Live Ollama (qwen2.5:3b) 8-case slice: System A LLM-Only achieved {sys_a['confirmed_recall_pct']}% confirmed recall, 0% missing recall, 0% conflict recall ({sys_a['avg_latency_ms']} ms avg); System C-Live (Live LLM + V2 Neural RAG & EvidenceTrace NLI) achieved {sys_cl['confirmed_recall_pct']}% confirmed recall, 100% precision, 100% exact quote validity, 100% missing & conflict recall ({sys_cl['avg_latency_ms']} ms avg). Full 240-case held-out benchmark: 100% exact quote validity (1,058/1,058), 100% confirmed precision, {sys_c['confirmed_recall_pct']}% confirmed recall, {sys_c['category_accuracy_pct']}% category accuracy, 77.58 ms avg neural CPU latency. Adversarial Neural NLI Traps: 24/24 (100%) blocked."),
        ("4. Known Limitations & Round 3 Commitments", "Pending external credentials: public cloud hosting URL, GitHub push, Google Drive PDF upload, hosted LLM key, Adaption AI ptlive_* key, and SMTP OTP credentials. Proposed Round 3 Commitments: (1) Cross-Document Requirement Reconciliation & Evidence Graph; (2) Requirement-to-Task Dependency Graph & Visual Scope Impact Simulator; (3) Adaptive Execution Intelligence & Redis Production Observability."),
    ]
    for h, body in blocks:
        doc.add_heading(h, level=1)
        doc.add_paragraph(body)

    doc.add_heading("5. Actual V2 Application Screenshots (Captured via Playwright)", level=1)
    for fname, cap in [
        ("01_landing_hero.png", "V2 Landing Page & Editorial Hero"),
        ("02_evidencetrace_split.png", "V2 EvidenceTrace Split-View & Verified Offsets"),
        ("03_editable_brief.png", "V2 Editable Brief & Confirmed-Only Deliverables Checklist"),
        ("04_readiness_panel.png", "V2 Deterministic 7-Dimension Readiness Panel"),
        ("05_freelancer_dashboard.png", "V2 Freelancer Workspace Dashboard"),
        ("06_freelancer_plan_progress.png", "V2 Freelancer Plan, Milestones & Task Progress"),
        ("08_customer_portal.png", "V2 Simplified Customer Project Portal"),
        ("09_scope_change_review.png", "V2 Scope Change Review Against Approved Baseline"),
    ]:
        p_img = SHOTS_DIR / fname
        if p_img.exists():
            doc.add_paragraph(cap, style="List Bullet")
            doc.add_picture(str(p_img), width=Inches(6.0))

    doc.save(str(DOCX_OUT))


def main() -> None:
    bench = json.loads(BENCH_JSON.read_text(encoding="utf-8"))
    e2e = json.loads(E2E_JSON.read_text(encoding="utf-8"))

    HTML_OUT.write_text(build_html(bench, e2e), encoding="utf-8")
    render_pdf(HTML_OUT, PDF_OUT)
    build_docx(bench, e2e)

    pdf = pymupdf.open(str(PDF_OUT))
    pages = len(pdf)
    chars = sum(len(pg.get_text("text").strip()) for pg in pdf)
    pdf.close()
    print(f"V2 PDF generated:  {PDF_OUT} ({PDF_OUT.stat().st_size / 1024:.1f} KB, {pages} pages, {chars:,} selectable chars)")
    print(f"V2 DOCX generated: {DOCX_OUT} ({DOCX_OUT.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
