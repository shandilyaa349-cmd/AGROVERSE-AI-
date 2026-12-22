"""Opt-in, loopback-only llama.cpp runtime owned by this backend process."""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

ROOT = Path(__file__).resolve().parents[4]
MODEL = "agroverse-agri-v3"
MODEL_SHA256 = "bc209d37d3caeae7bfa3d12adabd84661b19535f73f751b9102abcb77d34fe25"
DEFAULT_MODEL = ROOT / "artifacts/agri-qwen-grounded-v3-f16.gguf"
DEFAULT_SERVER = ROOT / "tmp/phase3-llama-b13595/bin/llama-server.exe"


class NativeRuntimeError(RuntimeError):
    """A safe error code, without paths, prompts or upstream response bodies."""


def enabled() -> bool:
    return os.getenv("AGROVERSE_NATIVE_ENABLED", "").lower() in {"1", "true", "yes"}


def startup_timeout_seconds() -> int:
    """Bound cold-start time for resource-constrained local machines."""
    try:
        value = int(os.getenv("AGROVERSE_NATIVE_STARTUP_TIMEOUT_SECONDS", "120"))
    except ValueError:
        return 120
    return max(30, min(value, 600))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class NativeRuntime:
    """One owned server and one inference slot per backend process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._slot = threading.BoundedSemaphore(1)
        self._process: subprocess.Popen | None = None
        self._url = ""
        self._key = ""

    def close(self) -> None:
        with self._lock:
            process, self._process = self._process, None
            self._url = self._key = ""
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

    def start(self) -> tuple[str, str]:
        if not enabled():
            raise NativeRuntimeError("provider_disabled")
        with self._lock:
            if self._process and self._process.poll() is None:
                return self._url, self._key
            model = Path(os.getenv("AGROVERSE_NATIVE_MODEL_PATH", str(DEFAULT_MODEL))).resolve()
            server = Path(os.getenv("AGROVERSE_NATIVE_SERVER_PATH", str(DEFAULT_SERVER))).resolve()
            expected = MODEL_SHA256
            if not model.is_file() or not server.is_file():
                raise NativeRuntimeError("model_unavailable")
            try:
                if len(expected) != 64 or file_sha256(model) != expected:
                    raise NativeRuntimeError("model_integrity_failed")
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                key = secrets.token_urlsafe(32)
                env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
                env["LLAMA_API_KEY"] = key
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                process = subprocess.Popen(
                    [str(server), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                     "--alias", MODEL, "--ctx-size", "2048", "--threads", "2", "--parallel", "1",
                     "--n-gpu-layers", "0", "--no-webui"],
                    env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, creationflags=flags,
                )
                url = f"http://127.0.0.1:{port}"
                deadline = time.monotonic() + startup_timeout_seconds()
                try:
                    with httpx.Client(timeout=1, trust_env=False) as client:
                        while time.monotonic() < deadline and process.poll() is None:
                            try:
                                response = client.get(url + "/v1/models", headers={"Authorization": f"Bearer {key}"})
                                if response.status_code == 200 and any(
                                    m.get("id") == MODEL for m in response.json().get("data", [])
                                ):
                                    self._process, self._url, self._key = process, url, key
                                    return url, key
                            except (httpx.HTTPError, ValueError, AttributeError):
                                pass
                            time.sleep(0.25)
                finally:
                    if self._process is not process and process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)
            except OSError as exc:
                raise NativeRuntimeError("connection_failed") from exc
            raise NativeRuntimeError("connection_failed")

    def health(self) -> bool:
        try:
            url, key = self.start()
            with httpx.Client(timeout=3, trust_env=False) as client:
                response = client.get(url + "/v1/models", headers={"Authorization": f"Bearer {key}"})
                return response.status_code == 200 and any(m.get("id") == MODEL for m in response.json().get("data", []))
        except (NativeRuntimeError, httpx.HTTPError, ValueError, AttributeError):
            return False

    def generate(self, model: str, messages: list[dict], max_tokens: int = 512,
                 on_delta: Callable[[str], None] | None = None, timeout: float = 90,
                 schema: dict | None = None) -> tuple[str, int]:
        if model != MODEL or not 1 <= max_tokens <= 1024:
            raise NativeRuntimeError("model_unavailable")
        if schema is not None:
            try:
                Draft202012Validator.check_schema(schema)
            except SchemaError as exc:
                raise NativeRuntimeError("invalid_schema") from exc
        if not self._slot.acquire(timeout=2):
            raise NativeRuntimeError("queue_full")
        try:
            url, key = self.start()
            payload = {"model": model, "messages": messages, "max_tokens": max_tokens,
                       "stream": True, "stream_options": {"include_usage": True}, "temperature": 0}
            if schema is not None:
                payload["response_format"] = {"type": "json_schema", "json_schema": {"schema": schema}}
            chunks: list[str] = []
            tokens, size, finished = 0, 0, False
            deadline = time.monotonic() + min(max(timeout, 1), 300)
            with httpx.Client(timeout=min(max(timeout, 1), 300), trust_env=False) as client:
                with client.stream("POST", url + "/v1/chat/completions", json=payload,
                                   headers={"Authorization": f"Bearer {key}"}) as response:
                    if response.status_code != 200:
                        raise NativeRuntimeError("connection_failed")
                    for line in response.iter_lines():
                        if time.monotonic() > deadline:
                            raise NativeRuntimeError("timeout")
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if raw == "[DONE]":
                            finished = True
                            break
                        data = json.loads(raw)
                        choices = data.get("choices") or []
                        delta = (choices[0].get("delta") or {}).get("content") or "" if choices else ""
                        size += len(delta)
                        if size > 65536:
                            raise NativeRuntimeError("stream_limit")
                        if delta:
                            chunks.append(delta)
                            if on_delta and schema is None:
                                on_delta(delta)
                        tokens = int((data.get("usage") or {}).get("total_tokens") or tokens)
            if not finished or not chunks:
                raise NativeRuntimeError("invalid_response")
            answer = "".join(chunks)
            if schema is not None:
                try:
                    Draft202012Validator(schema).validate(json.loads(answer))
                except (ValueError, ValidationError) as exc:
                    raise NativeRuntimeError("invalid_response") from exc
                if on_delta:
                    on_delta(answer)
            return answer, tokens
        except httpx.TimeoutException as exc:
            raise NativeRuntimeError("timeout") from exc
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise NativeRuntimeError("connection_failed") from exc
        finally:
            self._slot.release()


runtime = NativeRuntime()
atexit.register(runtime.close)
