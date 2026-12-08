# Third-Party Open-Source Notices — BriefReady V3

BriefReady V3 uses the following open-source libraries, pretrained models, and fonts in compliance with their respective licences (zero paid API dependencies required):

## Pretrained Neural Models & Local Inference (Open-Source / Free)
- **BAAI/bge-small-en-v1.5** via `Xenova/bge-small-en-v1.5` ONNX (MIT Licence) — 384-dim pretrained neural semantic embeddings for Hybrid RAG, decision-state matching, and conflict/scope-change similarity
- **cross-encoder/nli-deberta-v3-xsmall** via `Xenova/nli-deberta-v3-xsmall` ONNX (MIT Licence) — 3-class Natural Language Inference (Entailment / Neutral / Contradiction) for EvidenceTrace & DecisionState verification
- **RapidOCR (`rapidocr-onnxruntime`, PaddleOCR v4 ONNX)** (Apache-2.0 Licence) — Local OCR for PNG/JPG screenshots and scanned image-only PDFs
- **Ollama** (MIT Licence) + **Qwen2.5-3B** (Apache-2.0 Licence) / **Gemma 3 4B** (Gemma Terms of Use) — Optional local live LLM execution (zero API cost)

## Backend (Python)
- **FastAPI** (MIT Licence) & **Uvicorn** (BSD-3-Clause Licence)
- **SQLAlchemy 2.0** (MIT Licence) & **Alembic** (MIT Licence)
- **Pydantic v2 / pydantic-settings** (MIT Licence)
- **onnxruntime** (MIT Licence), **tokenizers** (Apache-2.0), **huggingface-hub** (Apache-2.0)
- **rank-bm25** (Apache-2.0), **scikit-learn**, **NumPy**, **SciPy** (BSD-3-Clause)
- **NetworkX** (BSD-3-Clause Licence) — Directed Acyclic Graph (DAG) validation for dynamic execution task dependencies
- **argon2-cffi** (MIT Licence) & **PyJWT** (MIT Licence)
- **HTTPX** (BSD-3-Clause Licence)
- **PyMuPDF (`pymupdf`)** (AGPL-3.0 / Commercial dual licence) & **python-docx** (MIT Licence) & **Pillow** (MIT-CMU)
- **Pytest** (MIT) & **Playwright** (Apache-2.0)

## Frontend (TypeScript / JavaScript)
- **React 19 & React DOM** (MIT), **Vite 6** (MIT), **Tailwind CSS 4** (MIT), **React Router 7** (MIT)
- **TanStack Query** (MIT), **Framer Motion** (MIT), **Recharts** (MIT), **Lucide React** (ISC)
- **Vitest & Testing Library** (MIT)
- **Space Grotesk & DM Sans Fonts** (SIL Open Font Licence 1.1)

## Infrastructure
- **PostgreSQL + pgvector** (PostgreSQL Licence) — Production persistent vector database with SQLite local development fallback
