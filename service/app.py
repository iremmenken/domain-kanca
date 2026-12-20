"""Sürümlenmiş tahmin servisi (FastAPI).

Gizlilik: gelen URL'ler diske yazılmaz, günlüğe kaydedilmez ve üçüncü taraf bir hizmete gönderilmez;
sayfa içeriği istenmez. Varsayılan kullanım yerel makinedir (127.0.0.1). İnternete açık çalıştırma için
ortam değişkenleri:

- PHISHDET_PUBLIC=1        : panel metinleri "canlı" ortama göre gösterilir
- PHISHDET_SYSTEM=cascade  : seçilen sistem yerine başka bir aday sistemle çalış (ör. GPU'suz sunucu)
- PHISHDET_RATE_LIMIT=60   : istemci başına dakikada en çok URL (0 = sınırsız)
- PHISHDET_BATCH_MAX=50    : toplu denetimde istek başına en çok URL
- PHISHDET_TRUST_PROXY=1   : istemci adresi X-Forwarded-For başlığından okunur (ters vekil arkasında)
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

import json
import random

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from phishdet import __version__, adversarial
from phishdet.config import DATA_PROCESSED, REPORTS, RESULTS
from phishdet.evaluate import label
from phishdet.predictor import Predictor, latest_model_dir
from phishdet.urls import MAX_URL_LENGTH
from service.runtime import RateLimiter, UsageStats

PUBLIC = os.environ.get("PHISHDET_PUBLIC") == "1"
SYSTEM_OVERRIDE = os.environ.get("PHISHDET_SYSTEM") or None
BATCH_MAX = max(1, min(200, int(os.environ.get("PHISHDET_BATCH_MAX", "200"))))
TRUST_PROXY = os.environ.get("PHISHDET_TRUST_PROXY") == "1"
limiter = RateLimiter(int(os.environ.get("PHISHDET_RATE_LIMIT", "0")))
usage = UsageStats()
INVALID = "Geçersiz veya desteklenmeyen URL (yalnızca http/https)."

state: dict = {}


def client_id(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if fwd:
            return fwd
    return request.client.host if request.client else "bilinmiyor"


def charge(request: Request, cost: int = 1):
    """İstek sınırını uygular; aşılırsa 429 ve Retry-After döndürür."""
    wait = limiter.charge(client_id(request), cost)
    if wait > 0:
        usage.limited()
        secs = int(wait) + 1
        raise HTTPException(status_code=429, headers={"Retry-After": str(secs)},
                            detail=f"İstek sınırı aşıldı. Lütfen {secs} saniye sonra yeniden deneyin.")


def load_predictor() -> Predictor:
    env_dir = os.environ.get("PHISHDET_MODEL_DIR")
    model_dir = Path(env_dir) if env_dir else latest_model_dir()
    cfg = None
    if SYSTEM_OVERRIDE:   # aday sistemlerin eşikleri değerlendirme çıktısında kayıtlıdır
        cands = json.loads((RESULTS / model_dir.name / "metrics.json").read_text(encoding="utf-8"))["adaylar"]
        if SYSTEM_OVERRIDE not in cands:
            raise RuntimeError(f"PHISHDET_SYSTEM={SYSTEM_OVERRIDE!r} geçersiz; seçenekler: {sorted(cands)}")
        cfg = cands[SYSTEM_OVERRIDE]
    return Predictor(model_dir, config=cfg)


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["predictor"] = load_predictor()
    state["predictor"].predict("https://example.com/")  # ısınma: ilk istek gecikmesini önler
    yield
    state.clear()


app = FastAPI(title="Oltalama URL Tespit Servisi", version=__version__, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"^(chrome-extension|moz-extension|edge-extension)://.*$",
                   allow_methods=["POST", "GET"], allow_headers=["Content-Type"])

# Panel yalnızca kendi betik ve stil dosyalarını kullanır. Hugging Face Spaces sayfayı çerçeve içinde gösterdiği
# için çerçeveleme yalnızca o kaynağa açıktır. /docs (Swagger) dış kaynak yüklediğinden bu politika dışındadır.
CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'self' https://huggingface.co")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        resp.headers.setdefault("Content-Security-Policy", CSP)
    return resp


class PredictRequest(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH, description="Değerlendirilecek URL (yalnızca metin)")
    aciklama: bool = Field(default=True, description="En etkili özellikler döndürülsün mü")
    ayrinti: bool = Field(default=False, description="Ayrıntılı inceleme (adres bölümleri, bulgular, puanın "
                                                     "oluşumu, tüm özellik katkıları, öneriler) döndürülsün mü")


class Feature(BaseModel):
    ozellik: str
    aciklama: str
    deger: str
    katki: float
    yon: str


class UrlPartsOut(BaseModel):
    sema: str
    alt_alan_adi: str
    kayitli_alan_adi: str
    kapi: int | None
    yol: str
    sorgu: str
    ip: bool


class PredictResponse(BaseModel):
    risk_puani: float
    duzey: str
    duzey_etiketi: str
    en_etkili_ozellikler: list[Feature]
    notlar: list[str]
    kural_korumasi: bool = False
    kural_duzeyi: str | None = None
    model_surumu: str
    sistem: str
    llm_kullanildi: bool
    parcalar: UrlPartsOut
    ozet: dict
    gecikme_ms: float
    ayrinti: dict | None = None


@app.get("/health")
def health():
    return {"durum": "hazir" if "predictor" in state else "yukleniyor", "api_surumu": "v1", "paket_surumu": __version__}


@app.get("/v1/model")
def model_info():
    p: Predictor = state["predictor"]
    return {"model_surumu": p.version, "sistem": p.system, "ozellik_modeli": p.cfg["ozellik_modeli"],
            "llm_modeli": p.cfg.get("llm_modeli") if p.system != "features" else None,
            "esikler": p.cfg["esikler"], "ozellik_sayisi": len(p.explainer.names),
            "ortam": "canli" if PUBLIC else "yerel", "toplu_sinir": BATCH_MAX,
            "istek_siniri_dakika": int(limiter.capacity) if limiter.enabled else None}


@app.post("/v1/predict", response_model=PredictResponse)
def predict(req: PredictRequest, request: Request):
    charge(request)
    try:
        r = state["predictor"].predict(req.url, explain=req.aciklama, detail=req.ayrinti)
    except ValueError:
        usage.record(None)
        raise HTTPException(status_code=422, detail=INVALID)
    usage.record(r)
    return r


@app.get("/v1/stats")
def stats():
    """Servis açıldığından beri toplu kullanım sayaçları. URL, alan adı veya IP adresi içermez."""
    return usage.snapshot()


# ---------------------------------------------------------------------------------------------
# Web paneli ve panelin kullandığı ek uç noktalar
# ---------------------------------------------------------------------------------------------
PANEL_DIR = Path(__file__).parent / "panel"
(REPORTS / "figures").mkdir(parents=True, exist_ok=True)
app.mount("/panel", StaticFiles(directory=PANEL_DIR), name="panel")
app.mount("/figures", StaticFiles(directory=REPORTS / "figures"), name="figures")


@app.get("/", include_in_schema=False)
def panel_index():
    return FileResponse(PANEL_DIR / "index.html")


class BatchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=200)


@app.post("/v1/batch")
def batch(req: BatchRequest, request: Request):
    """Birden çok URL'yi tek istekte puanlar. Her satır için bulgular, iki modelin puanı ve en etkili
    özellikler de döner. Geçersiz satırlar ayrıca işaretlenir."""
    urls = [u.strip() for u in req.urls if u.strip()]
    if len(urls) > BATCH_MAX:
        raise HTTPException(status_code=413, detail=f"Bir istekte en fazla {BATCH_MAX} adres gönderilebilir.")
    if not urls:
        raise HTTPException(status_code=422, detail="En az bir adres girin.")
    charge(request, len(urls))
    p: Predictor = state["predictor"]
    out = []
    for u in urls:
        try:
            r = p.predict(u[:MAX_URL_LENGTH], explain=False, detail=True)
            usage.record(r)
            a = r["ayrinti"]
            up = next((f for f in a["ozellikler"] if f["katki"] > 0), None)
            out.append({"url": u, "gecerli": True, "risk_puani": r["risk_puani"], "duzey": r["duzey"],
                        "duzey_etiketi": r["duzey_etiketi"], "notlar": r["notlar"],
                        "kayitli_alan_adi": r["parcalar"]["kayitli_alan_adi"], "neden": r["ozet"]["neden"], "kural_korumasi": r["kural_korumasi"], "kural_duzeyi": r["kural_duzeyi"],
                        "uyari": r["ozet"]["uyari"], "dikkat": r["ozet"]["dikkat"], "bulgular": a["bulgular"], "puan": a["puan"],
                        "ozellikler": a["ozellikler"][:6], "parcalar": r["parcalar"], "gecikme_ms": r["gecikme_ms"],
                        # hiçbir bulgu yokken puanı en çok yükselten özellik: "neden bu puan" sorusu yanıtsız kalmasın
                        "model_nedeni": f'{up["aciklama"]} ({up["deger"]})' if up else None})
        except ValueError:
            usage.record(None)
            out.append({"url": u, "gecerli": False})
    return {"sonuclar": out}


class TransformRequest(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)


@app.post("/v1/transform")
def transform(req: TransformRequest, request: Request):
    """Dayanıklılık denemesi: URL'ye kaçınma dönüşümlerini uygular ve her birini puanlar.

    Dönüşümler yalnızca metin üzerinde yapılır; hiçbir adres ziyaret edilmez.
    """
    names = adversarial.SEEN + adversarial.HELD_OUT + ("shortener",)
    charge(request, 1 + len(names))   # her dönüşüm ayrı bir puanlamadır
    p: Predictor = state["predictor"]
    try:
        base = p.predict(req.url, explain=False)
    except ValueError:
        usage.record(None)
        raise HTTPException(status_code=422, detail=INVALID)
    usage.record(base)
    rows = [{"donusum": "ozgun", "ad": "Özgün adres", "egitimde_goruldu": None, "url": req.url,
             "risk_puani": base["risk_puani"], "duzey": base["duzey"], "duzey_etiketi": base["duzey_etiketi"]}]
    for i, name in enumerate(names):
        out = adversarial.apply(name, req.url, random.Random(1000 + i))
        r = p.predict(out, explain=False)
        rows.append({"donusum": name, "ad": adversarial.TR_NAMES[name],
                     "egitimde_goruldu": name in adversarial.SEEN, "url": out, "risk_puani": r["risk_puani"],
                     "duzey": r["duzey"], "duzey_etiketi": r["duzey_etiketi"]})
    return {"sonuclar": rows}


@app.get("/v1/analysis")
def analysis():
    """Derin analiz çıktısı (phishdet.analysis): eşik eğrileri, kalibrasyon, dilimler, hata örnekleri, ablation."""
    p: Predictor = state["predictor"]
    f = RESULTS / p.version / "analysis.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Bu model sürümü için derin analiz üretilmemiş. "
                                                    "Üretmek için: python -m phishdet.analysis <model sürümü>")
    return {"analiz": json.loads(f.read_text(encoding="utf-8")), "etiketler": {m: label(m) for m in
            ("lr", "gb_adv", "llm_emb_adv", "cascade", "ensemble")}}


@app.get("/v1/metrics")
def metrics():
    """Deney sonuçları (değerlendirme betiğinin ürettiği metrics.json) ve veri istatistikleri."""
    p: Predictor = state["predictor"]
    f = RESULTS / p.version / "metrics.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Bu model sürümü için değerlendirme sonucu bulunamadı.")
    R = json.loads(f.read_text(encoding="utf-8"))
    stats_file = DATA_PROCESSED / R["meta"]["veri_surumu"] / "stats.json"
    models = list(R["olcutler"]["test"])
    return {"sonuclar": R, "calisan_sistem": p.system, "etiketler": {m: label(m) for m in models},
            "donusumler": {n: {"ad": adversarial.TR_NAMES[n], "yalniz_test": n in adversarial.HELD_OUT}
                           for n in adversarial.ALL},
            "veri": json.loads(stats_file.read_text(encoding="utf-8")) if stats_file.exists() else None,
            "sekiller": sorted(x.name for x in (REPORTS / "figures").glob("*.png"))}
