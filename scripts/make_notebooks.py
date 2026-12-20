"""Eğitim ve değerlendirme not defterlerini üretir ve çalıştırır.

Kullanım: python scripts/make_notebooks.py <model sürümü>
"""
import sys
from pathlib import Path

import nbformat as nbf
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
MV = sys.argv[1]
DV = MV.split("+veri.")[1]
SETUP = f"""import sys, json, warnings
from pathlib import Path
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, matplotlib.pyplot as plt
pd.set_option("display.max_colwidth", 90, "display.width", 200)
MODEL_VERSION = "{MV}"
DATA_VERSION = "{DV}"
"""


def nb(cells):
    n = nbf.v4.new_notebook()
    n.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    for kind, src in cells:
        n.cells.append(nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(src))
    return n


NB1 = nb([
    ("md", "# 1. Veri ve özellikler\n\nBu not defteri hazırlanmış veri bölmelerini, temizleme adımlarını, özellik çıkarımını "
           "ve kaçınma dönüşümlerini gösterir. Veriler `phishdet.data` modülleriyle üretilmiştir; burada yalnızca okunur."),
    ("code", SETUP),
    ("md", "## Veri sürümü ve özet istatistikler"),
    ("code", """from phishdet.config import DATA_PROCESSED, DATA_RAW
stats = json.loads((DATA_PROCESSED / DATA_VERSION / "stats.json").read_text(encoding="utf-8"))
manifest = json.loads((DATA_RAW / DATA_VERSION / "manifest.json").read_text(encoding="utf-8"))
display(pd.DataFrame(manifest["dosyalar"])[["kaynak", "dosya", "bayt", "indirme_zamani_utc"]])
display(pd.DataFrame(stats["bolmeler"]).T)
print("Zamansal kesim:", stats["zamansal_kesim_utc"])"""),
    ("md", "## Alan adı sızıntısı denetimi\n\nEğitim, doğrulama ve test bölmeleri arasında ortak kayıtlı alan adı olmamalıdır."),
    ("code", """from phishdet.data.prepare import load_split
sp = {k: load_split(DATA_VERSION, k) for k in ("train", "val", "test", "temporal_test")}
dom = {k: set(v["registered_domain"]) for k, v in sp.items()}
for a, b in [("train", "val"), ("train", "test"), ("val", "test"), ("train", "temporal_test")]:
    print(f"{a} ∩ {b}: {len(dom[a] & dom[b])} ortak alan adı")
sp["train"].groupby("label").sample(4, random_state=1)[["url", "label", "registered_domain"]]"""),
    ("md", "## Temizleme örnekleri"),
    ("code", """from phishdet.urls import clean_url, parse_url
for raw in ["HTTP://Example.COM/a?utm_source=x&id=7#bolum", "example.org", "ftp://example.com/dosya", "http://exa mple.com/"]:
    print(f"{raw!r:55} -> {clean_url(raw)!r}")
parse_url("https://login.secure.example.co.uk/a/b?x=1")"""),
    ("md", "## Özellik çıkarımı"),
    ("code", """from phishdet.features import FEATURES, extract_features, feature_matrix, FEATURE_NAMES
ornekler = ["https://www.wikipedia.org/wiki/Phishing", "http://paypal.com.secure-login.example.xyz/verify/account?id=42",
            "http://192.168.10.5/l0g1n/", "https://xn--pypal-4ve.com/"]
pd.DataFrame([extract_features(u) for u in ornekler], index=ornekler).T.rename(index=dict(FEATURES))"""),
    ("code", """tr = sp["train"].sample(8000, random_state=0)
X = pd.DataFrame(feature_matrix(tr["url"].tolist()), columns=FEATURE_NAMES)
X["label"] = tr["label"].to_numpy()
ozet = X.groupby("label").mean().T
ozet.columns = ["meşru", "oltalama"]
ozet.rename(index=dict(FEATURES)).round(3)"""),
    ("code", """fig, axes = plt.subplots(1, 4, figsize=(16, 3.4))
for ax, f in zip(axes, ["url_length", "path_depth", "url_entropy", "subdomain_depth"]):
    hi = X[f].quantile(0.99)
    for lab, name, c in [(0, "meşru", "#1f5fa8"), (1, "oltalama", "#c62828")]:
        ax.hist(X.loc[X.label == lab, f].clip(upper=hi), bins=30, alpha=.55, density=True, label=name, color=c)
    ax.set_title(dict(FEATURES)[f]); ax.legend()
plt.tight_layout(); plt.show()"""),
    ("md", "## Kaçınma dönüşümleri\n\nDönüşümler yalnızca URL metni üzerinde çalışır; hiçbir sayfa ziyaret edilmez."),
    ("code", """import random
from phishdet import adversarial as adv
u = "http://secure-login.example.com/account/verify?id=42"
pd.DataFrame([(adv.TR_NAMES[n], "eğitimde" if n in adv.SEEN else "yalnız test", adv.apply(n, u, random.Random(3)))
              for n in adv.ALL + ("shortener",)], columns=["dönüşüm", "kullanım", "sonuç"])"""),
])

