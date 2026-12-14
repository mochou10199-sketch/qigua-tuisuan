"""Small standard-library load test for the bounded API.

Example (after starting ``python3 backend/server.py``):

    python3 backend/load_test.py --endpoint /api/health --requests 1000 --concurrency 1000
    python3 backend/load_test.py --endpoint /api/qigua --requests 1000 --concurrency 1000

This measures client-observed latency.  It does not claim that the optional
Stone neural generation is millisecond work; use its async endpoint for that
workload and measure job completion separately.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def _payload(endpoint: str) -> dict:
    if endpoint.endswith("/bazi"):
        return {
            "calendar_type": "solar",
            "birth_datetime": "1990-01-01T12:00",
            "gender": "male",
            "timezone_offset": 8,
            "zi_hour_rule": "zi_start_next_day",
        }
    if endpoint.endswith("/qigua"):
        return {"method": "manual", "upper": 1, "lower": 8, "moving_line": 1}
    return {}


def _one(url: str, endpoint: str, timeout: float) -> tuple[float, int, str]:
    body = _payload(endpoint)
    method = "POST" if body else "GET"
    request = Request(url, method=method)
    if body:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request.data = encoded
        request.add_header("Content-Type", "application/json")
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=timeout) as response:
            response.read()
            status = response.status
            detail = "ok"
    except HTTPError as exc:
        status = exc.code
        detail = f"http:{exc.code}"
    except URLError as exc:
        status = 0
        detail = f"network:{exc.reason}"
    except Exception as exc:  # pragma: no cover - diagnostic harness
        status = 0
        detail = f"error:{type(exc).__name__}"
    return (time.perf_counter() - started) * 1000, status, detail


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    index = min(len(values) - 1, round((percentile / 100) * (len(values) - 1)))
    return round(values[index], 3)


def main() -> None:
    parser = argparse.ArgumentParser(description="Qigua API concurrency smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--endpoint", default="/api/health")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=1000)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--warmup", type=int, default=5)
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        raise SystemExit("requests and concurrency must be positive")
    url = args.base_url.rstrip("/") + "/" + args.endpoint.lstrip("/")
    for _ in range(max(0, args.warmup)):
        _one(url, args.endpoint, args.timeout)
    started = time.perf_counter()
    results: list[tuple[float, int, str]] = []
    with ThreadPoolExecutor(max_workers=args.concurrency, thread_name_prefix="load") as executor:
        futures = [executor.submit(_one, url, args.endpoint, args.timeout) for _ in range(args.requests)]
        for future in as_completed(futures):
            results.append(future.result())
    elapsed = time.perf_counter() - started
    latencies = [item[0] for item in results]
    success = sum(item[1] == 200 for item in results)
    output = {
        "url": url,
        "requests": len(results),
        "concurrency": args.concurrency,
        "success": success,
        "errors": len(results) - success,
        "throughput_per_second": round(len(results) / elapsed, 3) if elapsed else None,
        "latency_ms": {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
            "max": round(max(latencies), 3) if latencies else None,
            "mean": round(statistics.mean(latencies), 3) if latencies else None,
        },
        "status_counts": {str(status): sum(item[1] == status for item in results) for status in sorted({item[1] for item in results})},
        "detail_counts": {detail: sum(item[2] == detail for item in results) for detail in sorted({item[2] for item in results})},
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

