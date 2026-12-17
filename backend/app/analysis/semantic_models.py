"""Optional, local ONNX embedding and NLI models. No implicit downloads."""

from __future__ import annotations

import asyncio
import json
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Protocol

import numpy as np


class SemanticUnavailable(RuntimeError):
    pass


class EmbeddingModel(Protocol):
    model_id: str
    async def embed(self, texts: list[str], deadline: float) -> np.ndarray: ...


class NLIModel(Protocol):
    model_id: str
    async def predict(self, pairs: list[tuple[str, str]], deadline: float) -> list[dict[str, float]]: ...


def cosine(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    if matrix.size == 0:
        return np.empty(0, dtype=np.float32)
    q = np.asarray(query, dtype=np.float32)
    m = np.asarray(matrix, dtype=np.float32)
    if q.ndim != 1 or m.ndim != 2 or m.shape[1] != q.shape[0]:
        raise SemanticUnavailable("Invalid embedding shape")
    qn = np.linalg.norm(q)
    mn = np.linalg.norm(m, axis=1)
    if not np.isfinite(q).all() or not np.isfinite(m).all() or qn == 0 or np.any(mn == 0):
        raise SemanticUnavailable("Invalid embedding values")
    return (m @ q) / (mn * qn)


class _Worker:
    """One CPU worker with a bounded queue and timeout-safe permit release."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="briefready-semantic")
        self._permit = threading.BoundedSemaphore(1)

    async def run(self, fn, deadline: float):
        if not self._permit.acquire(blocking=False):
            raise SemanticUnavailable("Semantic inference is busy")
        try:
            future = self._executor.submit(fn)
        except Exception:
            self._permit.release()
            raise
        future.add_done_callback(lambda _: self._permit.release())
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), timeout=deadline)
        except TimeoutError as exc:
            raise SemanticUnavailable("Semantic inference timed out") from exc


class _OnnxBase:
    def __init__(self, model_dir: str | Path, model_id: str, *, max_tokens: int = 512) -> None:
        self.directory = Path(model_dir)
        self.model_id = model_id
        self.max_tokens = max_tokens
        self._lock = threading.Lock()
        self._worker = _Worker()
        self._session = None
        self._tokenizer = None

    def _load(self):
        with self._lock:
            if self._session is not None:
                return self._session, self._tokenizer
            model_path = self.directory / "model.onnx"
            tokenizer_path = self.directory / "tokenizer.json"
            if not model_path.is_file() or not tokenizer_path.is_file():
                raise SemanticUnavailable(f"Local model files missing for {self.model_id}")
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as exc:
                raise SemanticUnavailable("Install requirements-semantic.txt for local verification") from exc
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            self._session = ort.InferenceSession(str(model_path), sess_options=options,
                                                 providers=["CPUExecutionProvider"])
            self._tokenizer = Tokenizer.from_file(str(tokenizer_path))
            return self._session, self._tokenizer

    def _feed(self, session, encodings):
        width = max(len(item.ids) for item in encodings)
        pad_id = (self._tokenizer.token_to_id("[PAD]") if self._tokenizer else None)
        if pad_id is None and self._tokenizer:
            pad_id = self._tokenizer.token_to_id("<pad>")
        ids = np.full((len(encodings), width), pad_id if pad_id is not None else 0, dtype=np.int64)
        mask = np.zeros_like(ids)
        types = np.zeros_like(ids)
        for row, item in enumerate(encodings):
            size = len(item.ids)
            ids[row, :size] = item.ids
            mask[row, :size] = item.attention_mask
            types[row, :size] = item.type_ids
        inputs = {}
        for item in session.get_inputs():
            if item.name == "input_ids":
                inputs[item.name] = ids
            elif item.name == "attention_mask":
                inputs[item.name] = mask
            elif item.name == "token_type_ids":
                inputs[item.name] = types
        if "input_ids" not in inputs:
            raise SemanticUnavailable("ONNX model has no input_ids")
        return inputs, mask


class OnnxEmbedding(_OnnxBase):
    def __init__(self, model_dir: str | Path, model_id: str, *, max_tokens: int = 256,
                 cache_size: int = 2048) -> None:
        super().__init__(model_dir, model_id, max_tokens=max_tokens)
        self._cache: OrderedDict[tuple[str, str], np.ndarray] = OrderedDict()
        self._cache_lock = threading.Lock()
        self.cache_size = cache_size

    async def embed(self, texts: list[str], deadline: float) -> np.ndarray:
        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        return await self._worker.run(lambda: self._embed(texts), deadline)

    def _embed(self, texts: list[str]) -> np.ndarray:
        session, tokenizer = self._load()
        unique = list(dict.fromkeys(texts))
        missing = []
        with self._cache_lock:
            for text in unique:
                if (self.model_id, text) not in self._cache:
                    missing.append(text)
        for start in range(0, len(missing), 16):
            batch = missing[start:start + 16]
            # Encode every word: long source segments are pooled from bounded chunks.
            chunks = []
            owners = []
            for text in batch:
                for chunk in _chunks(tokenizer, text, None, self.max_tokens):
                    chunks.append(tokenizer.encode(chunk))
                    owners.append(text)
            inputs, mask = self._feed(session, chunks)
            outputs = session.run(None, inputs)
            hidden = next((np.asarray(value) for value in outputs if np.asarray(value).ndim in {2, 3}), None)
            if hidden is None:
                raise SemanticUnavailable("Embedding model returned no vectors")
            vectors = ((hidden * mask[..., None]).sum(axis=1) / np.maximum(mask.sum(axis=1, keepdims=True), 1)
                       if hidden.ndim == 3 else hidden)
            grouped: dict[str, list[np.ndarray]] = {text: [] for text in batch}
            for owner, vector in zip(owners, vectors, strict=True):
                grouped[owner].append(np.asarray(vector, dtype=np.float32))
            with self._cache_lock:
                for text, pieces in grouped.items():
                    vector = np.mean(pieces, axis=0)
                    norm = np.linalg.norm(vector)
                    if not np.isfinite(vector).all() or norm == 0:
                        raise SemanticUnavailable("Embedding model returned invalid vectors")
                    self._cache[(self.model_id, text)] = vector / norm
                    self._cache.move_to_end((self.model_id, text))
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
        with self._cache_lock:
            return np.vstack([self._cache[(self.model_id, text)] for text in texts])


class OnnxNLI(_OnnxBase):
    def __init__(self, model_dir: str | Path, model_id: str, *, max_tokens: int = 512) -> None:
        super().__init__(model_dir, model_id, max_tokens=max_tokens)
        self._labels = None

    async def predict(self, pairs: list[tuple[str, str]], deadline: float) -> list[dict[str, float]]:
        if not pairs:
            return []
        return await self._worker.run(lambda: self._predict(pairs), deadline)

    def _predict(self, pairs: list[tuple[str, str]]) -> list[dict[str, float]]:
        session, tokenizer = self._load()
        if self._labels is None:
            config = json.loads((self.directory / "config.json").read_text(encoding="utf-8"))
            labels = {int(index): str(label).lower() for index, label in config["id2label"].items()}
            if set(labels.values()) != {"entailment", "contradiction", "neutral"}:
                raise SemanticUnavailable("NLI model labels are invalid")
            self._labels = labels
        expanded = []
        owners = []
        for index, (premise, hypothesis) in enumerate(pairs):
            for chunk in _chunks(tokenizer, premise, hypothesis, self.max_tokens):
                expanded.append((chunk, hypothesis))
                owners.append(index)
        all_scores: list[list[dict[str, float]]] = [[] for _ in pairs]
        for start in range(0, len(expanded), 16):
            batch = expanded[start:start + 16]
            encodings = [tokenizer.encode(premise, hypothesis) for premise, hypothesis in batch]
            inputs, _ = self._feed(session, encodings)
            logits = np.asarray(session.run(None, inputs)[0], dtype=np.float64)
            if logits.shape != (len(batch), 3) or not np.isfinite(logits).all():
                raise SemanticUnavailable("NLI model returned invalid scores")
            shifted = logits - logits.max(axis=1, keepdims=True)
            probabilities = np.exp(shifted) / np.exp(shifted).sum(axis=1, keepdims=True)
            for owner, row in zip(owners[start:start + 16], probabilities, strict=True):
                all_scores[owner].append({self._labels[index]: float(score) for index, score in enumerate(row)})
        # Contradiction in any chunk is retained. Entailment in one chunk may not
        # establish a claim needing several chunks; the aggregator sees neutral.
        return [({"contradiction": max(row["contradiction"] for row in chunks),
                  "entailment": min(row["entailment"] for row in chunks),
                  "neutral": max(row["neutral"] for row in chunks)} if len(chunks) > 1 else chunks[0])
                for chunks in all_scores]


def _chunks(tokenizer, premise: str, hypothesis: str | None, limit: int) -> list[str]:
    encode = lambda text: tokenizer.encode(text, hypothesis) if hypothesis is not None else tokenizer.encode(text)
    if len(encode(premise).ids) <= limit:
        return [premise]
    if hypothesis is not None and len(tokenizer.encode("", hypothesis).ids) >= limit:
        raise SemanticUnavailable("Hypothesis exceeds the model token limit")
    words = premise.split()
    result = []
    current = []
    for word in words:
        candidate = " ".join([*current, word])
        if len(encode(candidate).ids) > limit:
            if not current:
                raise SemanticUnavailable("A source token exceeds the model limit")
            result.append(" ".join(current))
            if len(encode(word).ids) > limit:
                raise SemanticUnavailable("A source token exceeds the model limit")
            current = [word]
        else:
            current.append(word)
    if current:
        result.append(" ".join(current))
    return result
