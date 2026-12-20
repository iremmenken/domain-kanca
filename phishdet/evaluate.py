"""Kaydedilmiş puanlardan ölçütleri, güven aralıklarını, gecikmeyi hesaplar; nihai sistemi seçer
ve deney raporunu (reports/deney_raporu.md) üretir."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

from . import adversarial
from .config import MEDIUM_FPR, MODELS, REPORTS, RESULTS, ROOT, SEED, TARGET_FPR, TARGET_P95_MS
from .models import TR_MODEL_NAMES

N_BOOT = 200
THR_BOOT = 500            # eşik seçimindeki alan adı kümeli yeniden örnekleme sayısı
THR_CONFIDENCE = 95       # eşik, yanlış pozitif oranının bu yüzdelik üst sınırı hedefi aşmayacak biçimde seçilir
SET_NAMES = {"test": "Normal test", "temporal_test": "Zamansal test", "adv_combined": "Saldırı (birleşik)"}


def fpr_threshold(y, s, fpr):
    """Doğrulama kümesinde yanlış pozitif oranını en fazla `fpr` yapan en küçük eşik (karar: puan > eşik)."""
    neg = np.sort(s[y == 0])
    k = int(np.ceil(len(neg) * (1 - fpr))) - 1
    return float(neg[min(max(k, 0), len(neg) - 1)])


def safe_fpr_threshold(y, s, domains, fpr, seed=SEED):
    """Yanlış pozitif oranının %95'lik üst sınırı `fpr` değerini aşmayan en küçük eşik.

    Doğrulama kümesindeki meşru URL'ler aynı alan adından geldiklerinde bağımsız değildir ve küme küçüktür;
    eşiği doğrudan yüzdelikten almak (fpr_threshold) hedefi yeni veride kolayca aşar. Burada alan adları
    yeniden örneklenir (kümeli bootstrap) ve eşik, yeniden örneklemelerin %95'inde hedefi sağlayacak
    biçimde seçilir. Yalnızca doğrulama verisi kullanılır.
    """
    neg, d = s[y == 0], domains[y == 0]
    u, inv = np.unique(d, return_inverse=True)
    rng = np.random.default_rng(seed)
    w = rng.multinomial(len(u), np.full(len(u), 1 / len(u)), size=THR_BOOT)[:, inv].astype(np.float32)
    tot = w.sum(1)
    cand = np.unique(neg)                      # artan; üst sınır eşik büyüdükçe azalır -> ikili arama

    def upper(t):
        return np.percentile((w * (neg > t)).sum(1) / tot, THR_CONFIDENCE)

    lo, hi = 0, len(cand) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if upper(cand[mid]) <= fpr:
            hi = mid
        else:
            lo = mid + 1
    return float(cand[lo])


def _logit(p):
    p = np.clip(np.asarray(p, dtype=np.float64), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def ensemble_score(f, l):
    """Özellik modeli ile LLM gömme sınıflandırıcısının logit ortalaması (olasılık ölçeğinde)."""
    return 1 / (1 + np.exp(-(_logit(f) + _logit(l)) / 2))


def point_metrics(y, s, thr):
    pred = s > thr
    tp = int((pred & (y == 1)).sum()); fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum()); tn = int((~pred & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"kesinlik": prec, "duyarlilik": rec, "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "yanlis_pozitif_orani": fp / (fp + tn) if fp + tn else 0.0,
            "dogruluk": (tp + tn) / len(y), "pr_auc": float(average_precision_score(y, s)),
            "roc_auc": float(roc_auc_score(y, s)), "karisiklik": {"tn": tn, "fp": fp, "fn": fn, "tp": tp}}


def with_ci(y, s, thr, rng):
    """Nokta tahmini + bootstrap (yeniden örnekleme) ile ortalama ve %95 güven aralığı."""
    base = point_metrics(y, s, thr)
    keys = [k for k in base if k != "karisiklik"]
    boot = {k: [] for k in keys}
    n = len(y)
    for _ in range(N_BOOT):
        idx = rng.integers(0, n, n)
        if y[idx].min() == y[idx].max():
            continue
        m = point_metrics(y[idx], s[idx], thr)
        for k in keys:
            boot[k].append(m[k])
    out = {"karisiklik": base["karisiklik"], "n": int(n), "oltalama": int(y.sum())}
    for k in keys:
        a = np.asarray(boot[k])
        out[k] = {"deger": base[k], "ortalama": float(a.mean()), "alt": float(np.percentile(a, 2.5)),
                  "ust": float(np.percentile(a, 97.5))}
    return out


def measure_latency(model_dir: Path, cfg: dict, urls, llm=None):
    from .predictor import Predictor
    p = Predictor(model_dir, config=cfg, llm=llm)
    for u in urls[:20]:
        p.predict(u)
    lat, used = [], 0
    for u in urls:
        t0 = time.perf_counter()
        r = p.predict(u)
        lat.append(1000 * (time.perf_counter() - t0))
        used += r["llm_kullanildi"]
    lat = np.asarray(lat)
    return {"ortanca_ms": float(np.median(lat)), "p95_ms": float(np.percentile(lat, 95)),
            "ortalama_ms": float(lat.mean()), "llm_cagri_orani": used / len(urls), "n": len(urls)}, p.llm


def measure_api(model_dir: Path, urls, port: int = 8765):
    """Servisi ayrı süreçte başlatır; uçtan uca HTTP gecikmesini ve süreç belleğini ölçer."""
    import httpx
    import psutil
    env = dict(os.environ, PHISHDET_MODEL_DIR=str(model_dir), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "service.app:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    try:
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=30) as c:
            for _ in range(240):
                try:
                    if c.get(base + "/health").json().get("durum") == "hazir":
                        break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("Servis başlatılamadı")
            for u in urls[:10]:
                c.post(base + "/v1/predict", json={"url": u})
            lat = []
            for u in urls:
                t0 = time.perf_counter()
                r = c.post(base + "/v1/predict", json={"url": u})
                lat.append(1000 * (time.perf_counter() - t0))
                assert r.status_code == 200, r.text
        ps = psutil.Process(proc.pid)
        rss = ps.memory_info().rss + sum(ch.memory_info().rss for ch in ps.children(recursive=True))
        lat = np.asarray(lat)
        return {"ortanca_ms": float(np.median(lat)), "p95_ms": float(np.percentile(lat, 95)),
                "bellek_mb": rss / 2**20, "n": len(urls)}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


def evaluate(model_version: str, skip_latency: bool = False) -> dict:
    res_dir, model_dir = RESULTS / model_version, MODELS / model_version
    blob = joblib.load(res_dir / "scores.joblib")
    sets, scores = blob["sets"], blob["scores"]
    meta = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(SEED)
    has_llm = "llm_emb" in scores["val"]
    yv = sets["val"]["y"]

    # --- kademeli yapı: en iyi özellik modeli + LLM gömme sınıflandırıcısı ---
    feat_adv = [m for m in ("lr_adv", "rf_adv", "gb_adv")]
    best_feat = max(feat_adv, key=lambda m: average_precision_score(yv, scores["val"][m]))
    band = None
    if has_llm:
        sf = scores["val"][best_feat]
        lo = float(np.quantile(sf[yv == 1], 0.01))   # altında oltalama çok seyrek
        hi = float(np.quantile(sf[yv == 0], 0.998))  # üstünde meşru çok seyrek
        if lo < hi:
            band = [lo, hi]
            for k in sets:
                f, l = scores[k][best_feat], scores[k]["llm_emb_adv"]
                scores[k]["cascade"] = np.where((f > lo) & (f < hi), lo + (hi - lo) * l, f).astype(np.float32)
                sets[k]["cascade_routed"] = float(((f > lo) & (f < hi)).mean())
        for k in sets:
            scores[k]["ensemble"] = ensemble_score(scores[k][best_feat], scores[k]["llm_emb_adv"]).astype(np.float32)

    models = [m for m in ("lr", "rf", "gb", "lr_adv", "rf_adv", "gb_adv", "llm_emb", "llm_emb_adv", "cascade",
                          "ensemble", "llm_zero", "llm_few") if m in scores["val"]]

    def ys(k, m):
        y, s = sets[k]["y"], scores[k][m]
        if m in ("llm_zero", "llm_few"):
            y = y[scores[k]["_prompt_idx"]]
        return y, s

    thr, thr_plain = {}, {}
    for m in models:
        y, s = ys("val", m)
        d = sets["val"]["domains"]
        if m in ("llm_zero", "llm_few"):
            d = d[scores["val"]["_prompt_idx"]]
        thr[m] = {"yuksek": safe_fpr_threshold(y, s, d, TARGET_FPR), "orta": safe_fpr_threshold(y, s, d, MEDIUM_FPR)}
        thr_plain[m] = {"yuksek": fpr_threshold(y, s, TARGET_FPR), "orta": fpr_threshold(y, s, MEDIUM_FPR)}

    eval_sets = ["test", "temporal_test"] + [f"adv_{n}" for n in adversarial.ALL] + ["adv_clean_reference", "adv_shortener"]
    metrics = {k: {} for k in eval_sets}
    for k in eval_sets:
        for m in models:
            y, s = ys(k, m)
            metrics[k][m] = with_ci(y, s, thr[m]["yuksek"], rng)
        print(f"ölçütler: {k}", flush=True)

    # --- dayanıklılık: temiz referansa göre duyarlılık ve PR-AUC düşüşü ---
    robust = {}
    for m in models:
        ref = metrics["adv_clean_reference"][m]
        robust[m] = {n: {"duyarlilik_dususu": ref["duyarlilik"]["deger"] - metrics[f"adv_{n}"][m]["duyarlilik"]["deger"],
                         "pr_auc_dususu": ref["pr_auc"]["deger"] - metrics[f"adv_{n}"][m]["pr_auc"]["deger"]}
                     for n in adversarial.ALL}

    # --- aday sistemler ---
    cands = {"features": {"sistem": "features", "ozellik_modeli": best_feat, "puan_modeli": best_feat}}
    if has_llm:
        cands["llm"] = {"sistem": "llm", "ozellik_modeli": best_feat, "llm_modeli": "llm_emb_adv", "puan_modeli": "llm_emb_adv"}
        if band:
            cands["cascade"] = {"sistem": "cascade", "ozellik_modeli": best_feat, "llm_modeli": "llm_emb_adv",
                                "kademe_bandi": band, "puan_modeli": "cascade"}
        cands["ensemble"] = {"sistem": "ensemble", "ozellik_modeli": best_feat, "llm_modeli": "llm_emb_adv",
                             "puan_modeli": "ensemble"}
    for c in cands.values():
        c["esikler"] = thr[c["puan_modeli"]]
        c["model_surumu"] = model_version

    r = np.random.default_rng(SEED + 1)
    lat_urls = [sets["test"]["urls"][i] for i in r.choice(len(sets["test"]["urls"]), 300, replace=False)]
    latency, api, llm = {}, None, None
    if not skip_latency:
        for name, cfg in cands.items():
            latency[name], llm = measure_latency(model_dir, cfg, lat_urls, llm)
            print(f"gecikme {name}: {latency[name]}", flush=True)

    # --- seçim kuralı ---
    def summary(c):
        m = c["puan_modeli"]
        pr = [metrics[k][m]["pr_auc"]["deger"] for k in ("test", "temporal_test", "adv_combined")]
        # seçim puanı yalnızca doğrulama verisinden hesaplanır; test sayıları raporlama içindir
        sel_sets = [k for k in ("val", "val_adv_combined") if k in sets]
        val_pr = {k: float(average_precision_score(sets[k]["y"], scores[k][m])) for k in sel_sets}
        return {"secim_puani": float(np.mean(list(val_pr.values()))), "dogrulama_pr_auc": val_pr,
                "pr_auc_ortalama": float(np.mean(pr)), "pr_auc": dict(zip(("test", "temporal_test", "adv_combined"), pr)),
                "test_fpr": metrics["test"][m]["yanlis_pozitif_orani"]["deger"],
                "test_duyarlilik": metrics["test"][m]["duyarlilik"]["deger"]}

    summ = {n: summary(c) for n, c in cands.items()}
    ok = [n for n in cands if skip_latency or latency[n]["p95_ms"] <= TARGET_P95_MS]
    ok = ok or list(cands)
    best = max(ok, key=lambda n: summ[n]["secim_puani"])
    # fark 0.002'den küçükse daha basit/ucuz olan tercih edilir (features < cascade < llm < ensemble)
    for simpler in ("features", "cascade", "llm"):
        if simpler in ok and simpler != best and summ[best]["secim_puani"] - summ[simpler]["secim_puani"] < 0.002:
            best = simpler
            break
    selected = dict(cands[best])
    selected["secim_gerekcesi"] = {"aday_ozetleri": summ, "gecikme": latency, "p95_siniri_ms": TARGET_P95_MS,
                                   "kural": "p95 gecikme sınırını sağlayan adaylar arasında doğrulama kümesinin "
                                            "normal ve birleşik saldırı uygulanmış hallerindeki ortalama PR-AUC'si "
                                            "en yüksek olan; fark 0,002'den küçükse daha basit olan. Test kümeleri "
                                            "seçimde kullanılmaz."}
    (model_dir / "selected.json").write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding="utf-8")

    if not skip_latency:
        del llm
        api = measure_api(model_dir, lat_urls)
        print(f"API: {api}", flush=True)

    sizes = {f.stem: f.stat().st_size / 2**20 for f in model_dir.glob("*.joblib")}
    # karşılaştırma: güvenlik payı olmayan (doğrudan yüzdelik) eşikle normal testteki sonuç
    plain_cmp = {}
    for m in models:
        y, s = ys("test", m)
        pm_ = point_metrics(y, s, thr_plain[m]["yuksek"])
        plain_cmp[m] = {"esik": thr_plain[m]["yuksek"], "yanlis_pozitif_orani": pm_["yanlis_pozitif_orani"],
                        "duyarlilik": pm_["duyarlilik"]}
    out = {"model_surumu": model_version, "meta": meta, "esikler": thr, "paysiz_esik_karsilastirmasi": plain_cmp,
           "esik_kurali": {"yeniden_ornekleme": THR_BOOT, "guven_yuzdesi": THR_CONFIDENCE},
           "secim_kurali": selected["secim_gerekcesi"]["kural"],
           "olcutler": metrics, "dayaniklilik": robust,
           "adaylar": cands, "aday_ozetleri": summ, "gecikme": latency, "api": api, "secilen": best,
           "en_iyi_ozellik_modeli": best_feat, "kademe_bandi": band, "model_boyutu_mb": sizes,
           "kademe_yonlendirme_orani": {k: sets[k].get("cascade_routed") for k in eval_sets},
           "donusum_uygulanma_orani": {k: sets[k].get("changed_ratio") for k in eval_sets},
           "hedefler": {"fpr": TARGET_FPR, "p95_ms": TARGET_P95_MS}, "n_bootstrap": N_BOOT}
    (res_dir / "metrics.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    make_figures(res_dir, sets, scores, models, ys, model_dir, best_feat)
    return out


def make_figures(res_dir, sets, scores, models, ys, model_dir, best_feat):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir = REPORTS / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    show = [m for m in ("lr", "rf", "gb", "gb_adv", "llm_emb_adv", "cascade", "ensemble", "llm_few") if m in models]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), sharey=True)
    for ax, (k, title) in zip(axes, SET_NAMES.items()):
        for m in show:
            y, s = ys(k, m)
            p, r, _ = precision_recall_curve(y, s)
            ax.plot(r, p, lw=1.6, label=f"{label(m)} ({average_precision_score(y, s):.3f})")
        ax.set_title(title); ax.set_xlabel("Duyarlılık"); ax.grid(alpha=.3); ax.legend(fontsize=7, loc="lower left")
    axes[0].set_ylabel("Kesinlik")
    fig.suptitle("Kesinlik-duyarlılık eğrileri (parantez içinde PR-AUC)")
    fig.tight_layout(); fig.savefig(fig_dir / "pr_egrileri.png", dpi=140); plt.close(fig)

    # genel SHAP önem sıralaması (seçilen özellik modeli, test alt örneklemi)
    from .features import FEATURE_LABELS, feature_matrix
    from .predictor import Explainer
    ex = Explainer(joblib.load(model_dir / f"{best_feat}.joblib")["pipeline"])
    rng = np.random.default_rng(SEED)
    urls = sets["test"]["urls"]
    X = feature_matrix([urls[i] for i in rng.choice(len(urls), min(1500, len(urls)), replace=False)])
    imp = np.mean([np.abs(ex.contributions(x)) for x in X], axis=0)
    order = np.argsort(imp)[-15:]
    fig, ax = plt.subplots(figsize=(8, 5.2))
    ax.barh([FEATURE_LABELS[ex.names[i]] for i in order], imp[order], color="#1f5fa8")
    ax.set_xlabel("Ortalama |SHAP katkısı| (logit)"); ax.set_title(f"En etkili 15 özellik – {label(best_feat)}")
    fig.tight_layout(); fig.savefig(fig_dir / "shap_onem.png", dpi=140); plt.close(fig)
    json.dump({ex.names[i]: float(imp[i]) for i in np.argsort(-imp)},
              open(res_dir / "shap_importance.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def label(m: str) -> str:
    base = m.replace("_adv", "")
    return TR_MODEL_NAMES.get(base, base) + (" + saldırı eğitimi" if m.endswith("_adv") else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model_version")
    ap.add_argument("--skip-latency", action="store_true")
    a = ap.parse_args()
    out = evaluate(a.model_version, a.skip_latency)
    from .report import write_report
    print(write_report(a.model_version))
    print("Seçilen sistem:", out["secilen"])
