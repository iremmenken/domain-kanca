"""Tranco'daki meşru alan adlarının ana sayfalarından tam URL (yol + sorgu) toplar.

Tranco yalnızca alan adı verir; PhishTank ise tam URL. Meşru sınıfı yalnızca alan adlarından
kurmak, modelin "yolu olan URL oltalamadır" kısa yolunu öğrenmesine yol açar. Bu betik her
alan adının ana sayfasına tek bir istek atar ve aynı kayıtlı alan adına giden bağlantıları toplar.
Yalnızca Tranco'daki meşru siteler ziyaret edilir; oltalama sayfaları hiçbir zaman ziyaret edilmez.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import random
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import aiohttp

from ..config import SEED
from ..urls import clean_url, registered_domain

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) phishdet-research/1.0"
HREF = re.compile(rb"""<a\s[^>]*?href\s*=\s*["']([^"'#<>\s]{1,600})["']""", re.I)
MAX_BYTES = 400_000


def read_tranco(zip_path: Path, top_n: int) -> list[tuple[int, str]]:
    with zipfile.ZipFile(zip_path) as z:
        name = z.namelist()[0]
        rows = csv.reader(io.TextIOWrapper(z.open(name), encoding="utf-8"))
        out = []
        for rank, dom in rows:
            out.append((int(rank), dom.strip().lower()))
            if len(out) >= top_n:
                break
    return out


async def _one(session, sem, rank, dom, per_domain, rng):
    async with sem:
        for base in (f"https://{dom}/", f"https://www.{dom}/"):
            try:
                async with session.get(base, allow_redirects=True, max_redirects=5) as r:
                    if r.status != 200 or "html" not in r.headers.get("content-type", ""):
                        continue
                    body = await r.content.read(MAX_BYTES)
                    final = str(r.url)
            except Exception:
                continue
            reg = registered_domain(final)
            if not reg:
                continue
            links = set()
            for m in HREF.finditer(body):
                try:
                    u = clean_url(urljoin(final, m.group(1).decode("utf-8", "ignore")))
                except ValueError:
                    continue
                if u and registered_domain(u) == reg:
                    links.add(u)
            home = clean_url(final)
            links.discard(home)
            links = sorted(links)
            rng.shuffle(links)
            rows = [(home, rank, dom, "anasayfa")] if home else []
            rows += [(u, rank, dom, "baglanti") for u in links[:per_domain]]
            return rows
    return []


async def crawl(zip_path: Path, out_csv: Path, top_n: int, per_domain: int, concurrency: int,
                doms: list[tuple[int, str]] | None = None, info_name: str = "benign_crawl.json") -> dict:
    doms = doms if doms is not None else read_tranco(zip_path, top_n)
    rng = random.Random(SEED)
    sem = asyncio.Semaphore(concurrency)
    timeout = aiohttp.ClientTimeout(total=12, connect=6)
    conn = aiohttp.TCPConnector(limit=concurrency, ttl_dns_cache=300)
    rows, ok = [], 0
    async with aiohttp.ClientSession(timeout=timeout, connector=conn, headers={"User-Agent": UA,
                                     "Accept": "text/html", "Accept-Language": "en,tr;q=0.8"}) as s:
        tasks = [_one(s, sem, rank, d, per_domain, rng) for rank, d in doms]
        for i, fut in enumerate(asyncio.as_completed(tasks), 1):
            res = await fut
            if res:
                ok += 1
                rows.extend(res)
            if i % 2000 == 0:
                print(f"{i}/{len(doms)} alan adı işlendi, {ok} başarılı, {len(rows)} URL", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["url", "tranco_rank", "tranco_domain", "tur", "toplama_zamani_utc"])
        for r in sorted(set(rows), key=lambda x: (x[1], x[0])):
            w.writerow([*r, stamp])
    info = {"denenen_alan_adi": len(doms), "basarili_alan_adi": ok, "url_sayisi": len(set(rows)),
            "alan_adi_basina_en_fazla": per_domain, "toplama_zamani_utc": stamp}
    (out_csv.parent / info_name).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("raw_dir", type=Path, help="data/raw/<sürüm> klasörü")
    ap.add_argument("--top-n", type=int, default=15000)
    ap.add_argument("--per-domain", type=int, default=8)
    ap.add_argument("--concurrency", type=int, default=150)
    a = ap.parse_args()
    print(asyncio.run(crawl(a.raw_dir / "tranco_top1m.csv.zip", a.raw_dir / "benign_urls.csv",
                            a.top_n, a.per_domain, a.concurrency)))
