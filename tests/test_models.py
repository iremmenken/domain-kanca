import numpy as np

from phishdet.evaluate import ensemble_score, fpr_threshold, point_metrics, safe_fpr_threshold
from phishdet.features import FEATURE_NAMES
from phishdet.models import TrainOnlySelector, build


def test_selector_drops_constant_and_duplicate_columns():
    rng = np.random.default_rng(0)
    a = rng.normal(size=200)
    X = np.c_[a, a * 2 + 1e-9, np.ones(200), rng.normal(size=200)]
    sel = TrainOnlySelector().fit(X)
    assert sel.support_.tolist() == [True, False, False, True]
    assert sel.transform(X).shape == (200, 2)
    assert list(sel.get_feature_names_out(["a", "b", "c", "d"])) == ["a", "d"]


def test_selector_is_fitted_on_training_data_only():
    rng = np.random.default_rng(1)
    train = np.c_[rng.normal(size=100), np.zeros(100)]
    sel = TrainOnlySelector().fit(train)
    test = np.c_[rng.normal(size=10), rng.normal(size=10)]   # testte değişken olsa da karar değişmez
    assert sel.transform(test).shape == (10, 1)


def test_pipelines_fit_and_predict():
    rng = np.random.default_rng(2)
    X = np.abs(rng.normal(size=(300, len(FEATURE_NAMES))))
    y = (X[:, 0] + X[:, 3] > 1.5).astype(int)
    for name in ("lr", "rf", "gb"):
        p = build(name)
        if name != "lr":
            p.set_params(clf__n_estimators=20)
        proba = p.fit(X, y).predict_proba(X)[:, 1]
        assert proba.shape == (300,) and 0 <= proba.min() and proba.max() <= 1


def test_fpr_threshold_and_metrics():
    y = np.r_[np.zeros(1000, int), np.ones(100, int)]
    s = np.r_[np.linspace(0, 0.5, 1000), np.linspace(0.4, 1, 100)]
    thr = fpr_threshold(y, s, 0.01)
    m = point_metrics(y, s, thr)
    assert m["yanlis_pozitif_orani"] <= 0.01
    c = m["karisiklik"]
    assert c["tn"] + c["fp"] == 1000 and c["fn"] + c["tp"] == 100


def test_safe_threshold_is_more_conservative_and_uses_domain_clusters():
    rng = np.random.default_rng(3)
    dom = np.repeat(np.arange(200), 10)                      # 200 alan adı, her birinden 10 meşru URL
    neg = np.clip(rng.beta(1, 8, 2000) + 0.3 * (rng.random(200) < 0.05)[dom], 0, 1)   # bazı alan adları toptan yüksek
    y = np.r_[np.zeros(2000, int), np.ones(200, int)]
    s = np.r_[neg, rng.beta(8, 2, 200)]
    domains = np.r_[dom, np.arange(1000, 1200)]
    plain, safe = fpr_threshold(y, s, 0.01), safe_fpr_threshold(y, s, domains, 0.01)
    assert safe >= plain
    assert point_metrics(y, s, safe)["yanlis_pozitif_orani"] <= 0.01
    assert safe == safe_fpr_threshold(y, s, domains, 0.01)   # aynı tohumla tekrar üretilebilir


def test_ensemble_score_is_logit_mean():
    assert abs(ensemble_score(0.5, 0.5) - 0.5) < 1e-9
    assert abs(ensemble_score(0.9, 0.1) - 0.5) < 1e-9
    assert 0.9 < ensemble_score(0.99, 0.9) < 0.99
    out = ensemble_score(np.array([0.0, 1.0]), np.array([0.0, 1.0]))   # uç değerlerde taşma olmaz
    assert np.all(np.isfinite(out)) and out[0] < 1e-5 and out[1] > 1 - 1e-5
