"""Bounded local HTTP API for the desktop application.

The deterministic calculators are cheap and cacheable.  The optional Stone
model is a separate, seconds-scale workload and is therefore isolated behind
a small worker pool plus an asynchronous job endpoint.  This keeps a burst of
ordinary requests from starting one ML process per connected user.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from annotation_registry import annotation_targets, get_target  # noqa: E402
from bazi import calculate_bazi  # noqa: E402
from knowledge_registry import knowledge_overview  # noqa: E402
from meihua import calculate_meihua  # noqa: E402
from other_divination import calculate_liuren, calculate_liuyao, calculate_qimen  # noqa: E402
from report import build_report  # noqa: E402
from rules import all_rules, available_rule_sets  # noqa: E402
from runtime import RuntimeConfig, RuntimeMetrics, SlidingWindowRateLimiter, TTLCache  # noqa: E402
from storage import LocalStore  # noqa: E402
from stone_model import generate as generate_stone, status as stone_status  # noqa: E402


CONFIG = RuntimeConfig.from_env()
logging.basicConfig(level=logging.INFO, format="[qigua-api] %(message)s")
STORE = LocalStore()
CACHE = TTLCache(CONFIG.cache_max_items, CONFIG.cache_ttl_seconds)
RATE_LIMITER = SlidingWindowRateLimiter(CONFIG.rate_limit_per_minute)
METRICS = RuntimeMetrics(CONFIG.metrics_sample_size)
STONE_EXECUTOR = ThreadPoolExecutor(max_workers=CONFIG.stone_workers, thread_name_prefix="stone")
STONE_SEMAPHORE = threading.BoundedSemaphore(CONFIG.stone_workers)
STONE_JOBS: OrderedDict[str, dict] = OrderedDict()
STONE_JOBS_LOCK = threading.RLock()
HISTORY_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="history")
HISTORY_LOCK = threading.Lock()
HISTORY_PENDING = 0
HISTORY_QUEUE_LIMIT = max(64, CONFIG.max_inflight)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _request_digest(endpoint: str, payload: object, version: str = "") -> str:
    # The digest is keyed by the device key inside LocalStore; raw birth data
    # never enters cache keys, logs, or metrics.
    return STORE.hash_payload({"endpoint": endpoint, "version": version, "payload": payload}, "request-cache")


def _stone_job_snapshot(job: dict) -> dict:
    result = {key: value for key, value in job.items() if key != "future"}
    return result


def _run_stone_job(job_id: str, prompt: str, max_tokens: int) -> None:
    # Async jobs wait for the small MLX pool here.  The HTTP worker is freed
    # immediately after the 202 response, while at most one generation runs
    # on the local machine by default.
    STONE_SEMAPHORE.acquire()
    with STONE_JOBS_LOCK:
        job = STONE_JOBS.get(job_id)
        if job is None:
            STONE_SEMAPHORE.release()
            return
        job["status"] = "running"
        job["updated_at"] = _now_iso()
    try:
        result = generate_stone(prompt, max_tokens, timeout_seconds=CONFIG.stone_timeout_seconds)
    except Exception as exc:  # pragma: no cover - exercised through API
        with STONE_JOBS_LOCK:
            job = STONE_JOBS.get(job_id)
            if job is not None:
                job["status"] = "failed"
                job["error"] = str(exc)[-2000:]
                job["updated_at"] = _now_iso()
    else:
        with STONE_JOBS_LOCK:
            job = STONE_JOBS.get(job_id)
            if job is not None:
                job["status"] = "completed"
                job["result"] = result
                job["updated_at"] = _now_iso()
    finally:
        STONE_SEMAPHORE.release()


def _submit_stone_job(prompt: str, max_tokens: int, metadata: dict | None = None) -> dict | None:
    with STONE_JOBS_LOCK:
        active = sum(item["status"] in {"queued", "running"} for item in STONE_JOBS.values())
        if active >= CONFIG.stone_queue_size:
            return None
        job_id = uuid4().hex
        job = {
            "job_id": job_id,
            "status": "queued",
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
            "result": None,
            "error": None,
            **(metadata or {}),
        }
        STONE_JOBS[job_id] = job
        while len(STONE_JOBS) > max(CONFIG.stone_queue_size * 2, 64):
            oldest_id, oldest = next(iter(STONE_JOBS.items()))
            if oldest["status"] in {"queued", "running"}:
                break
            STONE_JOBS.pop(oldest_id, None)
    try:
        future = STONE_EXECUTOR.submit(_run_stone_job, job_id, prompt, max_tokens)
    except Exception:
        with STONE_JOBS_LOCK:
            STONE_JOBS.pop(job_id, None)
        return None
    with STONE_JOBS_LOCK:
        if job_id in STONE_JOBS:
            STONE_JOBS[job_id]["future"] = future
    return _stone_job_snapshot(job)


def _stone_report_prompt(domain: str, payload: dict, result: dict, report: dict) -> str:
    """Build the same bounded, source-grounded prompt for every calculator."""
    evidence = [
        {
            "rule_id": item.get("rule_id"),
            "rule_name": item.get("rule_name"),
            "version": item.get("version"),
            "conclusion": item.get("conclusion"),
            "source": item.get("source", {}),
        }
        for item in report.get("evidence", [])
    ]
    # Ask Stone to explain one canonical primary rule at a time.  The
    # deterministic report still exposes every evidence card; narrowing the
    # model context prevents it from treating several equally valid cards as
    # an ambiguous instruction and abstaining unnecessarily.
    primary_evidence = evidence[:1]
    primary = primary_evidence[0] if primary_evidence else {}
    safe_result = {
        "domain": domain,
        "school": report.get("school", result.get("school", "")),
        "version": report.get("version", result.get("rule_version", "")),
        "question_category": report.get("question_category", payload.get("question_category", "综合")),
        "analysis_lens": report.get("analysis_lens", ""),
        "technical_summary": report.get("technical_summary", ""),
        "plain_language": {
            key: report.get("plain_language", {}).get(key, "")
            for key in ("question", "stance", "answer", "suggestion", "scope")
        },
        "category_basis": report.get("plain_language", {}).get("basis", [])[:5],
        "primary_rule_id": primary.get("rule_id"),
        "primary_source_id": (primary.get("source") or {}).get("id"),
        "evidence": primary_evidence,
    }
    prompt = (
        "这是玄衡确定性计算器已经完成的结构化结果。Stone 只负责把结果解释成普通用户能读懂的文字，"
        "不能重新计算历法、卦象或改写规则，也不能把传统术数当作科学事实。只输出 JSON，字段必须包含 "
        "decision、rule_id、source_id、summary、explanation、user_facing_note、uncertainty；除这 7 个字段外不要输出其他字段，也不要重复键，控制在 500 字以内。"
        "用户选择的问题类型是 question_category；summary 和 explanation 必须明确回答这个类型，且只能使用 analysis_lens 对应的关注点，不能把事业、财运、感情等类型复用成同一段综合话术。"
        "primary evidence 已经由确定性引擎命中，因此应输出 decision=answer；来源状态为 needs-edition-review 时，"
        "把待校勘写进 uncertainty 和 user_facing_note，不要因此把已有证据改成 needs_review。"
        "rule_id 和 source_id 只能从给出的 primary evidence 中选择；primary_rule_id 是当前唯一解释目标，不能切换到别的规则；证据不足时返回 decision=needs_review。\n"
        f"用户输入摘要：{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))[:1800]}\n"
        f"确定性结果与证据：{json.dumps(safe_result, ensure_ascii=False, separators=(',', ':'))[:7200]}"
    )
    # Keep the prompt below the public generation boundary even when a
    # deterministic report contains unusually long evidence text.
    return prompt[:9500]


def _stone_report_metadata(domain: str, payload: dict, result: dict, report: dict) -> dict:
    """Queue or run Stone enrichment without delaying deterministic results."""
    mode = CONFIG.stone_report_mode
    base = {
        "provider": "stone",
        "mode": mode,
        "domain": domain,
    }
    if mode == "off":
        return {**base, "status": "disabled", "reason": "Stone 报告增强已由运行配置关闭。"}
    status = stone_status()
    if not status.get("adapter_ready"):
        return {
            **base,
            "status": "unavailable",
            "model": status.get("name", "stone"),
            "reason": "Stone 适配器尚未就绪，当前先展示确定性报告。",
        }
    prompt = _stone_report_prompt(domain, payload, result, report)
    if mode == "sync":
        try:
            generated = generate_stone(prompt, CONFIG.stone_report_max_tokens, timeout_seconds=CONFIG.stone_timeout_seconds)
        except Exception as exc:  # pragma: no cover - depends on local MLX runtime
            return {**base, "status": "failed", "model": status.get("name", "stone"), "reason": str(exc)[-1000:]}
        return {
            **base,
            "status": "completed",
            "model": status.get("name", "stone"),
            "result": generated,
        }
    job = _submit_stone_job(
        prompt,
        CONFIG.stone_report_max_tokens,
        metadata={"kind": "report_enrichment", "domain": domain},
    )
    if job is None:
        return {
            **base,
            "status": "queue_full",
            "model": status.get("name", "stone"),
            "reason": "Stone 报告队列已满，当前先展示确定性报告。",
        }
    return {
        **base,
        "status": "queued",
        "model": status.get("name", "stone"),
        "job_id": job["job_id"],
        "status_url": f"/api/stone/jobs/{job['job_id']}",
    }


def _attach_stone_report(domain: str, payload: dict, result: dict, report: dict) -> dict:
    enriched = dict(report)
    if not isinstance(enriched.get("stone"), dict):
        enriched["stone"] = _stone_report_metadata(domain, payload, result, report)
    return enriched


def _persist_history_async(domain: str, title: str, payload: dict, record_id: str, created_at: str) -> None:
    global HISTORY_PENDING
    try:
        STORE.save_history(domain, title, payload, record_id=record_id, created_at=created_at)
    finally:
        with HISTORY_LOCK:
            HISTORY_PENDING = max(0, HISTORY_PENDING - 1)


class BoundedHTTPServer(ThreadingHTTPServer):
    """Threaded server with explicit worker and accepted-request bounds."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = CONFIG.request_queue_size

    def __init__(self, server_address, handler_class):
        super().__init__(server_address, handler_class)
        self._executor = ThreadPoolExecutor(max_workers=CONFIG.worker_threads, thread_name_prefix="api")
        self._slots = threading.BoundedSemaphore(CONFIG.max_inflight)

    def process_request(self, request, client_address):  # noqa: N802
        if not self._slots.acquire(blocking=False):
            METRICS.reject()
            self.shutdown_request(request)
            return
        try:
            self._executor.submit(self._process_request, request, client_address)
        except Exception:
            self._slots.release()
            self.shutdown_request(request)

    def _process_request(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)
            self._slots.release()

    def server_close(self):
        self._executor.shutdown(wait=True, cancel_futures=True)
        super().server_close()


