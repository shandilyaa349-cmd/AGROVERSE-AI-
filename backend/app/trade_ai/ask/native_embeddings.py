"""Opt-in offline embeddings for ASK.

For GGUF, the caller must supply a trusted SHA-256 for the exact weights used to build
the index and reference vectors from that index's original embedder. The ASK
fingerprint alone identifies configuration, not model weights. Reference checks
are a compatibility smoke test and do not establish artifact provenance.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.ask_embeddings import EmbeddingProviderError

DIMENSIONS = 768


def model_directory_digest(path: Path) -> str:
    """Hash relative names and contents of a standalone, immutable model directory."""
    if not path.is_dir() or path.is_symlink():
        raise EmbeddingProviderError("A local model directory is required")
    records = []
    try:
        for file in sorted(path.rglob("*")):
            if file.is_symlink():
                raise EmbeddingProviderError("Model directory must not contain symlinks")
            if file.is_file():
                with file.open("rb") as handle:
                    digest = hashlib.file_digest(handle, "sha256").hexdigest()
                records.append((file.relative_to(path).as_posix(), digest))
    except OSError as exc:
        raise EmbeddingProviderError("Cannot read local model directory") from exc
    if not records:
        raise EmbeddingProviderError("Local model directory is empty")
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest()


class LocalSentenceEmbeddings:
    """CPU-only multilingual Sentence Transformers in a new, content-addressed space.

    The directory must be a trusted, complete local snapshot of
    sentence-transformers/paraphrase-multilingual-mpnet-base-v2. No downloads occur here.
    """

    def __init__(self, *, model_path: Path, artifact_sha256: str) -> None:
        path = Path(model_path)
        if len(artifact_sha256) != 64 or any(c not in "0123456789abcdef" for c in artifact_sha256):
            raise EmbeddingProviderError("A trusted artifact SHA-256 is required")
        if model_directory_digest(path) != artifact_sha256:
            raise EmbeddingProviderError("Local model artifact digest mismatch")
        try:
            versions = {name: importlib.metadata.version(name) for name in
                        ("sentence-transformers", "transformers", "torch", "tokenizers", "numpy")}
            runtime = importlib.import_module("sentence_transformers")
            self._model = runtime.SentenceTransformer(
                str(path.resolve()), device="cpu", local_files_only=True, trust_remote_code=False,
                model_kwargs={"use_safetensors": True},
            )
            self._model.max_seq_length = 128
            if self._model.get_sentence_embedding_dimension() != DIMENSIONS:
                raise EmbeddingProviderError("Local model must produce 768 dimensions")
        except EmbeddingProviderError:
            raise
        except Exception as exc:
            raise EmbeddingProviderError("Local Sentence Transformers runtime could not load the model") from exc
        identity = {"format": "sentence-transformers-cpu-v1", "artifact": artifact_sha256,
                    "max_seq_length": 128, "normalize": True, "versions": versions}
        self._fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self._lock = threading.Lock()

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            with self._lock:
                result = self._model.encode(texts, batch_size=8, normalize_embeddings=True,
                                            convert_to_numpy=True, show_progress_bar=False)
            if len(result) != len(texts):
                raise EmbeddingProviderError("Local runtime returned an incorrect vector count")
            return [_vector(row.tolist()) for row in result]
        except EmbeddingProviderError:
            raise
        except Exception as exc:
            raise EmbeddingProviderError("Local embedding inference failed") from exc


@dataclass(frozen=True)
class ReferenceEmbedding:
    """An original input and its trusted vector and stored ASK fingerprint."""

    text: str
    vector: tuple[float, ...]
    fingerprint: str


def _vector(values: Any) -> list[float]:
    if not isinstance(values, (list, tuple)) or len(values) != DIMENSIONS:
        raise EmbeddingProviderError(f"Native embeddings must have {DIMENSIONS} dimensions")
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in values):
        raise EmbeddingProviderError("Native embedding contains non-numeric values")
    try:
        result = [float(value) for value in values]
    except (ValueError, OverflowError) as exc:
        raise EmbeddingProviderError("Native embedding contains invalid values") from exc
    if not all(math.isfinite(value) for value in result) or not any(result):
        raise EmbeddingProviderError("Native embedding contains non-finite or zero values")
    return result


def _matches(actual: list[float], expected: list[float]) -> bool:
    # Check magnitude as well as direction to catch pooling/normalization changes.
    return all(math.isclose(a, b, rel_tol=1e-3, abs_tol=1e-4) for a, b in zip(actual, expected, strict=True))


class NativeEmbeddings:
    """Load an explicitly supplied local GGUF only after checking index provenance.

    No model registry, download API, network endpoint or fallback is used. The
    optional ``llama_cpp`` package must already be installed. The fingerprint
    is available only after reference verification succeeds.
    """

    def __init__(
        self, *, model_path: Path, artifact_sha256: str, index_fingerprint: str,
        references: tuple[ReferenceEmbedding, ...],
    ) -> None:
        if len(index_fingerprint) != 64 or any(c not in "0123456789abcdef" for c in index_fingerprint):
            raise EmbeddingProviderError("A valid existing index fingerprint is required")
        if len({ref.text for ref in references if ref.text.strip()}) < 2:
            raise EmbeddingProviderError("At least two distinct reference texts are required")
        for ref in references:
            if ref.fingerprint != index_fingerprint:
                raise EmbeddingProviderError("Reference index fingerprint mismatch")
            _vector(ref.vector)
        if len(artifact_sha256) != 64 or any(c not in "0123456789abcdef" for c in artifact_sha256):
            raise EmbeddingProviderError("A trusted artifact SHA-256 is required")
        path = Path(model_path)
        if not path.is_file() or path.suffix.lower() != ".gguf":
            raise EmbeddingProviderError("A local GGUF model file is required")
        try:
            with path.open("rb") as model_file:
                digest = hashlib.file_digest(model_file, "sha256").hexdigest()
        except OSError as exc:
            raise EmbeddingProviderError("Cannot read local model") from exc
        if digest != artifact_sha256:
            raise EmbeddingProviderError("Local model artifact digest mismatch")
        try:
            self._lock = threading.Lock()
            llama_cpp = importlib.import_module("llama_cpp")
            self._model = llama_cpp.Llama(
                model_path=str(path.resolve()), embedding=True, n_gpu_layers=0,
                pooling_type=llama_cpp.LLAMA_POOLING_TYPE_MEAN, verbose=False,
            )
        except Exception as exc:
            raise EmbeddingProviderError("Local GGUF runtime is unavailable or could not load the model") from exc
        try:
            vectors = self.embed_texts([ref.text for ref in references])
            if not all(_matches(actual, _vector(ref.vector)) for actual, ref in zip(vectors, references, strict=True)):
                raise EmbeddingProviderError("Local model does not match the existing index embedding space")
        except Exception:
            self.close()
            raise
        self._fingerprint = index_fingerprint

    @property
    def fingerprint(self) -> str:
        """The verified existing ASK index fingerprint."""
        return self._fingerprint

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            # llama.cpp owns mutable inference state shared by the configured singleton.
            with self._lock:
                response = self._model.create_embedding(input=texts)
            data = response["data"]
            if not isinstance(data, list) or len(data) != len(texts):
                raise EmbeddingProviderError("Native runtime returned an incorrect vector count")
            by_index = {}
            for item in data:
                index = item["index"]
                if type(index) is not int or not 0 <= index < len(texts) or index in by_index:
                    raise EmbeddingProviderError("Native runtime returned invalid vector indices")
                by_index[index] = _vector(item["embedding"])
            return [by_index[index] for index in range(len(texts))]
        except EmbeddingProviderError:
            raise
        except Exception as exc:
            raise EmbeddingProviderError("Native embedding inference failed") from exc

    def close(self) -> None:
        with self._lock:
            self._model.close()


_configured: NativeEmbeddings | LocalSentenceEmbeddings | None = None
_configured_lock = threading.Lock()


def configured_embeddings() -> NativeEmbeddings | LocalSentenceEmbeddings:
    """Load an operator-owned compatibility manifest. Never infer an index identity."""
    global _configured
    with _configured_lock:
        if _configured is not None:
            return _configured
        manifest = os.getenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST", "")
        if not manifest:
            raise EmbeddingProviderError("Native embedding compatibility manifest is required")
        try:
            path = Path(manifest).resolve()
            with path.open("rb") as handle:
                content = handle.read(2 * 1024 * 1024 + 1)
            if len(content) > 2 * 1024 * 1024:
                raise ValueError("manifest too large")
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError("manifest must be an object")
            backend = data.get("backend", "gguf")
            if backend == "sentence_transformers":
                _configured = LocalSentenceEmbeddings(
                    model_path=path.parent / data["model_path"], artifact_sha256=data["artifact_sha256"],
                )
                return _configured
            if backend != "gguf":
                raise ValueError("unknown native embedding backend")
            refs = tuple(ReferenceEmbedding(r["text"], tuple(r["vector"]), r["fingerprint"])
                         for r in data["references"])
            _configured = NativeEmbeddings(model_path=(path.parent / data["model_path"]).resolve(),
                artifact_sha256=data["artifact_sha256"], index_fingerprint=data["index_fingerprint"],
                references=refs)
            return _configured
        except EmbeddingProviderError:
            raise
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise EmbeddingProviderError("Invalid native embedding compatibility manifest") from exc
