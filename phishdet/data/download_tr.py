"""Türkiye kaynaklı ek veriyi indirir: Siber Güvenlik Başkanlığı (USOM) oltalama kayıtları ve
Tranco'daki .tr uzantılı meşru sitelerden tam adresler.

- USOM kayıtlarından yalnızca bağlantı türü "PH" (oltalama) olanlar alınır. Kayıtlar listeden okunur;
  listedeki adreslerin hiçbiri ziyaret edilmez.
- Meşru taraf için yalnızca Tranco sıralamasındaki siteler ziyaret edilir (crawl_benign ile aynı yöntem).
- --base ile verilen önceki ham veri sürümünün dosyaları (PhishTank, Tranco, meşru adresler) yeni sürüme
  kopyalanır; böylece önceki sürümle aynı temel veri üzerine ekleme yapılır.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

from ..config import DATA_RAW, USOM_API
from .crawl_benign import crawl, read_tranco

UA = "phishdet-research/1.0"
FIELDS = ["id", "url", "type", "desc", "source", "date", "criticality_level", "connectiontype"]


async def _page(session, sem, params: dict, page: int):
    async with sem:
        for attempt in range(5):
            try:
                async with session.get(USOM_API, params={**params, "page": page}) as r:
                    if r.status == 200:
                        return (await r.json(content_type=None)).get("models", [])
            except Exception:
                pass
            await asyncio.sleep(1.5 * (attempt + 1))
    return None


async def fetch_usom(out_csv: Path, pages: int, concurrency: int = 5) -> dict:
    """En yeni `pages` sayfa oltalama kaydı (alan adı ağırlıklı) + tam URL türündeki bütün oltalama kayıtları."""
    sem = asyncio.Semaphore(concurrency)
    rows, failed = {}, 0
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40), headers={"User-Agent": UA}) as s:
        async with s.get(USOM_API, params={"connectiontype": "PH", "type": "url"}) as r:
            url_pages = int((await r.json(content_type=None)).get("pageCount", 0))
        jobs = [({"connectiontype": "PH"}, p) for p in range(pages)] + [({"connectiontype": "PH", "type": "url"}, p) for p in range(url_pages)]
        tasks = [_page(s, sem, q, p) for q, p in jobs]
        for i, fut in enumerate(asyncio.as_completed(tasks), 1):
            models = await fut
            if models is None:
                failed += 1
            for m in models or []:
                if m.get("type") in ("domain", "url") and m.get("connectiontype") == "PH":
                    rows[m["id"]] = m
            if i % 300 == 0:
                print(f"USOM: {i}/{len(jobs)} sayfa, {len(rows)} kayıt", flush=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    return {"kayit": len(rows), "istenen_sayfa": len(jobs), "basarisiz_sayfa": failed}


def _entry(path: Path, source: str, extra: dict | None = None) -> dict:
    data = path.read_bytes()
    return {"kaynak": source, "dosya": path.name, "bayt": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "indirme_zamani_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **(extra or {})}


def main(version: str | None, base: str, pages: int, tr_domains: int):
    version = version or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out, src = DATA_RAW / version, DATA_RAW / base
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    for name in ("phishtank_online_valid.csv", "tranco_top1m.csv.zip", "benign_urls.csv", "benign_crawl.json"):
        if not (out / name).exists():
            shutil.copy2(src / name, out / name)
    manifest = {"surum": version, "temel_surum": base, "dosyalar": manifest["dosyalar"]}

    info = asyncio.run(fetch_usom(out / "usom_phishing.csv", pages))
    print("USOM:", info)
    manifest["dosyalar"].append(_entry(out / "usom_phishing.csv", USOM_API + "?connectiontype=PH", info))

    base_top = json.loads((out / "benign_crawl.json").read_text(encoding="utf-8"))["denenen_alan_adi"]
    doms = [(r, d) for r, d in read_tranco(out / "tranco_top1m.csv.zip", 1_000_000)[base_top:] if d.endswith(".tr")][:tr_domains]
    cinfo = asyncio.run(crawl(out / "tranco_top1m.csv.zip", out / "benign_urls_tr.csv", 0, 8, 120, doms=doms, info_name="benign_crawl_tr.json"))
    print("Meşru .tr:", cinfo)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", help="Sürüm etiketi (varsayılan: bugünün UTC tarihi)")
    ap.add_argument("--base", required=True, help="Temel alınacak ham veri sürümü (data/raw altında)")
    ap.add_argument("--pages", type=int, default=1000, help="USOM'dan alınacak en yeni sayfa sayısı (sayfa başına 20 kayıt)")
    ap.add_argument("--tr-domains", type=int, default=8000, help="Taranacak en çok .tr alan adı")
    a = ap.parse_args()
    print(main(a.version, a.base, a.pages, a.tr_domains))
