"""Tek URL için tahmin + açıklama. Servis ve gecikme ölçümleri bu sınıfı kullanır."""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np

from .config import MODELS
from .features import FEATURE_LABELS, FEATURE_NAMES, feature_vector
from .models import selected_feature_names
from .urls import is_shortener, parse_url

LEVELS = {"dusuk": "Düşük risk", "orta": "Orta risk", "yuksek": "Yüksek risk", "belirsiz": "Belirsiz"}
_BINARY = {n for n in FEATURE_NAMES if n.startswith(("has_", "is_", "tld_is_")) or n in ("mixed_script", "double_slash_in_path")}


def latest_model_dir() -> Path:
    dirs = sorted((d for d in MODELS.iterdir() if (d / "selected.json").exists()), key=lambda d: d.stat().st_mtime)
    if not dirs:
        raise FileNotFoundError("Eğitilmiş ve seçilmiş model bulunamadı. Önce eğitim ve değerlendirmeyi çalıştırın.")
    return dirs[-1]


class Explainer:
    """Özellik tabanlı model için SHAP tabanlı yerel katkılar."""

    def __init__(self, pipeline):
        self.pipe = pipeline
        self.names = selected_feature_names(pipeline)
        self.clf = pipeline.named_steps["clf"]
        self.pre = pipeline[:-1]
        self.linear = hasattr(self.clf, "coef_")
        if not self.linear:
            import shap
            self.tree = shap.TreeExplainer(self.clf)

    def contributions(self, x_raw: np.ndarray) -> np.ndarray:
        """Seçilmiş özellikler için log-olasılık (logit) uzayında katkılar."""
        z = self.pre.transform(x_raw.reshape(1, -1))
        if self.linear:  # doğrusal modelde SHAP = katsayı * (ölçeklenmiş değer - ortalama[=0])
            return self.clf.coef_[0] * z[0]
        sv = self.tree.shap_values(z, check_additivity=False)
        sv = sv[1] if isinstance(sv, list) else np.asarray(sv)
        if sv.ndim == 3:
            sv = sv[..., 1]
        return sv[0]

    def top(self, x_raw: np.ndarray, k: int = 3) -> list[dict]:
        c = self.contributions(x_raw)
        raw = dict(zip(FEATURE_NAMES, x_raw))
        out = []
        for i in np.argsort(-np.abs(c))[:k]:
            n = self.names[i]
            v = raw[n]
            if n in _BINARY:
                shown = "Evet" if v >= 0.5 else "Hayır"
            else:
                shown = f"{v:.2f}" if abs(v - round(v)) > 1e-9 else str(int(round(v)))
            out.append({"ozellik": n, "aciklama": FEATURE_LABELS[n], "deger": shown,
                        "katki": round(float(c[i]), 4),
                        "yon": "riski artırıyor" if c[i] > 0 else "riski azaltıyor"})
        return out


class Predictor:
    def __init__(self, model_dir: Path | None = None, config: dict | None = None, llm=None):
        self.dir = Path(model_dir) if model_dir else latest_model_dir()
        self.cfg = config or json.loads((self.dir / "selected.json").read_text(encoding="utf-8"))
        self.system = self.cfg["sistem"]                       # features | llm | cascade | ensemble
        art = joblib.load(self.dir / f"{self.cfg['ozellik_modeli']}.joblib")
        self.pipe, self.version = art["pipeline"], art["version"]
        self.explainer = Explainer(self.pipe)
        self.t_med, self.t_high = self.cfg["esikler"]["orta"], self.cfg["esikler"]["yuksek"]
        self.llm = self.llm_clf = None
        if self.system in ("llm", "cascade", "ensemble"):
            if llm is None:
                from .llm import LocalLLM
                llm = LocalLLM()
            self.llm = llm
            self.llm_clf = joblib.load(self.dir / f"{self.cfg['llm_modeli']}.joblib")["pipeline"]
            self.lo, self.hi = self.cfg.get("kademe_bandi", [0.0, 1.0])

    def _llm_score(self, url: str) -> float:
        return float(self.llm_clf.predict_proba(self.llm.embed([url]))[0, 1])

    def score(self, url: str, x: np.ndarray) -> tuple[float, bool]:
        """(puan, LLM kullanıldı mı) döndürür."""
        if self.system == "llm":
            return self._llm_score(url), True
        s = float(self.pipe.predict_proba(x.reshape(1, -1))[0, 1])
        if self.system == "cascade" and self.lo < s < self.hi:
            return self.lo + (self.hi - self.lo) * self._llm_score(url), True
        if self.system == "ensemble":
            from .evaluate import ensemble_score
            return float(ensemble_score(s, self._llm_score(url))), True
        return s, False

    def predict(self, url: str, explain: bool = True) -> dict:
        t0 = time.perf_counter()
        parts = parse_url(url)  # geçersizse ValueError
        x = feature_vector(parts)
        s, used_llm = self.score(parts.url, x)
        level = "yuksek" if s > self.t_high else "orta" if s > self.t_med else "dusuk"
        notes = []
        if is_shortener(parts):
            level = "belirsiz" if level == "dusuk" else level
            notes.append("Kısaltılmış bağlantı: hedef adres URL metninden anlaşılamaz, dikkatli olun.")
        res = {"risk_puani": round(100 * s, 1), "duzey": level, "duzey_etiketi": LEVELS[level],
               "en_etkili_ozellikler": self.explainer.top(x) if explain else [],
               "notlar": notes, "model_surumu": self.version, "sistem": self.system, "llm_kullanildi": used_llm,
               # adresin bölümleri: panel, gerçek (kayıtlı) alan adını vurgulamak için kullanır
               "parcalar": {"sema": parts.scheme, "alt_alan_adi": parts.subdomain,
                            "kayitli_alan_adi": parts.registered_domain or parts.host,
                            "kapi": parts.port, "yol": parts.path, "sorgu": parts.query, "ip": parts.is_ip}}
        res["gecikme_ms"] = round(1000 * (time.perf_counter() - t0), 2)
        return res
