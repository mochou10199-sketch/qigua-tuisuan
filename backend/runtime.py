"""Runtime controls for the local API.

The API is intentionally built with the Python standard library so the local
desktop build remains offline-installable.  This module provides the bounded
concurrency, short-lived cache, rate limiter, and metrics primitives used by
``server.py``.
"""

from __future__ import annotations

import copy
import os
import threading
import time
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass
from typing import Any, Callable


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class RuntimeConfig:
    """Validated process settings.

    ``max_inflight`` is an admission limit for accepted HTTP requests.  It is
    deliberately larger than ``worker_threads``: most requests are short and
    should wait in a bounded queue instead of creating one OS thread each.
    """

    bind_host: str
    port: int
    worker_threads: int
    max_inflight: int
    request_queue_size: int
    socket_timeout_seconds: float
    max_body_bytes: int
    cache_ttl_seconds: float
    cache_max_items: int
    rate_limit_per_minute: int
    cors_origin: str
    trust_proxy_headers: bool
    stone_workers: int
    stone_queue_size: int
    stone_timeout_seconds: int
    stone_report_mode: str
    stone_report_max_tokens: int
    metrics_sample_size: int
    history_enabled: bool
    history_mode: str
    access_log: bool

    @classmethod
    def from_env(cls) -> "RuntimeConfig":
        cpu_count = os.cpu_count() or 4
        default_workers = min(64, max(16, cpu_count * 4))
        history_mode = os.environ.get("QIGUA_HISTORY_MODE", "sync").strip().lower()
        if history_mode not in {"sync", "async"}:
            history_mode = "sync"
        stone_report_mode = os.environ.get("QIGUA_STONE_REPORT_MODE", "async").strip().lower()
        if stone_report_mode not in {"off", "async", "sync"}:
            stone_report_mode = "async"
        return cls(
            bind_host=os.environ.get("QIGUA_API_HOST", "127.0.0.1"),
            port=_env_int("QIGUA_API_PORT", 8765, 1, 65535),
            worker_threads=_env_int("QIGUA_WORKER_THREADS", default_workers, 4, 256),
            max_inflight=_env_int("QIGUA_MAX_INFLIGHT", 1000, 16, 10000),
            request_queue_size=_env_int("QIGUA_REQUEST_QUEUE", 1024, 32, 10000),
            socket_timeout_seconds=_env_float("QIGUA_SOCKET_TIMEOUT_SECONDS", 15.0, 1.0, 120.0),
            max_body_bytes=_env_int("QIGUA_MAX_BODY_BYTES", 1024 * 1024, 1024, 16 * 1024 * 1024),
            cache_ttl_seconds=_env_float("QIGUA_CACHE_TTL_SECONDS", 30.0, 0.0, 3600.0),
            cache_max_items=_env_int("QIGUA_CACHE_MAX_ITEMS", 4096, 0, 100000),
            # A burst of 1000 clients is allowed while a sustained abusive
            # client is still bounded.  Deployments with authenticated users
            # should set a per-user limit at the reverse proxy as well.
            rate_limit_per_minute=_env_int("QIGUA_RATE_LIMIT_PER_MINUTE", 6000, 0, 1000000),
            # The desktop UI may be opened as either localhost or 127.0.0.1.
            # Multiple origins are accepted as a comma-separated allowlist.
            cors_origin=os.environ.get("QIGUA_CORS_ORIGIN", "http://127.0.0.1:5173,http://localhost:5173"),
            trust_proxy_headers=_env_bool("QIGUA_TRUST_PROXY_HEADERS", False),
            stone_workers=_env_int("QIGUA_STONE_WORKERS", 1, 1, 4),
            stone_queue_size=_env_int("QIGUA_STONE_QUEUE_SIZE", 32, 1, 512),
            stone_timeout_seconds=_env_int("QIGUA_STONE_TIMEOUT_SECONDS", 180, 10, 900),
            stone_report_mode=stone_report_mode,
            stone_report_max_tokens=_env_int("QIGUA_STONE_REPORT_MAX_TOKENS", 1024, 64, 1024),
            metrics_sample_size=_env_int("QIGUA_METRICS_SAMPLE_SIZE", 5000, 100, 50000),
            history_enabled=_env_bool("QIGUA_HISTORY_ENABLED", True),
            history_mode=history_mode,
            access_log=_env_bool("QIGUA_ACCESS_LOG", False),
        )

    @property
    def local_only(self) -> bool:
        return self.bind_host in {"127.0.0.1", "localhost", "::1"}

    def public_dict(self) -> dict[str, Any]:
        return {
            "bind_host": self.bind_host,
            "port": self.port,
            "worker_threads": self.worker_threads,
            "max_inflight": self.max_inflight,
            "request_queue_size": self.request_queue_size,
            "socket_timeout_seconds": self.socket_timeout_seconds,
            "max_body_bytes": self.max_body_bytes,
            "cache_ttl_seconds": self.cache_ttl_seconds,
            "cache_max_items": self.cache_max_items,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "trust_proxy_headers": self.trust_proxy_headers,
            "stone_workers": self.stone_workers,
            "stone_queue_size": self.stone_queue_size,
            "stone_timeout_seconds": self.stone_timeout_seconds,
            "stone_report_mode": self.stone_report_mode,
            "stone_report_max_tokens": self.stone_report_max_tokens,
            "history_enabled": self.history_enabled,
            "history_mode": self.history_mode,
            "access_log": self.access_log,
        }


