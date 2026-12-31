"""Hardware-, task-, language-, and performance-aware Intelligent Model Router for ASK AI.

Local-first and zero-cost by default (Ollama on loopback), with optional support for
OpenAI, Google Gemini, Anthropic, and Groq when explicitly authorized. Never triggers
automatic model downloads or selects models that exceed safe RAM headroom.
"""

from __future__ import annotations

import ctypes
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from .ollama_client import OllamaChatClient

TaskComplexity = Literal["fast", "standard", "deep", "reasoning", "vision", "embedding"]

_EMBEDDING_PATTERNS = (
    "all-minilm",
    "nomic-embed",
    "mxbai-embed",
    "bge-",
    "snowflake-arctic-embed",
    "embed",
)
_VISION_PATTERNS = (
    "llava",
    "qwen2.5vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "llama3.2-vision",
    "moondream",
    "minicpm-v",
    "bakllava",
    "vision",
)
_REASONING_PATTERNS = (
    "qwen3",
    "deepseek-r1",
    "qwq",
    "phi4-reasoning",
    "reasoning",
)
_MULTILINGUAL_INDIC_PATTERNS = ("qwen", "llama3.2", "gemma", "aya")
_OPTIONAL_CLOUD_PROVIDERS: tuple[tuple[str, str, str], ...] = (
    ("openai", "OpenAI", "OPENAI_API_KEY"),
    ("gemini", "Google Gemini", "GEMINI_API_KEY"),
    ("anthropic", "Anthropic", "ANTHROPIC_API_KEY"),
    ("groq", "Groq", "GROQ_API_KEY"),
)


@dataclass(frozen=True)
class HardwareSnapshot:
    total_ram_gb: float
    available_ram_gb: float
    cpu_cores: int


@dataclass(frozen=True)
class DetectedLocalModel:
    name: str
    size_gb: float
    estimated_ram_gb: float
    role: Literal["chat_fast", "chat_balanced", "reasoning", "vision", "embedding"]
    capabilities: tuple[str, ...]
    fits_hardware: bool
    multilingual_indic: bool
    parameter_hint_b: float | None = None


@dataclass
class ModelPerfStats:
    calls: int = 0
    successes: int = 0
    failures: int = 0
    avg_latency_ms: float = 0.0
    avg_tokens_per_sec: float = 0.0
    last_error: str | None = None
    updated_at: float = 0.0


@dataclass(frozen=True)
class RouteDecision:
    provider: str
    model: str | None
    reason: str
    hardware: HardwareSnapshot
    task_complexity: TaskComplexity
    language: str
    candidates_considered: list[dict[str, Any]] = field(default_factory=list)
    optional_cloud_providers: list[dict[str, Any]] = field(default_factory=list)


_PERF_LOCK = threading.Lock()
_PERF_STATS: dict[str, ModelPerfStats] = {}


def detect_hardware() -> HardwareSnapshot:
    """Read host RAM and CPU cores without third-party dependencies."""
    cpu_cores = max(1, os.cpu_count() or 1)
    total_bytes = 0
    avail_bytes = 0

    if os.name == "nt":
        class _MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        windll = getattr(ctypes, "windll", None)
        if windll is not None and windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total_bytes = int(status.ullTotalPhys)
            avail_bytes = int(status.ullAvailPhys)
    else:
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                info = fh.read()
            m_total = re.search(r"^MemTotal:\s+(\d+)\s+kB", info, re.M)
            m_avail = re.search(r"^MemAvailable:\s+(\d+)\s+kB", info, re.M)
            if m_total:
                total_bytes = int(m_total.group(1)) * 1024
            if m_avail:
                avail_bytes = int(m_avail.group(1)) * 1024
        except OSError:
            pass

    total_gb = round(total_bytes / (1024**3), 2) if total_bytes > 0 else 8.0
    avail_gb = round(avail_bytes / (1024**3), 2) if avail_bytes > 0 else round(total_gb * 0.5, 2)
    return HardwareSnapshot(total_ram_gb=total_gb, available_ram_gb=avail_gb, cpu_cores=cpu_cores)


