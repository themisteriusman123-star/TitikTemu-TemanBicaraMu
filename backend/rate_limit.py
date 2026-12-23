"""Thread-safe sliding-window rate limiter."""
import threading
import time


class RateLimiter:
    def __init__(self, limit: int = 12, window_sec: int = 60, max_clients: int = 2000) -> None:
        self.limit = limit
        self.window_sec = window_sec
        self.max_clients = max_clients
        self._lock = threading.Lock()
        self._buckets: dict[str, list[float]] = {}

    def allow(self, client_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._buckets.get(client_id, []) if now - t < self.window_sec]
            if len(recent) >= self.limit:
                self._buckets[client_id] = recent
                return False
            recent.append(now)
            self._buckets[client_id] = recent

            if len(self._buckets) > self.max_clients:
                stale = [
                    ip
                    for ip, stamps in self._buckets.items()
                    if not stamps or now - stamps[-1] >= self.window_sec
                ]
                for ip in stale:
                    self._buckets.pop(ip, None)
        return True
