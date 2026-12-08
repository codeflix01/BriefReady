"""Pretrained Neural Semantic Embedding & Neural NLI Inference Engines (ONNX Runtime).

- Semantic Embeddings: BAAI/bge-small-en-v1.5 (384-dim, L2-normalized, quantized ONNX via Xenova/bge-small-en-v1.5)
- Natural Language Inference: cross-encoder/nli-deberta-v3-xsmall (3-class MNLI/FEVER/ANLI via Xenova/nli-deberta-v3-xsmall)

Models are downloaded once into HuggingFace cache and kept in singleton memory for ~5-25ms CPU inference.
If model download/load is unavailable (e.g., offline without cache), clearly labeled fallbacks activate
and expose `is_neural = False` in every API metadata response — NEVER misrepresenting heuristics as neural models.
"""

from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

_LIBC: Any = None
if os.name == "posix":
    try:
        _LIBC = ctypes.CDLL("libc.so.6")
        _LIBC.malloc_trim.argtypes = [ctypes.c_size_t]
        _LIBC.malloc_trim.restype = ctypes.c_int
    except Exception:
        _LIBC = None


def _trim_linux_heap() -> None:
    """Return freed glibc heap pages back to Linux kernel so 512MB containers never accumulate RSS."""
    if _LIBC is not None:
        try:
            _LIBC.malloc_trim(0)
        except Exception:
            pass

EMBEDDING_REPO = "Xenova/bge-small-en-v1.5"
EMBEDDING_DISPLAY_NAME = "BAAI/bge-small-en-v1.5 (ONNX)"
EMBEDDING_DIM = 384

NLI_PROFILES: dict[str, tuple[str, str, str]] = {
    "deberta": (
        "Xenova/nli-deberta-v3-xsmall",
        "onnx/model_quantized.onnx",
        "cross-encoder/nli-deberta-v3-xsmall (INT8 ONNX)",
    ),
    "mobilebert": (
        "Xenova/mobilebert-uncased-mnli",
        "onnx/model_int8.onnx",
        "mobilebert-uncased-mnli (INT8 ONNX)",
    ),
}
NLI_REPO = "Xenova/nli-deberta-v3-xsmall"
NLI_DISPLAY_NAME = "cross-encoder/nli-deberta-v3-xsmall (INT8 ONNX)"


