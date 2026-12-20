"""Derin analiz: eşik eğrileri, kalibrasyon, dilim sonuçları, hata örnekleri, model uyumu,
özellik grubu çıkarma (ablation) ve öğrenme eğrisi.

Girdi: train.py ve evaluate.py çıktıları. Çıktı: results/<sürüm>/analysis.json.
Buradaki her sayı test kümelerinde ölçülür; hiçbir karar (eşik, seçim) bu çıktıya göre verilmez.
"""
from __future__ import annotations

import argparse
import json
import time

import joblib
import numpy as np
from sklearn.metrics import average_precision_score

from . import adversarial, detail
from .config import MODELS, RESULTS, SEED
from .data.prepare import load_split
from .evaluate import ensemble_score
from .features import FEATURE_NAMES, extract_features, feature_matrix
from .models import build
from .urls import parse_url

GROUPS = {
    "Uzunluk ve sayımlar": ["url_length", "host_length", "path_length", "query_length", "num_dots", "num_hyphens",
                            "num_digits", "digit_ratio", "num_special", "num_percent", "num_params", "path_depth",
                            "longest_token"],
    "Alan adı yapısı": ["subdomain_depth", "subdomain_length", "domain_length", "domain_digits", "domain_hyphens", "has_www"],
    "Kelime ve marka": ["suspicious_tokens", "hidden_suspicious_tokens", "brand_outside_domain"],
    "Karakter oyunları": ["is_punycode", "non_ascii_chars", "confusable_chars", "mixed_script"],
    "Entropi": ["url_entropy", "host_entropy"],
    "Üst düzey alan adı": ["tld_length", "tld_is_legacy", "tld_is_country", "tld_is_abused"],
    "Protokol ve adres biçimi": ["has_ip", "has_port", "is_https", "is_shortener", "double_slash_in_path", "has_at_symbol"],
}
assert sorted(sum(GROUPS.values(), [])) == sorted(FEATURE_NAMES)
ABL_SETS = ("test", "temporal_test", "adv_combined")


def log(msg):
    print(f"[analiz] {msg}", flush=True)


def defang(url: str) -> str:
    """Oltalama adresini tıklanamaz biçimde yazar (hxxp, [.]) - raporlarda yaygın uygulama."""
    scheme, _, rest = url.partition("://")
    host, slash, tail = rest.partition("/")
    return scheme.replace("http", "hxxp") + "://" + host.replace(".", "[.]") + slash + tail


def rates(y, s, thr):
    pred = s > thr
    pos, neg = y == 1, y == 0
    return {"n": int(len(y)), "oltalama": int(pos.sum()), "mesru": int(neg.sum()),
            "duyarlilik": float(pred[pos].mean()) if pos.any() else None,
            "yanlis_pozitif_orani": float(pred[neg].mean()) if neg.any() else None}


