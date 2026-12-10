"""
Distributed (MongoDB TTL) + In-Memory Fallback Rate Limiter
Protects authentication, OTP, and account creation endpoints across
single-process and multi-worker deployments.
"""

import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple

_lock = threading.Lock()
_buckets: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int,
    db: Optional[Any] = None,
) -> Tuple[bool, int]:
    """
    Check if a request under `key` is within `max_requests` per `window_seconds`.
    Uses MongoDB `rate_limits` collection when `db` is provided (safe across
    multiple Gunicorn/Waitress workers), falling back to thread-safe in-memory
    sliding window if `db` is None or unavailable.

    Returns (allowed, retry_after_seconds).
    """
    if db is not None:
        try:
            now_dt = datetime.now(timezone.utc)
            cutoff_dt = now_dt - timedelta(seconds=window_seconds)
            col = db["rate_limits"]
            recent_count = col.count_documents({
                "key": key,
                "created_at": {"$gt": cutoff_dt},
            })
            if recent_count >= max_requests:
                oldest = col.find_one(
                    {"key": key, "created_at": {"$gt": cutoff_dt}},
                    sort=[("created_at", 1)],
                )
                if oldest and oldest.get("created_at"):
                    oldest_dt = oldest["created_at"]
                    if oldest_dt.tzinfo is None:
                        oldest_dt = oldest_dt.replace(tzinfo=timezone.utc)
                    elapsed = (now_dt - oldest_dt).total_seconds()
                    retry_after = max(1, int(window_seconds - elapsed) + 1)
                else:
                    retry_after = window_seconds
                return False, retry_after

            col.insert_one({
                "key": key,
                "created_at": now_dt,
                "expires_at": now_dt + timedelta(seconds=window_seconds + 60),
            })
            return True, 0
        except Exception:
            # Fall back to in-memory limiter if DB is temporarily unreachable
            pass

    now = time.monotonic()
    cutoff = now - window_seconds

    with _lock:
        q = _buckets[key]
        while q and q[0] <= cutoff:
            q.popleft()

        if len(q) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - q[0])) + 1)
            return False, retry_after

        q.append(now)
        return True, 0


def reset_rate_limits() -> None:
    """Clear all in-memory rate-limit buckets (intended for automated tests)."""
    with _lock:
        _buckets.clear()
