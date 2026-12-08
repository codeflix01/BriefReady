# Running BriefReady V5 Locally

## Prerequisites
- **Python 3.11 or 3.12** (tested on **Python 3.12.10** — avoid Python 3.15 pre-release where `onnxruntime` wheels are unavailable)
- **Node.js 20+** and `npm`
- **Recommended for Live Zero-Cost Local AI:** [Ollama](https://ollama.com) with `ollama pull gemma3:4b` (empirically selected default; `qwen2.5:3b` also supported) OR set `GEMINI_API_KEY` for Google Gemini free tier (`gemini-2.5-flash`).

> **Local Architecture Note (Same-Origin Proxy):** For local development, `VITE_API_BASE_URL` should remain **blank** in `.env`. Vite automatically proxies `/api/*` from `http://localhost:5173` directly to `http://127.0.0.1:8000` on the same origin, eliminating cross-origin preflight failures (`OPTIONS 400 Bad Request` / `"Failed to fetch"`).

---

## Option 1 — One-Click Windows Launcher (`START_BRIEFREADY_V5.bat`)
Double-click **`START_BRIEFREADY_V5.bat`** (or run it from Command Prompt / PowerShell) inside the extracted `BriefReady_V5` folder:
```powershell
.\START_BRIEFREADY_V5.bat
```
Or via PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\START_BRIEFREADY.ps1
```
What `START_BRIEFREADY_V5.bat` automatically verifies before opening your browser:
1. Locates the project root even when the path contains spaces.
2. Uses `backend\.venv\Scripts\python.exe` (or creates a Python 3.12 / 3.11 `.venv` via `py -3.12` / `py -3.11`, avoiding Python 3.15).
3. Verifies dependencies without needlessly reinstalling every run.
4. Copies `.env.example` to `.env` if missing and runs `alembic upgrade head`.
5. Checks ports `8000` and `5173` safely without killing unrelated processes.
6. Waits for `http://127.0.0.1:8000/api/health` and `http://localhost:5173` to respond before opening **`http://localhost:5173`**.

---

## Option 2 — Exact Manual PowerShell Startup Commands

### Optional: Start Local Ollama (Live Free Local LLM)
```powershell
ollama serve
ollama pull gemma3:4b
```
*(Without Ollama or `GEMINI_API_KEY`, BriefReady automatically runs in transparent Deterministic + Pretrained Neural ONNX mode using `BAAI/bge-small-en-v1.5` and `cross-encoder/nli-deberta-v3-xsmall`.)*

### Terminal 1 — Backend (FastAPI + SQLite/PostgreSQL + ONNX Neural Stack)
```powershell
cd "C:\Users\Prasheeta Bang\Downloads\BriefReady_V5_FINAL_ROUND2_SUBMISSION\Source\BriefReady_V5\backend"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
*(If setting up `.venv` for the first time on Windows with multiple Python versions: `py -3.12 -m venv .venv`, then `.\.venv\Scripts\pip.exe install -r requirements.txt`.)*

Verify health & readiness: `http://127.0.0.1:8000/api/health` and `http://127.0.0.1:8000/api/ready`.

### Terminal 2 — Frontend (Vite React + Same-Origin `/api` Proxy)
```powershell
cd "C:\Users\Prasheeta Bang\Downloads\BriefReady_V5_FINAL_ROUND2_SUBMISSION\Source\BriefReady_V5\frontend"
npm.cmd run dev
```
*(First time only: run `npm.cmd install` before `npm.cmd run dev`. Using `npm.cmd` avoids Windows PowerShell `npm.ps1` execution policy blocks.)*

Open **`http://localhost:5173`** in your browser.

---

## Running V5 Verification Suites
```powershell
# Backend (60 automated tests across V1/V2 + V3 + V4 + AlignAI + V5 audit fixes)
cd backend
$env:DATABASE_URL="sqlite:///./_pytest_v5.db"
.\.venv\Scripts\python.exe -m pytest -v

# Dependency integrity check
.\.venv\Scripts\pip.exe check

# Alembic clean-DB 5-migration verification
$env:DATABASE_URL="sqlite:///./_alembic_v5_test.db"
.\.venv\Scripts\alembic.exe upgrade head

# Frontend TypeScript + production build & Vitest unit tests
cd frontend
npm run build
npx vitest run

# Full 9-Stage Real Chrome End-to-End Audit (includes CORS preflights, registration, AlignAI & backend restart persistence)
.\backend\.venv\Scripts\python.exe -u scripts\e2e_v5_real_browser_audit.py

# 50-Case Strict V5 Live Benchmark (Precision, Recall, F1 + AlignAI)
.\backend\.venv\Scripts\python.exe -u scripts\benchmark_v5_live.py
```
