"""Offline contract tests using synthetic model bytes and vectors."""

import hashlib
import io
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.services.ask_embeddings import EmbeddingProviderError
from app.trade_ai.ask import native_embeddings as native

FINGERPRINT = "a" * 64
MODEL_BYTES = b"synthetic GGUF fixture"
DIGEST = hashlib.sha256(MODEL_BYTES).hexdigest()
VECTOR = (0.25,) * native.DIMENSIONS
REFERENCES = tuple(native.ReferenceEmbedding(text, VECTOR, FINGERPRINT) for text in ("rice", "wheat"))


@pytest.fixture
def runtime(monkeypatch):
    state = SimpleNamespace(closed=False, loads=[], response=None)

    class LocalPath:
        suffix = ".gguf"

        def is_file(self):
            return True

        def open(self, mode):
            assert mode == "rb"
            return io.BytesIO(MODEL_BYTES)

        def resolve(self):
            return self

        def __str__(self):
            return "local.gguf"

    class Model:
        def __init__(self, **kwargs):
            state.loads.append(kwargs)

        def create_embedding(self, *, input):
            if state.response is not None:
                return state.response
            return {"data": [{"index": i, "embedding": list(VECTOR if input[i] != "b" else (0.5,) * 768)}
                             for i in reversed(range(len(input)))]}

        def close(self):
            state.closed = True

    monkeypatch.setattr(native, "Path", lambda _: LocalPath())
    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(Llama=Model, LLAMA_POOLING_TYPE_MEAN=1))
    return state


def make_adapter(**overrides):
    options = dict(model_path="local.gguf", artifact_sha256=DIGEST,
                   index_fingerprint=FINGERPRINT, references=REFERENCES)
    options.update(overrides)
    return native.NativeEmbeddings(**options)


def test_verified_local_model_preserves_index_identity_and_order(runtime):
    adapter = make_adapter()
    assert adapter.fingerprint == FINGERPRINT
    assert adapter.embed_texts(["a", "b"]) == [list(VECTOR), [0.5] * 768]
    assert adapter.embed_texts([]) == []
    assert runtime.loads == [dict(model_path="local.gguf", embedding=True, n_gpu_layers=0,
                                  pooling_type=1, verbose=False)]
    adapter.close()
    assert runtime.closed


@pytest.mark.parametrize("overrides", [
    {"artifact_sha256": "b" * 64},
    {"artifact_sha256": "invalid"},
    {"index_fingerprint": "b" * 64},
    {"index_fingerprint": "invalid"},
    {"references": REFERENCES[:1]},
    {"references": (native.ReferenceEmbedding("rice", (0.1,), FINGERPRINT), REFERENCES[1])},
])
def test_invalid_provenance_fails_before_loading(runtime, overrides):
    with pytest.raises(EmbeddingProviderError):
        make_adapter(**overrides)
    assert not runtime.loads


def test_same_dimensions_different_space_rejected_and_closed(runtime):
    other = native.ReferenceEmbedding("wheat", (0.5,) * native.DIMENSIONS, FINGERPRINT)
    with pytest.raises(EmbeddingProviderError, match="does not match"):
        make_adapter(references=(REFERENCES[0], other))
    assert runtime.closed


@pytest.mark.parametrize("vector", [[], [float("nan")] * 768, [0.0] * 768, ["1"] * 768])
def test_invalid_runtime_vectors_fail_closed(runtime, vector):
    runtime.response = {"data": [{"index": 0, "embedding": vector}, {"index": 1, "embedding": vector}]}
    with pytest.raises(EmbeddingProviderError):
        make_adapter()
    assert runtime.closed


def test_duplicate_indices_rejected_after_verification(runtime):
    adapter = make_adapter()
    runtime.response = {"data": [{"index": 0, "embedding": list(VECTOR)}] * 2}
    with pytest.raises(EmbeddingProviderError, match="indices"):
        adapter.embed_texts(["a", "b"])
    adapter.close()


def test_missing_optional_runtime_does_not_download(runtime, monkeypatch):
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    with pytest.raises(EmbeddingProviderError, match="runtime is unavailable"):
        make_adapter()


def test_shared_gguf_inference_is_serialized(runtime):
    adapter = make_adapter()
    original = adapter._model.create_embedding
    guard = threading.Lock()
    active = peak = 0

    def tracked(**kwargs):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(0.01)
            return original(**kwargs)
        finally:
            with guard:
                active -= 1

    adapter._model.create_embedding = tracked
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: adapter.embed_texts(["rice"]), range(8)))
        assert peak == 1
        assert all(result == [list(VECTOR)] for result in results)
    finally:
        adapter.close()