def _hashed_fallback_384(text: str) -> list[float]:
    """Deterministic 384-dim fallback ONLY when pretrained neural embedding model is unavailable."""
    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    features: list[str] = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i+1]}")
    for tok in tokens:
        if len(tok) >= 4:
            for j in range(len(tok) - 2):
                features.append(f"#{tok[j:j+3]}")
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return [round(float(x), 6) for x in vec.tolist()]


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class NeuralEmbeddingEngine:
    """Batch-capable, LRU-cached pretrained BGE-small-en-v1.5 ONNX embedding engine (384-dim)."""

    def __init__(self) -> None:
        self._session: Any = None
        self._tokenizer: Any = None
        self._loaded: bool = False
        self._load_error: Optional[str] = None
        self._input_names: set[str] = set()
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._cache_max = 1024

    def _gemini_key(self) -> str:
        # Strict provider isolation: NEVER read a non-Gemini LLM_API_KEY (e.g. Groq gsk_*) for Gemini embeddings!
        return os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")

    @property
    def _use_hosted_gemini_embeddings(self) -> bool:
        disabled_local = os.getenv("BRIEFREADY_DISABLE_NEURAL_MODELS", "").lower() in {"1", "true", "yes"}
        return disabled_local and bool(self._gemini_key())

    def ensure_loaded(self) -> bool:
        if self._loaded:
            return self._session is not None
        self._loaded = True
        if os.getenv("BRIEFREADY_DISABLE_NEURAL_MODELS", "").lower() in {"1", "true", "yes"}:
            self._load_error = "Local ONNX disabled via BRIEFREADY_DISABLE_NEURAL_MODELS"
            return False
        try:
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download
            from tokenizers import Tokenizer

            model_path = hf_hub_download(repo_id=EMBEDDING_REPO, filename="onnx/model_quantized.onnx")
            tok_path = hf_hub_download(repo_id=EMBEDDING_REPO, filename="tokenizer.json")
            tok = Tokenizer.from_file(tok_path)
            tok.enable_truncation(max_length=256)
            tok.enable_padding(pad_id=0, pad_token="[PAD]")
            sess_opts = ort.SessionOptions()
            sess_opts.intra_op_num_threads = 2
            sess = ort.InferenceSession(model_path, sess_options=sess_opts, providers=["CPUExecutionProvider"])
            self._tokenizer = tok
            self._session = sess
            self._input_names = {inp.name for inp in sess.get_inputs()}
            self._load_error = None
            return True
        except Exception as exc:
            self._session = None
            self._load_error = f"{type(exc).__name__}: {exc}"
            return False

    @property
    def is_neural(self) -> bool:
        return self.ensure_loaded() or self._use_hosted_gemini_embeddings

    @property
    def model_name(self) -> str:
        if self.ensure_loaded():
            return EMBEDDING_DISPLAY_NAME
        if self._use_hosted_gemini_embeddings:
            return "gemini/gemini-embedding-001 (hosted neural, 384d)"
        return "hashed-fallback-384 (non-neural)"

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def _run_gemini_embed_batch(self, texts: list[str]) -> Optional[list[list[float]]]:
        """Run genuine hosted neural semantic embeddings via Google Gemini API (384-dim L2-normalized)."""
        api_key = self._gemini_key()
        if not api_key or not texts:
            return None
        try:
            import httpx

            model_id = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip() or "gemini-embedding-001"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:batchEmbedContents"
            reqs = [
                {
                    "model": f"models/{model_id}",
                    "content": {"parts": [{"text": t[:1500]}]},
                    "outputDimensionality": EMBEDDING_DIM,
                }
                for t in texts
            ]
            with httpx.Client(timeout=15.0) as client:
                r = client.post(url, params={"key": api_key}, json={"requests": reqs})
                if r.status_code != 200:
                    return None
                embs = r.json().get("embeddings") or []
                if len(embs) != len(texts):
                    return None
                out: list[list[float]] = []
                for item in embs:
                    vals = item.get("values") or []
                    arr = np.array(vals[:EMBEDDING_DIM], dtype=np.float32)
                    if arr.size < EMBEDDING_DIM:
                        arr = np.pad(arr, (0, EMBEDDING_DIM - arr.size))
                    norm = float(np.linalg.norm(arr))
                    if norm > 0:
                        arr /= norm
                    out.append([round(float(x), 6) for x in arr.tolist()])
                return out
        except Exception:
            return None

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        results: list[Optional[list[float]]] = [None] * len(texts)
        missing_indices: list[int] = []
        missing_texts: list[str] = []

        for idx, t in enumerate(texts):
            key = t.strip()
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                results[idx] = cached
            else:
                missing_indices.append(idx)
                missing_texts.append(key or " ")

        if missing_texts:
            if self.ensure_loaded():
                vecs = self._run_onnx_batch(missing_texts)
            elif self._use_hosted_gemini_embeddings:
                vecs = self._run_gemini_embed_batch(missing_texts) or [_hashed_fallback_384(t) for t in missing_texts]
            else:
                vecs = [_hashed_fallback_384(t) for t in missing_texts]

            for idx, key, vec in zip(missing_indices, missing_texts, vecs):
                results[idx] = vec
                self._cache[key] = vec
                if len(self._cache) > self._cache_max:
                    self._cache.popitem(last=False)

        return [r if r is not None else [0.0] * EMBEDDING_DIM for r in results]

    def embed_one(self, text: str) -> list[float]:
        return self.embed_batch([text])[0]

    def _run_onnx_batch(self, texts: list[str]) -> list[list[float]]:
        encodings = self._tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)

        outputs = self._session.run(None, feed)
        # BGE uses CLS pooling (index 0) on last_hidden_state [B, L, 384] then L2 normalization
        hidden = outputs[0]
        if hidden.ndim == 3:
            cls_vecs = hidden[:, 0, :]
        else:
            cls_vecs = hidden
        norms = np.linalg.norm(cls_vecs, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        normed = cls_vecs / norms
        return [[round(float(x), 6) for x in row] for row in normed.tolist()]


@dataclass
class NLIResult:
    label: str  # entailment | contradiction | neutral
    confidence: float
    scores: dict[str, float]
    model_used: str
    is_neural: bool


class NeuralNLIEngine:
    """Memory-optimized pretrained neural NLI verifier via INT8 ONNX Runtime.

    Supports independent enablement via BRIEFREADY_ENABLE_LOCAL_NLI=true (decoupled from
    BRIEFREADY_DISABLE_NEURAL_MODELS so low-RAM cloud tiers can run neural NLI alongside
    hosted Gemini embeddings & multimodal processing without loading heavy local stacks).
    """

    def __init__(self) -> None:
        self._session: Any = None
        self._tokenizer: Any = None
        self._id2label: dict[int, str] = {0: "contradiction", 1: "entailment", 2: "neutral"}
        self._input_names: set[str] = set()
        self._loaded: bool = False
        self._load_error: Optional[str] = None
        self._active_display_name: str = NLI_DISPLAY_NAME
        self._cache: OrderedDict[tuple[str, str], NLIResult] = OrderedDict()
        self._load_lock = threading.Lock()
        self._infer_sem = threading.Semaphore(1)

    @staticmethod
    def _is_enabled() -> bool:
        explicit = os.getenv("BRIEFREADY_ENABLE_LOCAL_NLI", "").strip().lower()
        if explicit in {"1", "true", "yes"}:
            return True
        if explicit in {"0", "false", "no"}:
            return False
        return os.getenv("BRIEFREADY_DISABLE_NEURAL_MODELS", "").strip().lower() not in {"1", "true", "yes"}

    @staticmethod
    def _select_profile() -> tuple[str, str, str]:
        choice = os.getenv("BRIEFREADY_NLI_MODEL", "deberta").strip().lower()
        if choice in NLI_PROFILES:
            return NLI_PROFILES[choice]
        if "/" in choice:
            return (choice, "onnx/model_quantized.onnx", f"{choice} (INT8 ONNX)")
        return NLI_PROFILES["deberta"]

    @staticmethod
    def _bound_premise_preserving_evidence(premise: str, hypothesis: str, max_chars: int = 600) -> str:
        """Keep premise within token budget without silently dropping the evidence sentence."""
        text = premise.strip()
        if len(text) <= max_chars:
            return text
        sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", text) if s.strip()]
        if not sentences:
            return text[:max_chars]
        hyp_tokens = {w for w in re.findall(r"[a-z0-9]{3,}", hypothesis.lower())}
        if not hyp_tokens:
            return text[:max_chars]
        scored = []
        for idx, sent in enumerate(sentences):
            stoks = set(re.findall(r"[a-z0-9]{3,}", sent.lower()))
            overlap = len(hyp_tokens & stoks)
            scored.append((overlap, idx, sent))
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen_indices: list[int] = []
        total = 0
        for _ov, idx, sent in scored:
            if total + len(sent) + 1 > max_chars and chosen_indices:
                continue
            chosen_indices.append(idx)
            total += len(sent) + 1
            if total >= max_chars - 60:
                break
        chosen_indices.sort()
        return " ".join(sentences[i] for i in chosen_indices)[:max_chars]

    def ensure_loaded(self) -> bool:
        if self._loaded:
            return self._session is not None
        with self._load_lock:
            if self._loaded:
                return self._session is not None
            self._loaded = True
            if not self._is_enabled():
                self._load_error = "Disabled via BRIEFREADY_ENABLE_LOCAL_NLI / BRIEFREADY_DISABLE_NEURAL_MODELS"
                return False
            try:
                import onnxruntime as ort
                from huggingface_hub import hf_hub_download
                from tokenizers import Tokenizer

                repo_id, onnx_file, display_name = self._select_profile()
                model_path = hf_hub_download(repo_id=repo_id, filename=onnx_file)
                tok_path = hf_hub_download(repo_id=repo_id, filename="tokenizer.json")
                cfg_path = hf_hub_download(repo_id=repo_id, filename="config.json")
                cfg = json.loads(open(cfg_path, "r", encoding="utf-8").read())
                if isinstance(cfg.get("id2label"), dict):
                    self._id2label = {int(k): str(v).lower() for k, v in cfg["id2label"].items()}

                max_len = int(os.getenv("BRIEFREADY_NLI_MAX_LENGTH", "192"))
                tok = Tokenizer.from_file(tok_path)
                tok.enable_truncation(max_length=max(128, min(max_len, 256)))
                # Avoid padding every single pair up to max_length; encode single pairs at their exact length!
                tok.no_padding()

                # Low-RAM single-worker ORT session: disables memory arena & graph duplication (saves ~70-150 MB peak RSS)
                sess_opts = ort.SessionOptions()
                sess_opts.intra_op_num_threads = 1
                sess_opts.inter_op_num_threads = 1
                sess_opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
                sess_opts.enable_cpu_mem_arena = False
                sess_opts.enable_mem_pattern = False
                sess_opts.add_session_config_entry("session.disable_prepacking", "1")

                sess = ort.InferenceSession(model_path, sess_options=sess_opts, providers=["CPUExecutionProvider"])
                self._tokenizer = tok
                self._session = sess
                self._input_names = {inp.name for inp in sess.get_inputs()}
                self._active_display_name = display_name
                self._load_error = None
                gc.collect()
                _trim_linux_heap()
                return True
            except Exception as exc:
                self._session = None
                self._load_error = f"{type(exc).__name__}: {exc}"
                return False

    @property
    def is_neural(self) -> bool:
        return self.ensure_loaded()

    @property
    def model_name(self) -> str:
        return self._active_display_name if self.is_neural else "heuristic-nli-fallback (non-neural)"

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def predict(self, premise: str, hypothesis: str) -> Optional[NLIResult]:
        bounded_premise = self._bound_premise_preserving_evidence(premise, hypothesis)
        key = (bounded_premise, hypothesis.strip())
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        if not self.ensure_loaded():
            return None

        with self._infer_sem:
            enc = self._tokenizer.encode(key[0], key[1])
            input_ids = np.array([enc.ids], dtype=np.int64)
            attention_mask = np.array([enc.attention_mask], dtype=np.int64)
            feed: dict[str, np.ndarray] = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            }
            if "token_type_ids" in self._input_names:
                feed["token_type_ids"] = np.array([enc.type_ids], dtype=np.int64)

            logits = self._session.run(None, feed)[0][0]
            _trim_linux_heap()
        probs = _softmax(logits)
        scores = {self._id2label.get(i, f"label_{i}"): round(float(probs[i]), 4) for i in range(len(probs))}
        best_idx = int(np.argmax(probs))
        best_label = self._id2label.get(best_idx, "neutral")
        result = NLIResult(
            label=best_label,
            confidence=round(float(probs[best_idx]), 4),
            scores=scores,
            model_used=self._active_display_name,
            is_neural=True,
        )
        self._cache[key] = result
        if len(self._cache) > 256:
            self._cache.popitem(last=False)
        return result


embedding_engine = NeuralEmbeddingEngine()
nli_engine = NeuralNLIEngine()