def record_model_performance(
    model: str,
    *,
    latency_ms: float,
    tokens: int = 0,
    success: bool = True,
    error: str | None = None,
) -> None:
    """Update rolling latency, throughput, and reliability stats for an inference model."""
    if not model:
        return
    tps = (tokens / max(latency_ms / 1000.0, 0.05)) if success and tokens > 0 else 0.0
    with _PERF_LOCK:
        cur = _PERF_STATS.get(model)
        if cur is None:
            if len(_PERF_STATS) >= 100:
                oldest = min(_PERF_STATS, key=lambda k: _PERF_STATS[k].updated_at)
                _PERF_STATS.pop(oldest, None)
            cur = ModelPerfStats()
            _PERF_STATS[model] = cur
        cur.calls += 1
        cur.updated_at = time.time()
        if success:
            cur.successes += 1
            cur.last_error = None
            alpha = 0.35
            cur.avg_latency_ms = latency_ms if cur.avg_latency_ms == 0 else (
                (1 - alpha) * cur.avg_latency_ms + alpha * latency_ms
            )
            if tps > 0:
                cur.avg_tokens_per_sec = tps if cur.avg_tokens_per_sec == 0 else (
                    (1 - alpha) * cur.avg_tokens_per_sec + alpha * tps
                )
        else:
            cur.failures += 1
            cur.last_error = (error or "failed")[:160]


def get_performance_snapshot() -> dict[str, dict[str, Any]]:
    with _PERF_LOCK:
        return {k: asdict(v) for k, v in _PERF_STATS.items()}


def reset_performance_snapshot() -> None:
    with _PERF_LOCK:
        _PERF_STATS.clear()


def _parse_param_b(name: str, details: dict[str, Any] | None = None) -> float | None:
    raw = str((details or {}).get("parameter_size") or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([bBmM])\b", raw)
    if not m:
        m = re.search(r"[:\-_](\d+(?:\.\d+)?)\s*([bB])\b", name)
    if not m:
        return None
    val = float(m.group(1))
    return round(val / 1000.0, 3) if m.group(2).lower() == "m" else val


def _is_remote_ollama_entry(entry: dict[str, Any]) -> bool:
    name = str(entry.get("name", "")).lower()
    return bool(
        entry.get("remote_model")
        or entry.get("remote_host")
        or ":cloud" in name
        or "-cloud" in name
    )


def classify_installed_models(
    raw_models: list[dict[str, Any]],
    hardware: HardwareSnapshot,
) -> list[DetectedLocalModel]:
    """Classify installed Ollama models by role, capabilities, and RAM safety."""
    results: list[DetectedLocalModel] = []
    # Cap at 55% of total RAM or current free RAM, keeping a 1.3 GB floor only for
    # tiny <=1.5B models on 8 GB workstations where OS disk cache is reclaimable.
    max_safe_ram = max(1.3, min(hardware.total_ram_gb * 0.55, hardware.available_ram_gb))

    for entry in raw_models:
        if not isinstance(entry, dict) or _is_remote_ollama_entry(entry):
            continue
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        lower = name.lower()
        try:
            size_bytes = int(entry.get("size") or 0)
        except (TypeError, ValueError):
            size_bytes = 0
        size_gb = round(size_bytes / (1024**3), 2) if size_bytes > 0 else 1.0
        # Runtime footprint includes weights + KV cache + Ollama runner overhead.
        est_ram_gb = round(max(size_gb * 1.35, 0.35), 2)
        details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
        param_b = _parse_param_b(name, details)
        fits = est_ram_gb <= max_safe_ram

        caps: list[str] = []
        if any(p in lower for p in _EMBEDDING_PATTERNS):
            role: Literal["chat_fast", "chat_balanced", "reasoning", "vision", "embedding"] = "embedding"
            caps.append("embedding")
        elif any(p in lower for p in _VISION_PATTERNS):
            role = "vision"
            caps.extend(["text", "vision"])
            if any(p in lower for p in _REASONING_PATTERNS):
                caps.append("reasoning")
        elif any(p in lower for p in _REASONING_PATTERNS):
            role = "reasoning"
            caps.extend(["text", "reasoning", "tools"])
        elif (param_b is not None and param_b <= 1.8) or size_gb <= 1.15:
            role = "chat_fast"
            caps.extend(["text", "fast"])
        else:
            role = "chat_balanced"
            caps.extend(["text", "tools"])

        multilingual_indic = any(p in lower for p in _MULTILINGUAL_INDIC_PATTERNS)
        results.append(
            DetectedLocalModel(
                name=name,
                size_gb=size_gb,
                estimated_ram_gb=est_ram_gb,
                role=role,
                capabilities=tuple(caps),
                fits_hardware=fits,
                multilingual_indic=multilingual_indic,
                parameter_hint_b=param_b,
            )
        )
    return results


def optional_cloud_status(*, allow_cloud: bool = False) -> list[dict[str, Any]]:
    """Report optional OpenAI, Gemini, Anthropic, and Groq availability without forcing paid plans."""
    from app.core.config import get_settings

    settings = get_settings()
    paid_allowed = bool(getattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False))
    rows: list[dict[str, Any]] = []
    for slug, label, env_key in _OPTIONAL_CLOUD_PROVIDERS:
        has_env_key = bool((getattr(settings, env_key, "") or os.getenv(env_key, "")).strip())
        rows.append(
            {
                "provider": slug,
                "name": label,
                "configured": has_env_key,
                "enabled": bool(allow_cloud and paid_allowed and has_env_key),
                "requires_paid_subscription": False,
                "note": "Optional API key (free tier or pay-as-you-go); disabled unless opted in.",
            }
        )
    return rows