class TTLCache:
    """Small thread-safe in-process cache with an item and age bound."""

    def __init__(self, max_items: int, ttl_seconds: float, clock: Callable[[], float] | None = None):
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.monotonic
        self._items: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str, copy_value: bool = True) -> Any | None:
        if self.max_items <= 0 or self.ttl_seconds <= 0:
            with self._lock:
                self._misses += 1
            return None
        now = self._clock()
        with self._lock:
            item = self._items.get(key)
            if item is None:
                self._misses += 1
                return None
            expires_at, value = item
            if expires_at <= now:
                self._items.pop(key, None)
                self._misses += 1
                return None
            self._items.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(value) if copy_value else value

    def set(self, key: str, value: Any) -> None:
        if self.max_items <= 0 or self.ttl_seconds <= 0:
            return
        with self._lock:
            self._items[key] = (self._clock() + self.ttl_seconds, copy.deepcopy(value))
            self._items.move_to_end(key)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"items": len(self._items), "hits": self._hits, "misses": self._misses}


class SlidingWindowRateLimiter:
    """Bounded per-client request limiter.

    The local desktop client normally has one client address.  When a trusted
    reverse proxy is configured, the server can use its forwarded client key.
    """

    def __init__(self, limit: int, window_seconds: float = 60.0, max_clients: int = 8192):
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_clients = max_clients
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_key: str, now: float | None = None) -> bool:
        if self.limit <= 0:
            return True
        current = now if now is not None else time.monotonic()
        cutoff = current - self.window_seconds
        with self._lock:
            events = self._events[client_key]
            while events and events[0] <= cutoff:
                events.popleft()
            allowed = len(events) < self.limit
            if allowed:
                events.append(current)
            if len(self._events) > self.max_clients:
                oldest_key = min(self._events, key=lambda key: self._events[key][-1] if self._events[key] else 0)
                self._events.pop(oldest_key, None)
            return allowed


class RuntimeMetrics:
    """Low-overhead counters and recent latency samples."""

    def __init__(self, sample_size: int = 5000):
        self.sample_size = max(100, sample_size)
        self.started_at = time.time()
        self._lock = threading.Lock()
        self._requests_total = 0
        self._errors_total = 0
        self._rejected_total = 0
        self._inflight = 0
        self._by_path: dict[str, dict[str, int]] = defaultdict(lambda: {"requests": 0, "errors": 0})
        self._samples: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=self.sample_size))

    def begin(self) -> None:
        with self._lock:
            self._inflight += 1

    def reject(self) -> None:
        with self._lock:
            self._rejected_total += 1

    def finish(self, path: str, status: int, duration_ms: float) -> None:
        with self._lock:
            self._requests_total += 1
            self._inflight = max(0, self._inflight - 1)
            self._by_path[path]["requests"] += 1
            if status >= 400:
                self._errors_total += 1
                self._by_path[path]["errors"] += 1
            self._samples[path].append(max(0.0, duration_ms))

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float | None:
        if not values:
            return None
        values.sort()
        index = min(len(values) - 1, max(0, int(round((percentile / 100) * (len(values) - 1)))))
        return round(values[index], 3)

    def snapshot(self, cache_stats: dict[str, int] | None = None) -> dict[str, Any]:
        with self._lock:
            paths = {}
            for path, counters in self._by_path.items():
                values = list(self._samples[path])
                paths[path] = {
                    **counters,
                    "p50_ms": self._percentile(values, 50),
                    "p95_ms": self._percentile(values, 95),
                    "p99_ms": self._percentile(values, 99),
                    "max_ms": round(max(values), 3) if values else None,
                }
            return {
                "uptime_seconds": round(max(0.0, time.time() - self.started_at), 3),
                "requests_total": self._requests_total,
                "errors_total": self._errors_total,
                "rejected_total": self._rejected_total,
                "inflight": self._inflight,
                "paths": paths,
                "cache": cache_stats or {},
            }

