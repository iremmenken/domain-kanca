"""Özellik tabanlı modeller: eğitim verisiyle sınırlı özellik seçimi + sınıflandırıcı."""
from __future__ import annotations

import numpy as np
from lightgbm import LGBMClassifier
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from .config import SEED
from .features import FEATURE_NAMES


class TrainOnlySelector(BaseEstimator, TransformerMixin):
    """Sabit ve birbirine çok yüksek korelasyonlu özellikleri eler.

    Pipeline'ın bir adımı olduğu için yalnızca fit edildiği (eğitim) veriyi görür; çapraz
    doğrulamada her katmanda yeniden hesaplanır ve test verisinden bilgi sızdırmaz.
    """

    def __init__(self, min_variance: float = 1e-10, max_corr: float = 0.95):
        self.min_variance = min_variance
        self.max_corr = max_corr

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=np.float64)
        keep = X.var(axis=0) > self.min_variance
        idx = np.flatnonzero(keep)
        if len(idx) > 1:
            corr = np.abs(np.corrcoef(X[:, idx], rowvar=False))
            drop = set()
            for a in range(len(idx)):
                if a in drop:
                    continue
                for b in range(a + 1, len(idx)):
                    if b not in drop and corr[a, b] > self.max_corr:
                        drop.add(b)
            keep[idx[sorted(drop)]] = False
        self.support_ = keep
        self.n_features_in_ = X.shape[1]
        return self

    def transform(self, X):
        return np.asarray(X, dtype=np.float64)[:, self.support_]

    def get_feature_names_out(self, input_features=None):
        names = np.asarray(input_features if input_features is not None else FEATURE_NAMES)
        return names[self.support_]


def _log1p(X):
    return np.log1p(np.maximum(X, 0))


def build(name: str) -> Pipeline:
    if name == "lr":
        return Pipeline([("select", TrainOnlySelector()),
                         ("log", FunctionTransformer(_log1p)),
                         ("scale", StandardScaler()),
                         ("clf", LogisticRegression(max_iter=3000, class_weight="balanced", random_state=SEED))])
    if name == "rf":
        return Pipeline([("select", TrainOnlySelector()),
                         ("clf", RandomForestClassifier(n_jobs=-1, class_weight="balanced_subsample",
                                                        random_state=SEED))])
    if name == "gb":
        return Pipeline([("select", TrainOnlySelector()),
                         ("clf", LGBMClassifier(objective="binary", class_weight="balanced", n_jobs=8,
                                                random_state=SEED, verbose=-1))])
    raise KeyError(name)


PARAM_SPACES = {
    "lr": {"clf__C": [0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0]},
    "rf": {"clf__n_estimators": [200, 400], "clf__max_depth": [12, 20, None],
           "clf__min_samples_leaf": [1, 3, 5], "clf__max_features": ["sqrt", 0.5]},
    "gb": {"clf__n_estimators": [300, 600, 900], "clf__learning_rate": [0.03, 0.06, 0.1],
           "clf__num_leaves": [31, 63, 127], "clf__min_child_samples": [20, 50],
           "clf__colsample_bytree": [0.7, 1.0], "clf__subsample": [0.8, 1.0], "clf__subsample_freq": [1]},
}
TR_MODEL_NAMES = {"lr": "Lojistik Regresyon", "rf": "Rastgele Orman", "gb": "Gradyan artırmalı ağaçlar (LightGBM)",
                  "llm_emb": "LLM gömmeleri + Lojistik Regresyon", "llm_zero": "LLM sıfır örnekli istem",
                  "llm_few": "LLM az örnekli istem", "cascade": "Kademeli (özellik → belirsizse LLM)",
                  "ensemble": "Birleşik (özellik + LLM, logit ortalaması)"}


def selected_feature_names(pipe: Pipeline) -> list[str]:
    return list(pipe.named_steps["select"].get_feature_names_out(FEATURE_NAMES))
