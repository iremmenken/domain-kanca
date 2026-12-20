"""Proje genelinde kullanılan yollar ve sabitler."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
MODELS = ROOT / "models"
RESULTS = ROOT / "results"
REPORTS = ROOT / "reports"

SEED = 42

# Sayısal başarı ölçütleri (öneri raporundaki "kabul edilebilir" ifadelerinin somut karşılığı)
TARGET_FPR = 0.01          # yüksek risk eşiğinde izin verilen en büyük yanlış pozitif oranı
MEDIUM_FPR = 0.05          # orta risk eşiği için yanlış pozitif oranı
TARGET_P95_MS = 200.0      # etkileşimli kullanım için p95 gecikme üst sınırı (ms)

# Yerelde çalışan açık kaynaklı dil modeli (URL'ler üçüncü tarafa gönderilmez)
LLM_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"

PHISHTANK_URL = "http://data.phishtank.com/data/online-valid.csv"
TRANCO_URL = "https://tranco-list.eu/top-1m.csv.zip"
# T.C. Siber Güvenlik Başkanlığı (eski adıyla USOM) zararlı bağlantılar API'si
USOM_API = "https://siberguvenlik.gov.tr/api/address/index"

for _p in (DATA_RAW, DATA_PROCESSED, MODELS, RESULTS, REPORTS):
    _p.mkdir(parents=True, exist_ok=True)