def select_best_local_model(
    *,
    task_complexity: TaskComplexity = "standard",
    language: str = "en",
    requested_model: str | None = None,
    raw_models: list[dict[str, Any]] | None = None,
    hardware: HardwareSnapshot | None = None,
    perf_stats: dict[str, dict[str, Any]] | None = None,
    allow_cloud: bool = False,
) -> RouteDecision:
    """Choose the best installed local Ollama model without downloads or OOM risk."""
    hw = hardware or detect_hardware()
    cloud_rows = optional_cloud_status(allow_cloud=allow_cloud)

    if raw_models is None:
        from app.core.config import get_settings

        settings = get_settings()
        client = OllamaChatClient(
            base_url=settings.OLLAMA_BASE_URL,
            default_model=settings.OLLAMA_MODEL,
        )
        reachable, fetched, err = client.list_installed_models()
        if not reachable:
            return RouteDecision(
                provider="deterministic_fallback",
                model=None,
                reason=err or "Local Ollama runtime is unreachable.",
                hardware=hw,
                task_complexity=task_complexity,
                language=language,
                candidates_considered=[],
                optional_cloud_providers=cloud_rows,
            )
        raw_models = fetched

    models = classify_installed_models(raw_models, hw)
    stats = perf_stats if perf_stats is not None else get_performance_snapshot()

    # Honor explicit non-auto model choice if installed and safe on host RAM
    if requested_model and requested_model not in {"", "auto"}:
        match = next(
            (m for m in models if m.name == requested_model or (":" not in requested_model and m.name == f"{requested_model}:latest")),
            None,
        )
        if match is None:
            return RouteDecision(
                provider="ollama",
                model=None,
                reason=f"Requested model '{requested_model}' is not installed locally (no auto-download forced).",
                hardware=hw,
                task_complexity=task_complexity,
                language=language,
                candidates_considered=[asdict(m) for m in models],
                optional_cloud_providers=cloud_rows,
            )
        if not match.fits_hardware:
            return RouteDecision(
                provider="ollama",
                model=None,
                reason=(
                    f"Requested model '{match.name}' (~{match.estimated_ram_gb} GB RAM) exceeds safe headroom "
                    f"({hw.total_ram_gb} GB total / {hw.available_ram_gb} GB free)."
                ),
                hardware=hw,
                task_complexity=task_complexity,
                language=language,
                candidates_considered=[asdict(m) for m in models],
                optional_cloud_providers=cloud_rows,
            )
        return RouteDecision(
            provider="ollama",
            model=match.name,
            reason=f"Explicitly selected installed local model '{match.name}'.",
            hardware=hw,
            task_complexity=task_complexity,
            language=language,
            candidates_considered=[asdict(m) for m in models],
            optional_cloud_providers=cloud_rows,
        )

    # Filter candidates matching requested capability & RAM guard
    if task_complexity == "embedding":
        eligible = [m for m in models if m.role == "embedding" and m.fits_hardware]
    elif task_complexity == "vision":
        eligible = [m for m in models if "vision" in m.capabilities and m.fits_hardware]
    else:
        eligible = [m for m in models if m.role != "embedding" and m.fits_hardware]

    if not eligible:
        return RouteDecision(
            provider="deterministic_fallback",
            model=None,
            reason=f"No installed {task_complexity} model fits safely in host RAM ({hw.total_ram_gb} GB).",
            hardware=hw,
            task_complexity=task_complexity,
            language=language,
            candidates_considered=[asdict(m) for m in models],
            optional_cloud_providers=cloud_rows,
        )

    indic_lang = language in {"hi", "hi-Latn", "ar"}
    scored: list[tuple[float, DetectedLocalModel]] = []
    for m in eligible:
        score = 0.0
        lower = m.name.lower()

        # 1. Task-complexity fit
        if task_complexity == "fast":
            if m.role == "chat_fast":
                score += 40.0
            elif m.role == "chat_balanced":
                score += 34.0
            elif m.role == "reasoning":
                score += 18.0
        elif task_complexity in {"deep", "reasoning"}:
            if m.role == "reasoning" or "reasoning" in m.capabilities:
                score += 45.0
            elif m.role == "chat_balanced":
                score += 35.0
            else:
                score += 15.0
        elif task_complexity == "vision":
            score += 50.0
        elif task_complexity == "embedding":
            score += 50.0
        else:  # standard
            if m.role == "chat_balanced":
                score += 44.0
            elif m.role == "reasoning":
                score += 36.0
            elif m.role == "chat_fast":
                score += 24.0

        # 2. Named reference model tiers
        if "llama3.2:3b" in lower or "qwen2.5:3b" in lower:
            score += 12.0
        elif "qwen3:4b" in lower or "qwen3.5:4b" in lower:
            score += 10.0 if task_complexity in {"deep", "reasoning"} else 6.0
        elif "qwen2.5:1.5b" in lower:
            score += 10.0 if task_complexity == "fast" else 4.0

        # 3. Language alignment (Hindi/Hinglish/Arabic trade phrasing)
        if indic_lang and m.multilingual_indic:
            score += 10.0

        # 4. RAM headroom preference on constrained <=8 GB hosts
        if hw.total_ram_gb <= 8.5 and m.estimated_ram_gb <= 2.6:
            score += 6.0

        # 5. Measured performance adjustments
        m_perf = stats.get(m.name)
        if m_perf:
            calls = int(m_perf.get("calls") or 0)
            failures = int(m_perf.get("failures") or 0)
            tps = float(m_perf.get("avg_tokens_per_sec") or 0.0)
            avg_ms = float(m_perf.get("avg_latency_ms") or 0.0)
            if calls > 0 and failures > 0:
                score -= min(30.0, (failures / max(calls, 1)) * 35.0)
            if tps > 0:
                score += min(10.0, tps * 0.5)
            if avg_ms > 20000:
                score -= 8.0

        scored.append((round(score, 2), m))

    scored.sort(key=lambda item: (-item[0], item[1].estimated_ram_gb, item[1].name))
    best_score, winner = scored[0]
    reason = (
        f"Selected '{winner.name}' ({winner.role}, ~{winner.estimated_ram_gb} GB RAM) "
        f"for task='{task_complexity}', lang='{language}' on {hw.total_ram_gb} GB RAM / {hw.cpu_cores} cores "
        f"(score={best_score})."
    )
    return RouteDecision(
        provider="ollama",
        model=winner.name,
        reason=reason,
        hardware=hw,
        task_complexity=task_complexity,
        language=language,
        candidates_considered=[{**asdict(m), "score": s} for s, m in scored],
        optional_cloud_providers=cloud_rows,
    )
