"""Ham verileri temizler ve alan adı gruplu + zamansal bölmeleri üretir.

Bölme kuralları
- Her kayıtlı alan adı tek bir bölmeye düşer (eğitim/doğrulama/test); böylece aynı alan adı
  hem eğitimde hem testte yer almaz.
- Zamansal test: PhishTank'e en son bildirilen %15'lik oltalama dilimi; eğitim/doğrulamada
  görülen alan adları çıkarılır. Meşru URL'lerin zaman damgası olmadığından zamansal testte
  normal testin meşru örnekleri kullanılır.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from ..config import DATA_PROCESSED, SEED
from ..urls import clean_url, parse_url

MAX_PER_DOMAIN_PHISH = 30
TEMPORAL_FRACTION = 0.15
SPLIT_BOUNDS = (("train", 0.70), ("val", 0.80), ("test", 1.0))


def _bucket(domain: str) -> str:
    h = int(hashlib.sha256(f"{SEED}:{domain}".encode()).hexdigest()[:12], 16) / float(1 << 48)
    for name, hi in SPLIT_BOUNDS:
        if h < hi:
            return name
    return "test"


def _clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    n0 = len(df)
    df = df.assign(url=df["url_raw"].map(clean_url))
    n_invalid = int(df["url"].isna().sum())
    df = df.dropna(subset=["url"])
    df = df.drop_duplicates(subset="url", keep="first")
    doms = []
    for u in df["url"]:
        try:
            doms.append(parse_url(u).registered_domain)
        except ValueError:
            doms.append(None)
    df = df.assign(registered_domain=doms).dropna(subset=["registered_domain"])
    return df, {"ham": n0, "gecersiz": n_invalid, "temiz": len(df)}


def prepare(raw_dir: Path) -> Path:
    version = raw_dir.name
    out = DATA_PROCESSED / version
    out.mkdir(parents=True, exist_ok=True)

    ph = pd.read_csv(raw_dir / "phishtank_online_valid.csv", dtype=str, on_bad_lines="skip")
    ph = ph.rename(columns={"url": "url_raw"})
    ph["time"] = pd.to_datetime(ph["submission_time"], errors="coerce", utc=True)
    n_ph_raw = len(ph)
    ph = ph.sort_values("time")
    n_dupe_ph = int(ph["url_raw"].map(clean_url).dropna().duplicated().sum())
    ph, st_ph = _clean(ph)
    st_ph["yinelenen"] = n_dupe_ph
    ph = ph.groupby("registered_domain", group_keys=False).tail(MAX_PER_DOMAIN_PHISH)
    st_ph["alan_adi_siniri_sonrasi"] = len(ph)
    ph = ph.sort_values("time").reset_index(drop=True)
    ph["label"], ph["source"] = 1, "phishtank"

    be = pd.read_csv(raw_dir / "benign_urls.csv", dtype=str).rename(columns={"url": "url_raw"})
    n_dupe_be = int(be["url_raw"].map(clean_url).dropna().duplicated().sum())
    be, st_be = _clean(be)
    st_be["yinelenen"] = n_dupe_be
    be = be[~be["url"].isin(set(ph["url"]))]
    be["label"], be["source"], be["time"] = 0, "tranco_tarama", pd.NaT

    cols = ["url", "label", "registered_domain", "source", "time"]
    cut = int(len(ph) * (1 - TEMPORAL_FRACTION))
    ph_old, ph_new = ph.iloc[:cut], ph.iloc[cut:]
    cutoff_time = ph_new["time"].min()

    base = pd.concat([ph_old[cols], be[cols]], ignore_index=True)
    base["split"] = base["registered_domain"].map(_bucket)
    parts = {s: base[base["split"] == s].drop(columns="split") for s in ("train", "val", "test")}
    seen = set(parts["train"]["registered_domain"]) | set(parts["val"]["registered_domain"])
    ph_new_unseen = ph_new[~ph_new["registered_domain"].isin(seen)][cols]
    parts["temporal_test"] = pd.concat([ph_new_unseen, parts["test"][parts["test"]["label"] == 0]],
                                       ignore_index=True)

    # sızıntı denetimi: bölmeler arasında ortak kayıtlı alan adı olmamalı
    d = {s: set(p["registered_domain"]) for s, p in parts.items()}
    assert not (d["train"] & d["val"]) and not (d["train"] & d["test"]) and not (d["val"] & d["test"])
    assert not (d["train"] & d["temporal_test"]) and not (d["val"] & d["temporal_test"])

    stats = {"surum": version, "phishtank": st_ph, "mesru": st_be,
             "phishtank_ham_satir": n_ph_raw,
             "zamansal_kesim_utc": str(cutoff_time),
             "zamansal_dilim_toplam": len(ph_new), "zamansal_dilim_gorulmemis_alan_adi": len(ph_new_unseen),
             "bolmeler": {}}
    for s, p in parts.items():
        p = p.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
        p.to_csv(out / f"{s}.csv", index=False)
        stats["bolmeler"][s] = {"toplam": len(p), "oltalama": int(p["label"].sum()),
                                "mesru": int((p["label"] == 0).sum()),
                                "alan_adi": int(p["registered_domain"].nunique())}
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def load_split(version: str, name: str) -> pd.DataFrame:
    return pd.read_csv(DATA_PROCESSED / version / f"{name}.csv", dtype={"url": str})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("raw_dir", type=Path)
    out = prepare(ap.parse_args().raw_dir)
    print(out)
    print((out / "stats.json").read_text(encoding="utf-8"))
