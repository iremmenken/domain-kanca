"""PhishTank ve Tranco ham verilerini indirir; tarih ve özet (SHA-256) bilgisiyle sürümler."""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..config import DATA_RAW, PHISHTANK_URL, TRANCO_URL

UA = "phishdet-research/1.0"


def _fetch(url: str, dest: Path) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    h = hashlib.sha256()
    n = 0
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 16):
            f.write(chunk)
            h.update(chunk)
            n += len(chunk)
    return {"kaynak": url, "dosya": dest.name, "bayt": n, "sha256": h.hexdigest(),
            "indirme_zamani_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def download(version: str | None = None) -> Path:
    version = version or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = DATA_RAW / version
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"surum": version, "dosyalar": []}
    manifest["dosyalar"].append(_fetch(PHISHTANK_URL, out / "phishtank_online_valid.csv"))
    manifest["dosyalar"].append(_fetch(TRANCO_URL, out / "tranco_top1m.csv.zip"))
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", help="Sürüm etiketi (varsayılan: bugünün UTC tarihi)")
    print(download(ap.parse_args().version))
