"""İstek sınırı ve kullanım sayaçları."""
from service.runtime import RateLimiter, UsageStats


def test_rate_limiter_disabled_allows_everything():
    rl = RateLimiter(0)
    assert all(rl.charge("a", 500) == 0 for _ in range(100))


def test_rate_limiter_blocks_then_refills():
    rl = RateLimiter(60)                       # dakikada 60 -> saniyede 1 jeton
    assert all(rl.charge("a", now=0.0) == 0 for _ in range(60))
    wait = rl.charge("a", now=0.0)
    assert 0 < wait <= 1.01
    assert rl.charge("b", now=0.0) == 0        # başka istemci etkilenmez
    assert rl.charge("a", now=0.5) > 0
    assert rl.charge("a", now=1.6) == 0        # süre geçince yeniden izin verilir


def test_rate_limiter_batch_cost_and_cap():
    rl = RateLimiter(30)
    assert rl.charge("a", cost=30, now=0.0) == 0
    assert rl.charge("a", cost=1, now=0.0) > 0
    assert rl.charge("c", cost=500, now=0.0) == 0   # kapasiteden büyük istek kapasite kadar sayılır, kilitlenmez


def test_rate_limiter_bounds_memory():
    rl = RateLimiter(60, max_clients=50)
    for i in range(500):
        rl.charge(f"istemci-{i}", now=float(i))
    assert len(rl._buckets) <= 50


def test_usage_stats_counts_without_storing_urls():
    u = UsageStats()
    u.record({"duzey": "yuksek", "llm_kullanildi": True, "gecikme_ms": 20.0, "url": "http://gizli.example/"})
    u.record({"duzey": "dusuk", "llm_kullanildi": False, "gecikme_ms": 10.0})
    u.record(None)
    u.limited()
    s = u.snapshot()
    assert s["toplam_denetim"] == 2 and s["gecersiz_adres"] == 1 and s["sinira_takilan_istek"] == 1
    assert s["duzeyler"] == {"yuksek": 1, "orta": 0, "belirsiz": 0, "dusuk": 1}
    assert s["llm_cagri_orani"] == 0.5 and s["gecikme"]["ornek"] == 2
    assert "gizli" not in repr(s) and "gizli" not in repr(vars(u))


def test_usage_stats_empty():
    s = UsageStats().snapshot()
    assert s["toplam_denetim"] == 0 and s["llm_cagri_orani"] is None and s["gecikme"] is None