def threshold_curve(y, s, n=201):
    grid = np.linspace(0, 1, n)
    pos, neg = s[y == 1], s[y == 0]
    out = []
    for t in grid:
        tp, fp = int((pos > t).sum()), int((neg > t).sum())
        rec, fpr = tp / len(pos), fp / len(neg)
        prec = tp / (tp + fp) if tp + fp else 1.0
        out.append({"esik": round(float(t), 4), "duyarlilik": rec, "yanlis_pozitif_orani": fpr, "kesinlik": prec,
                    "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0})
    return out


def histogram(y, s, bins=20):
    edges = np.linspace(0, 1, bins + 1)
    return {"kenarlar": edges.round(3).tolist(),
            "oltalama": np.histogram(s[y == 1], edges)[0].tolist(), "mesru": np.histogram(s[y == 0], edges)[0].tolist()}


def calibration(y, s, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(s, edges[1:-1]), 0, bins - 1)
    rows, ece = [], 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            rows.append({"aralik": [float(edges[b]), float(edges[b + 1])], "n": int(m.sum()),
                         "ortalama_puan": float(s[m].mean()), "gozlenen_oran": float(y[m].mean())})
            ece += m.mean() * abs(s[m].mean() - y[m].mean())
    return {"kutular": rows, "brier": float(np.mean((s - y) ** 2)), "ece": float(ece)}


def slices(y, s, thr, X):
    col = {n: X[:, i] for i, n in enumerate(FEATURE_NAMES)}
    tld = np.where(col["tld_is_legacy"] == 1, "Yaygın (com, org, net...)",
                   np.where(col["tld_is_abused"] == 1, "Kötüye kullanımı sık",
                            np.where(col["tld_is_country"] == 1, "Ülke kodlu", "Diğer")))
    length = np.select([col["url_length"] < 30, col["url_length"] < 60, col["url_length"] < 100], ["30'dan kısa", "30-59", "60-99"], "100 ve üstü")
    defs = {"Üst düzey alan adı türü": tld,
            "Protokol": np.where(col["is_https"] == 1, "https", "http"),
            "Adres uzunluğu (karakter)": length,
            "Alt alan adı": np.where(col["subdomain_depth"] == 0, "Yok (veya yalnız www)", np.where(col["subdomain_depth"] == 1, "1 katman", "2 ve üstü")),
            "Yol": np.where(col["path_depth"] == 0, "Yalnız ana sayfa", "Yolu var")}
    out = {}
    for name, lab in defs.items():
        rows = []
        for v in sorted(set(lab), key=lambda v: -int((lab == v).sum())):
            m = lab == v
            rows.append({"dilim": str(v), **rates(y[m], s[m], thr)})
        out[name] = rows
    return out


def error_examples(urls, y, s, thr, k=15):
    def describe(u, score, phishing):
        p = parse_url(u)
        fs = [b for b in detail.findings(p, extract_features(p)) if b["siddet"] in ("uyari", "dikkat")]
        return {"adres": defang(u) if phishing else u, "puan": round(100 * float(score), 1),
                "kayitli_alan_adi": p.registered_domain, "bulgular": [b["baslik"] for b in fs]}

    s = np.asarray(s, dtype=float)
    fn = [i for i in np.argsort(s) if y[i] == 1 and s[i] <= thr][:k]
    fp = [i for i in np.argsort(-s) if y[i] == 0 and s[i] > thr][:k]
    all_fn = [i for i in range(len(y)) if y[i] == 1 and s[i] <= thr]
    all_fp = [i for i in range(len(y)) if y[i] == 0 and s[i] > thr]

    def reasons(idx):
        c = {}
        for i in idx:
            p = parse_url(urls[i])
            fs = [b["baslik"] for b in detail.findings(p, extract_features(p)) if b["siddet"] in ("uyari", "dikkat")]
            key = fs[0] if fs else "Adres metninde bilinen bir işaret yok"
            c[key] = c.get(key, 0) + 1
        return [{"bulgu": k_, "adet": v} for k_, v in sorted(c.items(), key=lambda kv: -kv[1])]

    return {"kacirilan_oltalama": {"toplam": len(all_fn), "baslica_bulgu_dagilimi": reasons(all_fn),
                                   "ornekler": [describe(urls[i], s[i], True) for i in fn]},
            "yanlis_alarm": {"toplam": len(all_fp), "baslica_bulgu_dagilimi": reasons(all_fp),
                             "ornekler": [describe(urls[i], s[i], False) for i in fp]}}


def agreement(y, f, l, tf, tl):
    pf, pl = f > tf, l > tl
    out = {}
    for name, m in (("oltalama", y == 1), ("mesru", y == 0)):
        out[name] = {"ikisi_de_oltalama": int((pf & pl & m).sum()), "yalniz_ozellik_modeli": int((pf & ~pl & m).sum()),
                     "yalniz_dil_modeli": int((~pf & pl & m).sum()), "ikisi_de_mesru": int((~pf & ~pl & m).sum())}
    out["uyum_orani"] = float((pf == pl).mean())
    return out


def guard_effect(sets, scores, pm, t_med, t_high):
    """Kural korumasının (resmi kurum taklidi -> en az Orta risk) test kümelerindeki etkisi."""
    out = {}
    for k in ("test", "temporal_test"):
        y, s = sets[k]["y"], scores[k][pm].astype(float)
        hit = np.array([bool(detail.official_imitation(parse_url(u))) for u in sets[k]["urls"]])
        row = {}
        for name, m in (("oltalama", y == 1), ("mesru", y == 0)):
            row[name] = {"toplam": int(m.sum()), "kurala_uyan": int((hit & m).sum()), "dusukten_ortaya_cikan": int((hit & m & (s <= t_med)).sum()),
                         "orta_ustu_oran_once": float((s[m] > t_med).mean()), "orta_ustu_oran_sonra": float(((s > t_med) | hit)[m].mean())}
        out[k] = row
    return out


SOURCE_TR = {"phishtank": "PhishTank (oltalama)", "usom": "Siber Güvenlik Başkanlığı (oltalama)",
             "tranco_tarama": "Tranco (meşru)", "tranco_tarama_tr": "Tranco, .tr siteleri (meşru)"}


def by_source(version, sets, scores, pm, t_med, t_high):
    """Test kümelerinde kaynağa göre sonuçlar: her kaynağın adreslerinin ne kadarı orta/yüksek risk sayılıyor."""
    out = {}
    for k in ("test", "temporal_test"):
        df = load_split(version, k)
        assert df["url"].tolist() == sets[k]["urls"]
        src, s = df["source"].to_numpy(), scores[k][pm].astype(float)
        out[k] = [{"kaynak": name, "ad": SOURCE_TR.get(name, name), "sinif": "oltalama" if sets[k]["y"][src == name][0] == 1 else "mesru",
                   "n": int((src == name).sum()), "yuksek_risk_orani": float((s[src == name] > t_high).mean()),
                   "orta_ustu_orani": float((s[src == name] > t_med).mean())} for name in sorted(set(src))]
    return out


def compare_with_previous(version, prev_version, sets, scores, pm, t_med, t_high, n_max=1500):
    """Önceki model sürümü ile yenisini aynı test adreslerinde karşılaştırır (kaynak başına en çok n_max örnek).

    Önceki modelin eğitim kümesi, alan adı bölmesi aynı kurala göre yapıldığı için bu test adreslerinin alan
    adlarını içermez. Her model kendi eşikleriyle değerlendirilir.
    """
    from .llm import LocalLLM
    from .predictor import Predictor
    old = Predictor(MODELS / prev_version, llm=LocalLLM())
    df = load_split(version, "test")
    assert df["url"].tolist() == sets["test"]["urls"]
    rng = np.random.default_rng(SEED)
    src, new_s, y = df["source"].to_numpy(), scores["test"][pm].astype(float), sets["test"]["y"]
    idx = np.concatenate([rng.permutation(np.flatnonzero(src == name))[:n_max] for name in sorted(set(src))])
    urls = [sets["test"]["urls"][i] for i in idx]
    f = old.pipe.predict_proba(feature_matrix(urls))[:, 1]
    if old.system == "features":
        old_s = f
    else:
        E = np.vstack([old.llm.embed(urls[i:i + 32]) for i in range(0, len(urls), 32)])
        l = old.llm_clf.predict_proba(E)[:, 1]
        old_s = l if old.system == "llm" else ensemble_score(f, l) if old.system == "ensemble" else np.where((f > old.lo) & (f < old.hi), old.lo + (old.hi - old.lo) * l, f)
    rows = []
    for name in sorted(set(src)):
        m = src[idx] == name
        rows.append({"kaynak": name, "ad": SOURCE_TR.get(name, name), "sinif": "oltalama" if y[idx][m][0] == 1 else "mesru", "n": int(m.sum()),
                     "onceki": {"yuksek_risk_orani": float((old_s[m] > old.t_high).mean()), "orta_ustu_orani": float((old_s[m] > old.t_med).mean())},
                     "yeni": {"yuksek_risk_orani": float((new_s[idx][m] > t_high).mean()), "orta_ustu_orani": float((new_s[idx][m] > t_med).mean())}})
    pairs = {}
    for label_, a, b in (("Türkiye alt kümesi", "usom", "tranco_tarama_tr"), ("Uluslararası alt küme", "phishtank", "tranco_tarama")):
        m = np.isin(src[idx], (a, b))
        if m.any() and len(set(y[idx][m])) == 2:
            pairs[label_] = {"n": int(m.sum()), "onceki_pr_auc": float(average_precision_score(y[idx][m], old_s[m])), "yeni_pr_auc": float(average_precision_score(y[idx][m], new_s[idx][m]))}
    return {"onceki_surum": prev_version, "onceki_sistem": old.system, "kaynaklar": rows, "alt_kumeler": pairs}


def ablation_and_learning(version: str, meta: dict, sets: dict, log_=log):
    train = load_split(version, "train")
    urls, y, groups = train["url"].tolist(), train["label"].to_numpy(), train["registered_domain"].to_numpy()
    X = feature_matrix(urls)
    aug_urls, aug_y = adversarial.augment_training(urls, y, seed=SEED + 7)
    Xa, ya = np.vstack([X, feature_matrix(aug_urls)]), np.r_[y, np.asarray(aug_y, int)]
    Xs = {k: feature_matrix(sets[k]["urls"]) for k in ABL_SETS}
    params = meta["modeller"]["gb"]["en_iyi_parametreler"]

    def fit_eval(Xtr, ytr, drop=()):
        idx = [FEATURE_NAMES.index(n) for n in drop]
        Xt = Xtr.copy()
        Xt[:, idx] = 0                      # sabit sütun, model hattındaki özellik seçiminde elenir
        m = build("gb").set_params(**params).fit(Xt, ytr)
        res = {}
        for k in ABL_SETS:
            Xe = Xs[k].copy()
            Xe[:, idx] = 0
            res[k] = float(average_precision_score(sets[k]["y"], m.predict_proba(Xe)[:, 1]))
        return res

    t0 = time.time()
    full = fit_eval(Xa, ya)
    abl = [{"grup": "Tüm özellikler", "ozellik_sayisi": len(FEATURE_NAMES), "pr_auc": full, "fark": {k: 0.0 for k in ABL_SETS}}]
    for name, feats in GROUPS.items():
        r = fit_eval(Xa, ya, drop=feats)
        abl.append({"grup": name, "ozellik_sayisi": len(feats), "ozellikler": feats, "pr_auc": r,
                    "fark": {k: r[k] - full[k] for k in ABL_SETS}})
        log_(f"çıkarma: {name} -> test {r['test']:.4f} ({r['test'] - full['test']:+.4f}), {time.time() - t0:.0f} sn")

    rng = np.random.default_rng(SEED)
    doms = rng.permutation(np.unique(groups))
    curve = []
    for frac in (0.05, 0.1, 0.25, 0.5, 1.0):
        keep = np.isin(groups, doms[: max(1, int(len(doms) * frac))])
        m = build("gb").set_params(**params).fit(X[keep], y[keep])
        curve.append({"oran": frac, "ornek": int(keep.sum()), "alan_adi": int(len(doms) * frac),
                      "pr_auc": {k: float(average_precision_score(sets[k]["y"], m.predict_proba(Xs[k])[:, 1])) for k in ("test", "temporal_test")}})
        log_(f"öğrenme eğrisi: %{100 * frac:.0f} ({int(keep.sum())} örnek) -> test {curve[-1]['pr_auc']['test']:.4f}")
    return abl, curve, Xs["test"]


def main(model_version: str, prev_version: str | None = None):
    res_dir = RESULTS / model_version
    blob = joblib.load(res_dir / "scores.joblib")
    sets, scores = blob["sets"], blob["scores"]
    R = json.loads((res_dir / "metrics.json").read_text(encoding="utf-8"))
    meta = json.loads((MODELS / model_version / "meta.json").read_text(encoding="utf-8"))
    best_feat, thr = R["en_iyi_ozellik_modeli"], R["esikler"]
    has_llm = "llm_emb_adv" in scores["test"]
    if has_llm:
        for k in sets:
            scores[k]["ensemble"] = ensemble_score(scores[k][best_feat], scores[k]["llm_emb_adv"]).astype(np.float32)
            if R.get("kademe_bandi"):
                lo, hi = R["kademe_bandi"]
                f, l = scores[k][best_feat], scores[k]["llm_emb_adv"]
                scores[k]["cascade"] = np.where((f > lo) & (f < hi), lo + (hi - lo) * l, f).astype(np.float32)
    pm = R["adaylar"][R["secilen"]]["puan_modeli"]
    t_high = thr[pm]["yuksek"]
    y, s = sets["test"]["y"], scores["test"][pm].astype(float)
    log(f"puan modeli: {pm}, eşik {t_high:.4f}")

    abl, curve, X_test = ablation_and_learning(meta["veri_surumu"], meta, sets)
    out = {"model_surumu": model_version, "puan_modeli": pm, "esik_yuksek": t_high, "esik_orta": thr[pm]["orta"],
           "esik_egrisi": {k: threshold_curve(sets[k]["y"], scores[k][pm].astype(float)) for k in ("test", "temporal_test")},
           "puan_dagilimi": histogram(y, s),
           "kalibrasyon": {m: calibration(y, scores["test"][m].astype(float)) for m in dict.fromkeys((pm, best_feat, "lr")) if m in scores["test"]},
           "dilimler": slices(y, s, t_high, X_test),
           "hatalar": error_examples(sets["test"]["urls"], y, s, t_high),
           "kaynaga_gore": by_source(meta["veri_surumu"], sets, scores, pm, thr[pm]["orta"], t_high),
           "surum_karsilastirma": compare_with_previous(meta["veri_surumu"], prev_version, sets, scores, pm, thr[pm]["orta"], t_high) if prev_version else None,
           "kural_korumasi": guard_effect(sets, scores, pm, thr[pm]["orta"], t_high),
           "model_uyumu": agreement(y, scores["test"][best_feat], scores["test"]["llm_emb_adv"], thr[best_feat]["yuksek"],
                                    thr["llm_emb_adv"]["yuksek"]) if has_llm else None,
           "ozellik_grubu_cikarma": {"model": "gb_adv ile aynı ayarlar", "gruplar": abl},
           "ogrenme_egrisi": curve}
    (res_dir / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"yazıldı: {res_dir / 'analysis.json'}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model_version")
    ap.add_argument("--onceki", help="Karşılaştırılacak önceki model sürümü")
    a = ap.parse_args()
    main(a.model_version, a.onceki)