NB2 = nb([
    ("md", "# 2. Model eğitimi\n\nTam eğitim `python -m phishdet.train <veri sürümü>` komutuyla yapılır (hiperparametre araması ve "
           "LLM gömmeleri dahil). Bu not defteri aynı adımları özetler: çapraz doğrulama sonuçlarını gösterir ve seçilen "
           "hiperparametrelerle özellik tabanlı modelleri yeniden eğiterek doğrulama kümesinde sınar."),
    ("code", SETUP),
    ("code", """from phishdet.config import MODELS
from phishdet.evaluate import label
meta = json.loads((MODELS / MODEL_VERSION / "meta.json").read_text(encoding="utf-8"))
pd.DataFrame([{"model": label(m), "ÇD PR-AUC": round(i["cv_pr_auc"], 4), "hiperparametreler": i["en_iyi_parametreler"]}
              for m, i in meta["modeller"].items() if "cv_pr_auc" in i])"""),
    ("md", "## Özellik matrisleri"),
    ("code", """from phishdet.data.prepare import load_split
from phishdet.features import feature_matrix, FEATURE_NAMES
train, val = load_split(DATA_VERSION, "train"), load_split(DATA_VERSION, "val")
X_tr, y_tr = feature_matrix(train["url"].tolist()), train["label"].to_numpy()
X_va, y_va = feature_matrix(val["url"].tolist()), val["label"].to_numpy()
X_tr.shape, X_va.shape, y_tr.mean().round(3)"""),
    ("md", "## Seçilen hiperparametrelerle yeniden eğitim\n\nÖzellik seçimi model hattının ilk adımıdır; yalnızca eğitim verisinde hesaplanır."),
    ("code", """from sklearn.metrics import average_precision_score, roc_auc_score
from phishdet.models import build, selected_feature_names
rows, fitted = [], {}
for name in ("lr", "rf", "gb"):
    p = build(name).set_params(**meta["modeller"][name]["en_iyi_parametreler"]).fit(X_tr, y_tr)
    s = p.predict_proba(X_va)[:, 1]
    fitted[name] = p
    rows.append({"model": label(name), "doğrulama PR-AUC": average_precision_score(y_va, s),
                 "doğrulama ROC-AUC": roc_auc_score(y_va, s), "kullanılan özellik": len(selected_feature_names(p))})
pd.DataFrame(rows).round(4)"""),
    ("code", """print("Elenen özellikler:", sorted(set(FEATURE_NAMES) - set(selected_feature_names(fitted["gb"]))))"""),
    ("md", "## Saldırı eğitimi için veri artırma"),
    ("code", """from phishdet import adversarial as adv
aug_urls, aug_y = adv.augment_training(train["url"].tolist(), y_tr, seed=49)
print(len(aug_urls), "ek örnek; oltalama oranı:", round(float(np.mean(aug_y)), 3))
pd.DataFrame({"url": aug_urls[:6], "label": aug_y[:6]})"""),
    ("md", "## Lojistik Regresyon katsayıları (açıklanabilir temel model)"),
    ("code", """from phishdet.features import FEATURE_LABELS
lr = fitted["lr"]
coef = pd.Series(lr.named_steps["clf"].coef_[0], index=[FEATURE_LABELS[n] for n in selected_feature_names(lr)]).sort_values()
ax = pd.concat([coef.head(8), coef.tail(8)]).plot.barh(figsize=(8, 5), color="#1f5fa8")
ax.set_xlabel("Standartlaştırılmış katsayı (pozitif: riski artırır)"); plt.tight_layout(); plt.show()"""),
])