def _response(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    # Response ordering is not part of the API contract; compact JSON avoids
    # spending CPU sorting large chart/report objects on every cache hit.
    body = b"" if status == 204 else json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    started_at = getattr(handler, "_request_started", time.perf_counter())
    elapsed_ms = (time.perf_counter() - started_at) * 1000
    path = urlparse(getattr(handler, "path", "/")).path or "/"
    METRICS.finish(path, status, elapsed_ms)
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    requested_origin = handler.headers.get("Origin", "").strip()
    configured_origins = [item.strip() for item in CONFIG.cors_origin.split(",") if item.strip()]
    cors_origin = requested_origin if requested_origin in configured_origins else (configured_origins[0] if configured_origins else "")
    if cors_origin:
        handler.send_header("Access-Control-Allow-Origin", cors_origin)
        handler.send_header("Vary", "Origin")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, X-Request-ID")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Private-Network", "true")
    handler.send_header("X-Request-ID", getattr(handler, "request_id", ""))
    handler.send_header("X-Response-Time-Ms", f"{elapsed_ms:.3f}")
    handler.end_headers()
    handler.wfile.write(body)


def _error(handler: BaseHTTPRequestHandler, status: int, code: str, message: str, details: object | None = None) -> None:
    _response(handler, status, {"error": {"code": code, "message": message, "details": details, "traceId": getattr(handler, "request_id", uuid4().hex)}})


