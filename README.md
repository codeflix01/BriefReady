# BriefReady

### Evidence-Backed AI Project Requirement Intelligence

**Better requirements. Clearer expectations. Better projects.**

## Live Public Deployment (Round 2)

- **Public Website:** https://briefready-flax.vercel.app
- **Public Backend API:** https://briefready-api-2hy9.onrender.com
- **Health Endpoint:** https://briefready-api-2hy9.onrender.com/api/health
- **AI Readiness Endpoint:** https://briefready-api-2hy9.onrender.com/api/ready
- **Deployment & Verification Report:** [FINAL_PUBLIC_DEPLOYMENT_REPORT.md](FINAL_PUBLIC_DEPLOYMENT_REPORT.md)

> **Live Production Stack:** Vercel (Hobby Free Tier) · Render Docker Free Tier (Singapore) · Neon PostgreSQL 18 (Singapore) · Live Groq LLM (`openai/gpt-oss-120b`, `used_fallback=false`) · Optimized Pretrained Neural NLI (`cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX, `nli_is_neural=true`) · Hosted Neural Embeddings (`gemini/gemini-embedding-001`, 384d, `embedding_is_neural=true`). If the free Render backend has been idle for >15 minutes, the first request may take ~30–50 seconds to wake up.

## Overview

BriefReady is an AI-powered requirement intelligence and collaborative project management platform designed for freelancers, customers and small teams.

It transforms informal, incomplete customer requests into structured, editable and evidence-backed project briefs while helping both parties establish a shared understanding before execution begins.

## Problem Statement

Freelancers frequently receive vague project requirements through messages and emails. Missing deadlines, unclear deliverables, undefined budgets and conflicting expectations can result in unnecessary revisions, scope creep and project delays.

BriefReady addresses this problem by separating confirmed requirements from ambiguity and missing decisions without presenting assumptions as facts.

## Core Features

### EvidenceTrace — Evidence-Backed Requirement Intelligence

- Confirmed, unclear and missing requirement classification.
- Exact source quotations and evidence verification.
- Tentative requirement and explicit exclusion detection.
- Semantic contradiction detection.
- Editable requirement classifications.
- Confirmed-only deliverables checklist.

### ClarityEngine — Adaptive Requirement Clarification

- Dynamically generated project-specific questions.
- Critical, High, Medium and Low priority classification.
- Priority explanations and affected deliverables.
- Answered and unanswered question tracking.
- Dynamic requirement readiness calculation.

### AlignAI — Expectation Alignment Intelligence

**Expectation Twin**

- Independent customer and freelancer perspectives.
- Private expectation drafts.
- Semantic expectation comparison.
- Alignment scoring and mismatch detection.

**AI Scope Mediator**

- Evidence-backed disagreement analysis.
- Neutral resolution suggestions.
- Mutual decision approval.

### BriefSync — Collaborative Project Workspace

- Secure project-specific customer invitations.
- Connected freelancer and customer dashboards.
- Editable and version-controlled project briefs.
- Mutual brief approval.
- AI-assisted execution planning.
- Task and milestone management.
- Shared progress tracking.
- Customer feedback and scope change requests.
- Automatic project synchronisation.

### Multimodal Requirement Intelligence

- Text and additional customer messages.
- Images and screenshots.
- PDF and Word documents.
- Audio recordings.
- Website reference links.
- Source-specific evidence attribution.

### BriefAI — Project-Aware Assistant

- Context-aware project assistance.
- Retrieval-augmented generation.
- Project-specific memory.
- Requirement and progress-related assistance.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| AI | Agentic AI, LLM, NLP, Neural NLI |
| Local LLM | Ollama, Gemma 3 4B |
| Semantic Intelligence | BGE Embeddings, DeBERTa NLI |
| Retrieval | Hybrid RAG, BM25, Reciprocal Rank Fusion |
| Document Intelligence | RapidOCR, document extraction, Whisper-based transcription |
| Database | SQLite, PostgreSQL, SQLAlchemy, Alembic |
| Authentication | JWT, Argon2 |
| Testing | Pytest, Vitest, Playwright |
| Deployment | Docker, Vercel and Render configurations |

## System Architecture

Customer Request and Supporting Materials

↓  

Multimodal Source Processing

↓  

AI Requirement Extraction

↓  

EvidenceTrace Verification

↓  

ClarityEngine Clarification

↓  

AlignAI Expectation Comparison

↓  

Editable Project Brief and Mutual Approval

↓  

BriefSync Execution and Collaboration

## Run Locally

### Prerequisites

- Python 3.12
- Node.js and npm
- Ollama for local LLM inference
- Git

### Clone Repository

```bash
git clone https://github.com/codeflix01/BriefReady.git
cd BriefReady
```

### Environment Configuration

Copy `.env.example` to `.env` and configure the supported AI provider.

For local inference, use Ollama with Gemma 3 4B.

### Backend

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend

Open a separate terminal from the project root.

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

### Local Application

- Frontend: http://localhost:5173
- Backend: http://127.0.0.1:8000
- API Documentation: http://127.0.0.1:8000/docs

## Testing and Evaluation

BriefReady includes automated backend tests, frontend tests, browser regression tests, held-out AI evaluation datasets and collaborative workflow verification.

Detailed implementation evidence, historical benchmarks, regression reports and known limitations are available in the repository.

Historical evaluation results should not be interpreted as guarantees of universal AI accuracy.

## Responsible AI and Security

- Evidence-backed requirement verification.
- Human oversight of AI-generated decisions.
- Project-specific access permissions.
- Private expectation drafts.
- Version-specific mutual approval.
- Explicit uncertainty handling.
- Fallback processing when live inference is unavailable.

## Known Limitations

AI-generated interpretations may occasionally require human clarification. Model availability and processing speed depend on deployment resources. Execution progress is calculated from registered project tasks.

## Round 3 Roadmap

### BriefDNA

A living project knowledge graph connecting requirements, evidence, decisions, dependencies and approved scope through GraphRAG.

### Scope Simulator

An isolated what-if simulation engine for evaluating the potential impact of proposed scope changes before approval.

### DoneProof

An evidence-backed delivery verification system that evaluates submitted outputs against mutually approved deliverables and acceptance criteria.

These capabilities are planned improvements and are not represented as completed functionality.

## Team Pookie

| Team Member | Responsibility |
|---|---|
| Prasheeta Bang | Backend Development, Testing and Integration |
| Shreyas Warghude | AI Integration |
| Pravarchu Thool | Frontend and UI Integration |

## Hackathon Submission

**CodeAstra India — Round 2: The Build**

BriefReady was developed to reduce requirement ambiguity, prevent scope misunderstandings and improve transparency between freelancers and customers.

## Acknowledgements

The project uses open-source technologies, pretrained AI models and AI-assisted development tools. Supporting disclosures, evaluation reports and third-party notices are included in the repository.

---

**BriefReady — Agree on what needs to be built before the building begins.**