NB3 = nb([
    ("md", "# 3. Değerlendirme\n\n`python -m phishdet.evaluate <model sürümü>` çıktısını (`results/<sürüm>/metrics.json`) okur; "
           "ölçütleri, dayanıklılık sonuçlarını, aday sistem karşılaştırmasını ve örnek açıklamaları gösterir."),
    ("code", SETUP),
    ("code", """from phishdet.config import RESULTS
from phishdet.evaluate import label
R = json.loads((RESULTS / MODEL_VERSION / "metrics.json").read_text(encoding="utf-8"))
M = R["olcutler"]
def tablo(kume):
    cols = {"kesinlik": "Kesinlik", "duyarlilik": "Duyarlılık", "f1": "F1", "pr_auc": "PR-AUC", "roc_auc": "ROC-AUC",
            "yanlis_pozitif_orani": "YPO"}
    return pd.DataFrame({label(m): {v: f"{d[k]['ortalama']:.3f} [{d[k]['alt']:.3f}–{d[k]['ust']:.3f}]" for k, v in cols.items()}
                         for m, d in M[kume].items()}).T
print("Seçilen sistem:", R["secilen"])"""),
    ("md", "## Normal test (ortalama ve %95 güven aralığı)"),
    ("code", "tablo('test')"),
    ("md", "## Zamansal test"),
    ("code", "tablo('temporal_test')"),
    ("md", "## Kesinlik-duyarlılık eğrileri"),
    ("code", """from IPython.display import Image
Image(str(ROOT / "reports" / "figures" / "pr_egrileri.png"))"""),
    ("md", "## Saldırıya dayanıklılık: dönüşüm başına duyarlılık"),
    ("code", """from phishdet import adversarial as adv
modeller = [m for m in M["test"] if not m.startswith("llm_zero") and not m.startswith("llm_few")]
D = pd.DataFrame({label(m): {"Temiz": M["adv_clean_reference"][m]["duyarlilik"]["deger"],
                             **{adv.TR_NAMES[n]: M[f"adv_{n}"][m]["duyarlilik"]["deger"] for n in adv.ALL}} for m in modeller}).T
D.round(3)"""),
    ("code", """sec = [m for m in ("gb", "gb_adv", "llm_emb", "llm_emb_adv", "cascade", "ensemble") if m in M["test"]]
ax = D.loc[[label(m) for m in sec]].T.plot.bar(figsize=(11, 4.2), width=.8)
ax.set_ylabel("Duyarlılık (sabit eşik)"); ax.set_ylim(0, 1); ax.legend(fontsize=8, loc="lower left"); plt.xticks(rotation=20, ha="right")
plt.tight_layout(); plt.show()"""),
    ("md", "## Aday sistemler: doğruluk, gecikme ve seçim"),
    ("code", """pd.DataFrame({n: {"PR-AUC normal": s["pr_auc"]["test"], "PR-AUC zamansal": s["pr_auc"]["temporal_test"],
                  "PR-AUC saldırı": s["pr_auc"]["adv_combined"], "seçim puanı (doğrulama)": s["secim_puani"], "YPO normal": s["test_fpr"],
                  "ortanca ms": R["gecikme"].get(n, {}).get("ortanca_ms"), "p95 ms": R["gecikme"].get(n, {}).get("p95_ms"),
                  "LLM çağrı oranı": R["gecikme"].get(n, {}).get("llm_cagri_orani")} for n, s in R["aday_ozetleri"].items()}).T.round(4)"""),
    ("md", "## Karışıklık matrisi (seçilen sistem, normal test)"),
    ("code", """pm = R["adaylar"][R["secilen"]]["puan_modeli"]
c = M["test"][pm]["karisiklik"]
pd.DataFrame([[c["tn"], c["fp"]], [c["fn"], c["tp"]]], index=["gerçek: meşru", "gerçek: oltalama"], columns=["tahmin: meşru", "tahmin: oltalama"])"""),
    ("md", "## Örnek tahminler ve SHAP açıklamaları"),
    ("code", """from phishdet.config import MODELS
from phishdet.predictor import Predictor
cfg = dict(R["adaylar"]["features"])
p = Predictor(MODELS / MODEL_VERSION, config=cfg)
for u in ["https://www.wikipedia.org/wiki/Phishing", "http://paypal.com.secure-login.example.xyz/verify/account?id=42",
          "http://192.168.10.5/l0g1n/", "https://bit.ly/3xYz12"]:
    r = p.predict(u)
    print(f"{u}\\n  risk puanı {r['risk_puani']} – {r['duzey_etiketi']} ({r['gecikme_ms']} ms)")
    for f in r["en_etkili_ozellikler"]:
        print(f"    {f['aciklama']}: {f['deger']} → {f['yon']} ({f['katki']:+.2f})")
    for n in r["notlar"]:
        print("    Not:", n)"""),
    ("code", """Image(str(ROOT / "reports" / "figures" / "shap_onem.png"))"""),
])

for name, n in (("01_veri_ve_ozellikler", NB1), ("02_egitim", NB2), ("03_degerlendirme", NB3)):
    NotebookClient(n, timeout=1800, kernel_name="python3", resources={"metadata": {"path": str(ROOT / "notebooks")}}).execute()
    nbf.write(n, ROOT / "notebooks" / f"{name}.ipynb")
    print("yazıldı:", name)
