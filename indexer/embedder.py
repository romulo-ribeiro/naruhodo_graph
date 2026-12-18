"""Pinned multilingual text encoder (intfloat/multilingual-e5-large via fastembed ONNX)."""

from __future__ import annotations

import struct
from typing import Iterable, Protocol

import numpy as np


DEFAULT_EMBED_MODEL = "intfloat/multilingual-e5-large"
DEFAULT_EMBED_DIM = 1024


class Embedder(Protocol):
    model_name: str
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, query: str) -> list[float]: ...


def pack_f32(vec: Iterable[float]) -> bytes:
    arr = list(vec)
    return struct.pack(f"<{len(arr)}f", *arr)


class FastEmbedMultilingual:
    """CPU-friendly ONNX multilingual encoder using asymmetric E5 prefixes."""

    def __init__(self, model_name: str = DEFAULT_EMBED_MODEL) -> None:
        from fastembed import TextEmbedding

        self.model_name = model_name
        self._is_e5 = "e5" in model_name.casefold()
        self._model = TextEmbedding(model_name=model_name)
        sample = next(self._model.embed(["query: teste"]))
        self.dim = int(len(sample))

    def _normalize(self, vec: np.ndarray) -> list[float]:
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        return vec.astype(np.float32).tolist()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prefixed = [f"passage: {t}" for t in texts] if self._is_e5 else texts
        return [self._normalize(np.asarray(v, dtype=np.float32)) for v in self._model.embed(prefixed)]

    def embed_query(self, query: str) -> list[float]:
        text = f"query: {query}" if self._is_e5 else query
        vec = next(self._model.embed([text]))
        return self._normalize(np.asarray(vec, dtype=np.float32))
