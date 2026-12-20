"""Tek URL için tahmin + açıklama. Servis ve gecikme ölçümleri bu sınıfı kullanır."""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np

from .config import MODELS
from .features import FEATURE_LABELS, FEATURE_NAMES, extract_features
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

    @staticmethod
    def _shown(n: str, v: float) -> str:
        if n in _BINARY:
            return "Evet" if v >= 0.5 else "Hayır"
        return f"{v:.2f}" if abs(v - round(v)) > 1e-9 else str(int(round(v)))

    def ranked(self, x_raw: np.ndarray) -> list[dict]:
        """Modelin kullandığı tüm özellikler, katkının büyüklüğüne göre sıralı."""
        c = self.contributions(x_raw)
        raw = dict(zip(FEATURE_NAMES, x_raw))
        return [{"ozellik": self.names[i], "aciklama": FEATURE_LABELS[self.names[i]],
                 "deger": self._shown(self.names[i], raw[self.names[i]]), "katki": round(float(c[i]), 4),
                 "yon": "riski artırıyor" if c[i] > 0 else "riski azaltıyor" if c[i] < 0 else "etkisiz"}
                for i in np.argsort(-np.abs(c))]

    def top(self, x_raw: np.ndarray, k: int = 3) -> list[dict]:
        return self.ranked(x_raw)[:k]

    def unused(self, x_raw: np.ndarray) -> list[dict]:
        """Özellik seçiminde elenen (modelin kullanmadığı) özellikler."""
        raw = dict(zip(FEATURE_NAMES, x_raw))
        return [{"ozellik": n, "aciklama": FEATURE_LABELS[n], "deger": self._shown(n, raw[n])}
                for n in FEATURE_NAMES if n not in self.names]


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

    def score_parts(self, url: str, x: np.ndarray) -> tuple[float, float, float | None]:
        """(sonuç puanı, özellik modeli puanı, dil modeli puanı veya None) döndürür."""
        f = float(self.pipe.predict_proba(x.reshape(1, -1))[0, 1])
        if self.system == "llm":
            l = self._llm_score(url)
            return l, f, l
        if self.system == "cascade" and self.lo < f < self.hi:
            l = self._llm_score(url)
            return self.lo + (self.hi - self.lo) * l, f, l
        if self.system == "ensemble":
            from .evaluate import ensemble_score
            l = self._llm_score(url)
            return float(ensemble_score(f, l)), f, l
        return f, f, None

    def score(self, url: str, x: np.ndarray) -> tuple[float, bool]:
        """(puan, LLM kullanıldı mı) döndürür."""
        s, _, l = self.score_parts(url, x)
        return s, l is not None

    def predict(self, url: str, explain: bool = True, detail: bool = False) -> dict:
        t0 = time.perf_counter()
        parts = parse_url(url)  # geçersizse ValueError
        feats = extract_features(parts)
        x = np.fromiter((feats[n] for n in FEATURE_NAMES), dtype=np.float64, count=len(FEATURE_NAMES))
        s, f_score, l_score = self.score_parts(parts.url, x)
        used_llm = l_score is not None
        level = "yuksek" if s > self.t_high else "orta" if s > self.t_med else "dusuk"
        notes = []
        if is_shortener(parts):
            # Kısaltılmış adresin hedefi metinden anlaşılamaz: model puanı ne olursa olsun düzey "Belirsiz"dir.
            level = "belirsiz"
            notes.append("Kısaltılmış bağlantı: asıl hedef adres metninden anlaşılamaz. Puan yalnızca kısaltılmış "
                         "adrese aittir; bu yüzden düzey Belirsiz olarak gösterilir.")
        from . import detail as d
        found = d.findings(parts, feats)
        guards = [b for b in found if b.get("koruma")]
        guard_level = ("yuksek" if any(b["koruma"] == "yuksek" for b in guards) else "orta") if guards else None
        order = ("dusuk", "orta", "yuksek")
        if guards and level in order and order.index(level) < order.index(guard_level):
            # Kural koruması: model puanı düşük olsa da resmi kurum taklidi kalıbı düzeyi yükseltir.
            level = guard_level
            notes.append("Model puanı düşük, ancak adres resmi bir kurumu taklit eden bir kalıp taşıyor. Bu yüzden düzey, "
                         f"puandan bağımsız olarak {LEVELS[level]} gösterilir.")
        risky = [b for b in found if b["siddet"] in ("uyari", "dikkat")]
        summary = {"neden": risky[0]["baslik"] if risky else None,
                   "uyari": sum(b["siddet"] == "uyari" for b in found),
                   "dikkat": sum(b["siddet"] == "dikkat" for b in found)}
        res = {"ozet": summary, "risk_puani": round(100 * s, 1), "duzey": level, "duzey_etiketi": LEVELS[level],
               "en_etkili_ozellikler": self.explainer.top(x) if explain else [],
               "notlar": notes, "kural_korumasi": bool(guards), "kural_duzeyi": guard_level, "model_surumu": self.version, "sistem": self.system, "llm_kullanildi": used_llm,
               # adresin bölümleri: panel, gerçek (kayıtlı) alan adını vurgulamak için kullanır
               "parcalar": {"sema": parts.scheme, "alt_alan_adi": parts.subdomain,
                            "kayitli_alan_adi": parts.registered_domain or parts.host,
                            "kapi": parts.port, "yol": parts.path, "sorgu": parts.query, "ip": parts.is_ip}}
        if detail:
            band = (self.lo, self.hi) if self.system == "cascade" else None
            res["ayrinti"] = {"adres": d.address_parts(parts), "bulgular": found,
                              "puan": d.score_story(self.system, f_score, l_score, s, self.t_med, self.t_high, band),
                              "ozellikler": self.explainer.ranked(x), "kullanilmayan_ozellikler": self.explainer.unused(x),
                              "oneriler": d.ADVICE[level]}
        res["gecikme_ms"] = round(1000 * (time.perf_counter() - t0), 2)
        return res
