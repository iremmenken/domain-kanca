"""Canlı çalıştırma yardımcıları: istek sınırı ve kullanım istatistikleri.

Gizlilik: burada yalnızca sayaçlar tutulur. Hiçbir URL, alan adı veya IP adresi diske yazılmaz;
istek sınırı için IP adresleri yalnızca bellekte, kısa süreli ve özetlenmiş (SHA-256) olarak durur.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import Counter, deque

import numpy as np


class RateLimiter:
    """İstemci başına jeton kovası: dakikada `per_minute` URL. 0 ise sınır kapalıdır."""

    def __init__(self, per_minute: int, max_clients: int = 20000):
        self.capacity = float(per_minute)
        self.rate = per_minute / 60.0
        self.max_clients = max_clients
        self._buckets: dict[str, list[float]] = {}   # anahtar -> [jeton, son_zaman]
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.capacity > 0

    def charge(self, client: str, cost: int = 1, now: float | None = None) -> float:
        """İsteğe izin verilirse 0, verilmezse yeniden denemeden önce beklenecek saniyeyi döndürür."""
        if not self.enabled:
            return 0.0
        now = time.monotonic() if now is None else now
        cost = min(float(max(cost, 1)), self.capacity)
        key = hashlib.sha256(client.encode("utf-8", "replace")).hexdigest()[:16]
        with self._lock:
            if len(self._buckets) >= self.max_clients:      # belleği sınırla: dolmuş kovaları at
                full_after = self.capacity / self.rate
                self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < full_after}
                if len(self._buckets) >= self.max_clients:
                    self._buckets.clear()
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens >= cost:
                self._buckets[key] = [tokens - cost, now]
                return 0.0
            self._buckets[key] = [tokens, now]
            return (cost - tokens) / self.rate


class UsageStats:
    """Servis açıldığından beri toplu kullanım sayaçları (yalnızca bellekte)."""

    def __init__(self, window: int = 2000):
        self.started = time.time()
        self.levels: Counter = Counter()
        self.total = self.invalid = self.llm_used = self.rate_limited = 0
        self.latency = deque(maxlen=window)
        self._lock = threading.Lock()

    def record(self, result: dict | None):
        with self._lock:
            if result is None:
                self.invalid += 1
                return
            self.total += 1
            self.levels[result["duzey"]] += 1
            self.llm_used += bool(result.get("llm_kullanildi"))
            if "gecikme_ms" in result:
                self.latency.append(result["gecikme_ms"])

    def limited(self):
        with self._lock:
            self.rate_limited += 1

    def snapshot(self) -> dict:
        with self._lock:
            lat = np.asarray(self.latency, dtype=float)
            return {"calisma_suresi_sn": round(time.time() - self.started),
                    "toplam_denetim": self.total, "gecersiz_adres": self.invalid,
                    "sinira_takilan_istek": self.rate_limited,
                    "duzeyler": {k: self.levels.get(k, 0) for k in ("yuksek", "orta", "belirsiz", "dusuk")},
                    "llm_cagri_orani": self.llm_used / self.total if self.total else None,
                    "gecikme": {"ortanca_ms": float(np.median(lat)), "p95_ms": float(np.percentile(lat, 95)),
                                "ornek": int(lat.size)} if lat.size else None}
