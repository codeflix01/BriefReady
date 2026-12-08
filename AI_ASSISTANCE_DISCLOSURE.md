# AI Assistance & Component Reuse Disclosure

In accordance with hackathon integrity rules, Team Pookie provides full, transparent disclosure of AI assistance and reused components used during Round 2 development:

## Significant AI Engineering Assistance
- **AI Coding Assistant:** Google Antigravity (powered by Gemini) was used collaboratively to scaffold, implement, debug, and test the full-stack FastAPI backend, 11-agent AI orchestration pipeline, React/TypeScript frontend, automated Pytest/Vitest/Playwright test suites, evaluation harness, and documentation.
- **Human & Automated Verification:** All generated code was actively executed, debugged against real failures (e.g., EvidenceTrace token-overlap tuning, SQLAlchemy flush ordering, live Ollama LLM extraction merging, Vite TypeScript compilation, and two-browser Playwright E2E verification), and measured honestly. No test results, evaluation metrics, or screenshots were fabricated.

## Reused Components
- **Round 1 Proposal Reference:** Product vision, branding (`BriefReady` / Team Pookie), problem definition, worked cafe website example, and the headless Chromium HTML-to-PDF + OOXML DOCX report pipeline pattern were carried forward from Team Pookie's Round 1 submission (`BriefReady_Final_Round_1_Submission`).
- **Open-Source Frameworks:** Standard open-source libraries listed in `THIRD_PARTY_NOTICES.md` were used without modification.

## Model Training Disclosure
- **No Custom Model Fine-Tuning Claimed:** BriefReady does **not** claim to have fine-tuned or trained a custom neural model in Round 2. Real-time project adaptation is achieved transparently through structured requirement state, authorized project-scoped hybrid RAG memory, deterministic NLP/EvidenceTrace guardrails, and live LLM orchestration.
