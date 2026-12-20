"""Tüm modelleri eğitir ve her değerlendirme kümesi için puanları kaydeder.

Çıktılar
- models/<sürüm>/*.joblib : sürümlenmiş modeller (özellik şeması ve hiperparametrelerle)
- results/<sürüm>/scores.joblib : her küme ve model için olasılık puanları (değerlendirme girdisi)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from datetime import datetime, timezone

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, RandomizedSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from . import __version__, adversarial
from .config import LLM_MODEL, MODELS, RESULTS, SEED
from .data.prepare import load_split
from .features import FEATURE_NAMES, feature_matrix
from .models import PARAM_SPACES, build, selected_feature_names

FEATURE_MODELS = ("lr", "rf", "gb")
N_ITER = {"lr": 7, "rf": 8, "gb": 12}


def log(msg: str):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def build_eval_sets(version: str) -> dict:
    """Normal, zamansal ve saldırı uygulanmış test kümelerini üretir."""
    sets = {}
    for name in ("val", "test", "temporal_test"):
        df = load_split(version, name)
        sets[name] = {"urls": df["url"].tolist(), "y": df["label"].to_numpy(),
                      "domains": df["registered_domain"].to_numpy()}
    test = load_split(version, "test")
    ph = test[test["label"] == 1]["url"].tolist()
    be = test[test["label"] == 0]["url"].tolist()
    y = np.r_[np.ones(len(ph), int), np.zeros(len(be), int)]
    for k, name in enumerate(adversarial.ALL + ("shortener",)):
        tr = adversarial.transform_many(name, ph, seed=SEED + 100 + k)
        changed = float(np.mean([a != b for a, b in zip(ph, tr)]))
        sets[f"adv_{name}"] = {"urls": tr + be, "y": y, "changed_ratio": changed}
    sets["adv_clean_reference"] = {"urls": ph + be, "y": y}
    # Sistem seçimi test kümelerine bakmadan yapılabilsin diye doğrulama kümesinin saldırı uygulanmış hali
    val = load_split(version, "val")
    vph, vbe = val[val["label"] == 1]["url"].tolist(), val[val["label"] == 0]["url"].tolist()
    sets["val_adv_combined"] = {"urls": adversarial.transform_many("combined", vph, seed=SEED + 200) + vbe,
                                "y": np.r_[np.ones(len(vph), int), np.zeros(len(vbe), int)]}
    return sets


def train_features(version: str, out_dir, sets: dict, scores: dict, meta: dict):
    train = load_split(version, "train")
    urls, y, groups = train["url"].tolist(), train["label"].to_numpy(), train["registered_domain"].to_numpy()
    t0 = time.time()
    X = feature_matrix(urls)
    log(f"Eğitim özellikleri: {X.shape}, {time.time() - t0:.1f} sn")
    aug_urls, aug_y = adversarial.augment_training(urls, y, seed=SEED + 7)
    X_aug = np.vstack([X, feature_matrix(aug_urls)])
    y_aug = np.r_[y, np.asarray(aug_y, int)]
    meta["egitim"] = {"ornek": len(urls), "oltalama": int(y.sum()), "saldiri_arttirma_eklenen": len(aug_urls)}
    Xs = {k: feature_matrix(v["urls"]) for k, v in sets.items()}

    for name in FEATURE_MODELS:
        t0 = time.time()
        search = RandomizedSearchCV(build(name), PARAM_SPACES[name], n_iter=N_ITER[name],
                                    scoring="average_precision", cv=GroupKFold(n_splits=3), random_state=SEED,
                                    n_jobs=4 if name == "lr" else 1, refit=True)
        search.fit(X, y, groups=groups)
        pipe = search.best_estimator_
        meta["modeller"][name] = {"en_iyi_parametreler": search.best_params_,
                                  "cv_pr_auc": float(search.best_score_),
                                  "secilen_ozellikler": selected_feature_names(pipe),
                                  "elenen_ozellikler": sorted(set(FEATURE_NAMES) - set(selected_feature_names(pipe))),
                                  "egitim_sn": round(time.time() - t0, 1)}
        log(f"{name}: CV PR-AUC={search.best_score_:.4f} {search.best_params_} ({time.time() - t0:.0f} sn)")
        adv = build(name).set_params(**search.best_params_).fit(X_aug, y_aug)
        for tag, model in ((name, pipe), (f"{name}_adv", adv)):
            joblib.dump({"pipeline": model, "feature_names": FEATURE_NAMES, "version": meta["model_surumu"],
                         "kind": "features", "name": tag}, out_dir / f"{tag}.joblib", compress=3)
            for k in sets:
                scores[k][tag] = model.predict_proba(Xs[k])[:, 1].astype(np.float32)
    return urls, y, groups, aug_urls, y_aug


def train_llm(out_dir, sets, scores, meta, urls, y, groups, aug_urls, y_aug, prompt_n: int):
    from .llm import LocalLLM

    llm = LocalLLM()
    log(f"LLM yüklendi: {llm.name} ({llm.device})")
    t0 = time.time()
    E = llm.embed_cached(urls, "train")
    log(f"Eğitim gömmeleri: {E.shape}, {time.time() - t0:.0f} sn")
    E_aug = np.vstack([E, llm.embed_cached(aug_urls, "train_aug")])
    Es = {k: llm.embed_cached(v["urls"], k) for k, v in sets.items()}

    def make(C):
        return Pipeline([("scale", StandardScaler()),
                         ("clf", LogisticRegression(C=C, max_iter=400, class_weight="balanced"))])

    # C, alan adı gruplu 3 katlı çapraz doğrulamayla seçilir (hız için eğitim alt örneklemi)
    from sklearn.metrics import average_precision_score
    rng = np.random.default_rng(SEED)
    sub = rng.choice(len(urls), size=min(len(urls), 30000), replace=False)
    best_C, best = None, -1
    for C in (0.003, 0.03, 0.3):
        aps = []
        for tr, te in GroupKFold(3).split(E[sub], y[sub], groups[sub]):
            m = make(C).fit(E[sub][tr], y[sub][tr])
            aps.append(average_precision_score(y[sub][te], m.predict_proba(E[sub][te])[:, 1]))
        log(f"llm_emb C={C}: CV PR-AUC={np.mean(aps):.4f}")
        if np.mean(aps) > best:
            best, best_C = float(np.mean(aps)), C
    meta["modeller"]["llm_emb"] = {"en_iyi_parametreler": {"C": best_C}, "cv_pr_auc": best, "llm": llm.name,
                                   "gomme_boyutu": int(E.shape[1])}
    for tag, (A, b) in {"llm_emb": (E, y), "llm_emb_adv": (E_aug, y_aug)}.items():
        m = make(best_C).fit(A, b)
        joblib.dump({"pipeline": m, "version": meta["model_surumu"], "kind": "llm_emb", "name": tag,
                     "llm": llm.name}, out_dir / f"{tag}.joblib", compress=3)
        for k in sets:
            scores[k][tag] = m.predict_proba(Es[k])[:, 1].astype(np.float32)

    # İstemle sınıflandırma (eğitimsiz). Maliyet nedeniyle her kümenin sabit bir alt örnekleminde ölçülür.
    r = random.Random(SEED)
    pos = [u for u, l in zip(urls, y) if l == 1 and len(u) < 90]
    neg = [u for u, l in zip(urls, y) if l == 0 and len(u) < 90]
    shots = []
    for a, b in zip(r.sample(pos, 3), r.sample(neg, 3)):
        shots += [(a, 1), (b, 0)]
    meta["modeller"]["llm_few"] = {"ornek_sayisi": len(shots)}
    for k, v in sets.items():
        if k.startswith("val_adv_"):   # yalnızca sistem seçiminde kullanılır; istem modelleri aday değildir
            continue
        n = len(v["urls"])
        idx = np.sort(np.random.default_rng(SEED).choice(n, size=min(n, prompt_n), replace=False))
        sub_urls = [v["urls"][i] for i in idx]
        scores[k]["_prompt_idx"] = idx
        # kesintide baştan başlamamak için küme başına istem puanları diske yazılır
        key = hashlib.sha256(("\n".join(sub_urls) + repr(shots) + llm.name).encode("utf-8", "surrogatepass")).hexdigest()[:16]
        cache = MODELS / "_embed_cache" / f"prompt_{k}_{key}.npz"
        if cache.exists():
            z = np.load(cache)
            scores[k]["llm_zero"], scores[k]["llm_few"] = z["zero"], z["few"]
        else:
            scores[k]["llm_zero"] = llm.prompt_scores(sub_urls)
            scores[k]["llm_few"] = llm.prompt_scores(sub_urls, shots=shots)
            np.savez(cache, zero=scores[k]["llm_zero"], few=scores[k]["llm_few"])
        log(f"istem puanları: {k} ({len(idx)} örnek)")


def main(version: str, skip_llm: bool = False, prompt_n: int = 3000):
    model_version = f"{__version__}+veri.{version}"
    out_dir = MODELS / model_version
    out_dir.mkdir(parents=True, exist_ok=True)
    res_dir = RESULTS / model_version
    res_dir.mkdir(parents=True, exist_ok=True)
    meta = {"model_surumu": model_version, "veri_surumu": version, "paket_surumu": __version__,
            "olusturma_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tohum": SEED,
            "ozellik_semasi": FEATURE_NAMES, "llm": LLM_MODEL, "modeller": {},
            "egitimde_gorulen_donusumler": list(adversarial.SEEN),
            "yalniz_testte_donusumler": list(adversarial.HELD_OUT)}
    sets = build_eval_sets(version)
    scores = {k: {} for k in sets}
    args = train_features(version, out_dir, sets, scores, meta)
    if not skip_llm:
        train_llm(out_dir, sets, scores, meta, *args, prompt_n=prompt_n)
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    joblib.dump({"sets": sets, "scores": scores, "model_version": model_version}, res_dir / "scores.joblib", compress=3)
    log(f"Bitti: {out_dir}")
    return model_version


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("version", help="data/processed altındaki veri sürümü")
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--prompt-n", type=int, default=3000)
    a = ap.parse_args()
    main(a.version, a.skip_llm, a.prompt_n)