class Handler(BaseHTTPRequestHandler):
    server_version = "QiguaLocal/0.2"

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(CONFIG.socket_timeout_seconds)

    def handle_one_request(self) -> None:  # noqa: N802
        self._request_started = time.perf_counter()
        self.request_id = uuid4().hex
        METRICS.begin()
        super().handle_one_request()

    def log_message(self, format: str, *args: object) -> None:
        # Do not log request bodies or query strings; request IDs are enough to
        # correlate a client error with a local diagnostic.
        if CONFIG.access_log:
            logging.info("%s %s %s", self.request_id, self.command or "-", format % args)

    def _client_key(self) -> str:
        if CONFIG.trust_proxy_headers:
            forwarded = self.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
            if forwarded:
                return forwarded[:128]
        return self.client_address[0] if self.client_address else "unknown"

    def _admit(self) -> bool:
        if RATE_LIMITER.allow(self._client_key()):
            return True
        _error(self, 429, "429-RATE-001", "请求过于频繁，请稍后重试")
        return False

    def do_OPTIONS(self) -> None:  # noqa: N802
        if self._admit():
            _response(self, 204, {})

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求体长度无效") from exc
        if length <= 0 or length > CONFIG.max_body_bytes:
            raise ValueError(f"请求体为空或超过 {CONFIG.max_body_bytes // 1024}KB 限制")
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求体必须是有效 JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return value

    def do_GET(self) -> None:  # noqa: N802
        if not self._admit():
            return
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        try:
            if path == "/api/health":
                return _response(self, 200, {"data": {
                    "status": "ok",
                    "local_only": CONFIG.local_only,
                    "capacity": {
                        "worker_threads": CONFIG.worker_threads,
                        "max_inflight": CONFIG.max_inflight,
                        "request_queue_size": CONFIG.request_queue_size,
                    },
                    "performance": {
                        "deterministic_cache": "HMAC-SHA-256 keyed TTL",
                        "model_generation": "async job / seconds-scale",
                        "history_persistence": CONFIG.history_mode if CONFIG.history_enabled else "disabled",
                    },
                    "security": {
                        "payload_encryption": "AES-256-GCM",
                        "integrity_and_fingerprints": "HMAC-SHA-256",
                    },
                }})
            if path == "/api/metrics":
                return _response(self, 200, {"data": METRICS.snapshot(CACHE.stats())})
            if path == "/api/meta":
                return _response(self, 200, {"data": {"rule_sets": available_rule_sets(), "settings": STORE.get_settings()}})
            if path == "/api/rules":
                query = parse_qs(parsed.query)
                domain = query.get("domain", [None])[0]
                return _response(self, 200, {"data": {"rules": all_rules(domain)}})
            if path == "/api/knowledge":
                return _response(self, 200, {"data": knowledge_overview()})
            if path == "/api/stone/status":
                return _response(self, 200, {"data": stone_status()})
            if path.startswith("/api/stone/jobs/"):
                job_id = path.rsplit("/", 1)[-1]
                with STONE_JOBS_LOCK:
                    job = STONE_JOBS.get(job_id)
                    snapshot = _stone_job_snapshot(job) if job else None
                if snapshot is None:
                    return _error(self, 404, "404-STONE-JOB-001", "Stone 任务不存在")
                return _response(self, 200, {"data": snapshot})
            if path == "/api/annotations":
                saved = {item["target_key"]: item for item in STORE.list_annotations()}
                items = []
                for target in annotation_targets():
                    record = saved.get(target["target_key"])
                    items.append({**target, "annotation": record})
                annotated = sum(item["annotation"] is not None for item in items)
                return _response(self, 200, {"data": {"items": items, "total": len(items), "annotated": annotated, "pending": len(items) - annotated}})
            if path.startswith("/api/annotations/"):
                target_key = unquote(path.rsplit("/", 1)[-1])
                target = get_target(target_key)
                if target is None:
                    return _error(self, 404, "404-ANNOTATION-001", "标注目标不存在")
                return _response(self, 200, {"data": {"target": target, "annotation": STORE.get_annotation(target_key)}})
            if path == "/api/history":
                return _response(self, 200, {"data": {"items": STORE.list_history()}})
            if path.startswith("/api/history/"):
                record = STORE.get_history(path.rsplit("/", 1)[-1])
                if record is None:
                    return _error(self, 404, "404-HISTORY-001", "历史记录不存在")
                return _response(self, 200, {"data": record})
            return _error(self, 404, "404-ROUTE-001", "接口不存在")
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            logging.error("GET %s failed: %s\n%s", path, exc, traceback.format_exc())
            return _error(self, 500, "500-SERVER-001", "本地服务处理失败")

    def _history(self, domain: str, title: str, payload: dict) -> dict | None:
        if not CONFIG.history_enabled:
            return None
        if CONFIG.history_mode == "async":
            global HISTORY_PENDING
            record_id = secrets.token_hex(12)
            created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            with HISTORY_LOCK:
                if HISTORY_PENDING < HISTORY_QUEUE_LIMIT:
                    HISTORY_PENDING += 1
                    try:
                        HISTORY_EXECUTOR.submit(_persist_history_async, domain, title, payload, record_id, created_at)
                    except Exception:
                        HISTORY_PENDING = max(0, HISTORY_PENDING - 1)
                    else:
                        return {"id": record_id, "domain": domain, "title": title, "created_at": created_at, "persist_status": "queued"}
        return STORE.save_history(domain, title, payload)

    def do_POST(self) -> None:  # noqa: N802
        if not self._admit():
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        try:
            payload = self._read_json()
            if path == "/api/bazi":
                active_version = STORE.get_settings().get("active_bazi_version", "bazi-ziping-0.1.0")
                cache_key = _request_digest(path, payload, f"{active_version}|stone-report-{CONFIG.stone_report_mode}")
                cached = CACHE.get(cache_key, copy_value=False)
                if cached is None:
                    chart = calculate_bazi({**payload, "school": "子平法", "rule_version": active_version})
                    report = build_report("bazi", chart, payload.get("question_category", "综合"))
                    report = _attach_stone_report("bazi", payload, chart, report)
                    cached = {"chart": chart, "report": report}
                    CACHE.set(cache_key, cached)
                history = self._history("bazi", "八字排盘", {"input": payload, **cached})
                return _response(self, 200, {"data": {**cached, "history": history}})
            if path == "/api/qigua":
                active_version = STORE.get_settings().get("active_meihua_version", "meihua-0.2.0")
                cache_key = _request_digest(path, payload, f"{active_version}|stone-report-{CONFIG.stone_report_mode}")
                cached = CACHE.get(cache_key, copy_value=False)
                if cached is None:
                    result = calculate_meihua({**payload, "school": "梅花易数", "rule_version": active_version})
                    report = build_report("meihua", result, payload.get("question_category", "综合"))
                    report = _attach_stone_report("meihua", payload, result, report)
                    cached = {"result": result, "report": report}
                    CACHE.set(cache_key, cached)
                history = self._history("meihua", "梅花易数", {"input": payload, **cached})
                return _response(self, 200, {"data": {**cached, "history": history}})
            if path == "/api/qimen":
                active_version = STORE.get_settings().get("active_qimen_version", "qimen-0.1.0")
                cache_key = _request_digest(path, payload, f"{active_version}|stone-report-{CONFIG.stone_report_mode}")
                cached = CACHE.get(cache_key, copy_value=False)
                if cached is None:
                    result = calculate_qimen({**payload, "school": "奇门遁甲", "rule_version": active_version})
                    report = build_report("qimen", result, payload.get("question_category", "综合"))
                    report = _attach_stone_report("qimen", payload, result, report)
                    cached = {"result": result, "report": report}
                    CACHE.set(cache_key, cached)
                history = self._history("qimen", "奇门遁甲", {"input": payload, **cached})
                return _response(self, 200, {"data": {**cached, "history": history}})
            if path == "/api/liuren":
                active_version = STORE.get_settings().get("active_liuren_version", "xiaoliuren-0.1.0")
                cache_key = _request_digest(path, payload, f"{active_version}|stone-report-{CONFIG.stone_report_mode}")
                cached = CACHE.get(cache_key, copy_value=False)
                if cached is None:
                    result = calculate_liuren({**payload, "school": "小六壬", "rule_version": active_version})
                    report = build_report("liuren", result, payload.get("question_category", "综合"))
                    report = _attach_stone_report("liuren", payload, result, report)
                    cached = {"result": result, "report": report}
                    CACHE.set(cache_key, cached)
                history = self._history("liuren", "小六壬", {"input": payload, **cached})
                return _response(self, 200, {"data": {**cached, "history": history}})
            if path == "/api/liuyao":
                active_version = STORE.get_settings().get("active_liuyao_version", "liuyao-0.1.0")
                cache_key = _request_digest(path, payload, f"{active_version}|stone-report-{CONFIG.stone_report_mode}")
                cached = CACHE.get(cache_key, copy_value=False)
                if cached is None:
                    result = calculate_liuyao({**payload, "school": "六爻", "rule_version": active_version})
                    report = build_report("liuyao", result, payload.get("question_category", "综合"))
                    report = _attach_stone_report("liuyao", payload, result, report)
                    cached = {"result": result, "report": report}
                    CACHE.set(cache_key, cached)
                history = self._history("liuyao", "六爻", {"input": payload, **cached})
                return _response(self, 200, {"data": {**cached, "history": history}})
            if path == "/api/settings":
                settings = STORE.set_settings(payload)
                CACHE.clear()
                return _response(self, 200, {"data": {"settings": settings}})
            if path == "/api/stone/generate":
                prompt = payload.get("prompt", "")
                max_tokens = payload.get("max_tokens", 512)
                async_mode = bool(payload.get("async")) or self.headers.get("Prefer", "").lower() == "respond-async"
                if async_mode:
                    if not isinstance(prompt, str) or not prompt.strip():
                        raise ValueError("prompt 不能为空")
                    try:
                        max_tokens = max(32, min(int(max_tokens), 1024))
                    except (TypeError, ValueError) as exc:
                        raise ValueError("max_tokens 必须是整数") from exc
                    with STONE_JOBS_LOCK:
                        active = sum(item["status"] in {"queued", "running"} for item in STONE_JOBS.values())
                    if active >= CONFIG.stone_queue_size:
                        return _error(self, 429, "429-STONE-001", "Stone 模型队列已满，请稍后重试")
                    job = _submit_stone_job(prompt, max_tokens)
                    if job is None:
                        return _error(self, 429, "429-STONE-001", "Stone 模型队列已满，请稍后重试")
                    return _response(self, 202, {"data": {**job, "status_url": f"/api/stone/jobs/{job['job_id']}"}})
                if not STONE_SEMAPHORE.acquire(blocking=False):
                    return _error(self, 429, "429-STONE-002", "Stone 模型正在处理，请使用 async 模式排队")
                try:
                    result = generate_stone(prompt, max_tokens, timeout_seconds=CONFIG.stone_timeout_seconds)
                finally:
                    STONE_SEMAPHORE.release()
                return _response(self, 200, {"data": result})
            if path == "/api/annotations":
                target_key = payload.get("target_key")
                target = get_target(target_key) if isinstance(target_key, str) else None
                if target is None:
                    raise ValueError("标注目标不存在")
                status = payload.get("status")
                confidence = payload.get("confidence")
                layer = payload.get("layer")
                if status not in {"accepted", "rejected", "needs_review", "reference_only"}:
                    raise ValueError("标注结论无效")
                if confidence not in {"high", "medium", "low"}:
                    raise ValueError("置信度无效")
                if layer not in {"algorithm", "interpretation", "philosophy", "reference"}:
                    raise ValueError("知识层级无效")
                quote = payload.get("evidence_quote", "")
                notes = payload.get("notes", "")
                if not isinstance(quote, str) or len(quote) > 5000:
                    raise ValueError("证据摘录不能超过 5000 字")
                if not isinstance(notes, str) or len(notes) > 10000:
                    raise ValueError("标注备注不能超过 10000 字")
                annotation = STORE.save_annotation(target_key, target["target_type"], status, {
                    "label": payload.get("label", ""),
                    "confidence": confidence,
                    "layer": layer,
                    "evidence_quote": quote,
                    "evidence_locator": payload.get("evidence_locator", ""),
                    "notes": notes,
                    "reviewer": payload.get("reviewer", ""),
                })
                return _response(self, 200, {"data": {"annotation": annotation}})
            return _error(self, 404, "404-ROUTE-002", "接口不存在")
        except ValueError as exc:
            return _error(self, 400, "400-INPUT-001", str(exc))
        except RuntimeError as exc:
            return _error(self, 503, "503-STONE-001", str(exc))
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            logging.error("POST %s failed: %s\n%s", path, exc, traceback.format_exc())
            return _error(self, 500, "500-SERVER-002", "本地计算失败")


def main() -> None:
    server = BoundedHTTPServer((CONFIG.bind_host, CONFIG.port), Handler)
    logging.info(
        "listening on http://%s:%s workers=%s max_inflight=%s cache=%s/%ss stone_workers=%s",
        CONFIG.bind_host,
        CONFIG.port,
        CONFIG.worker_threads,
        CONFIG.max_inflight,
        CONFIG.cache_max_items,
        CONFIG.cache_ttl_seconds,
        CONFIG.stone_workers,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STONE_EXECUTOR.shutdown(wait=False, cancel_futures=True)
        HISTORY_EXECUTOR.shutdown(wait=True, cancel_futures=True)
        server.server_close()


if __name__ == "__main__":
    main()
