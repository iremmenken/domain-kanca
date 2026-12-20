"""Servis ve tahmin testleri. Eğitilmiş model yoksa atlanır."""
import pytest

from phishdet.config import MODELS

pytestmark = pytest.mark.skipif(not any(MODELS.glob("*/selected.json")), reason="Eğitilmiş model yok")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from service.app import app
    with TestClient(app) as c:
        yield c


def test_health_and_model_info(client):
    assert client.get("/health").json()["durum"] == "hazir"
    info = client.get("/v1/model").json()
    assert info["sistem"] in ("features", "llm", "cascade", "ensemble") and info["model_surumu"]
    assert info["esikler"]["orta"] <= info["esikler"]["yuksek"]


def test_predict_response_shape(client):
    r = client.post("/v1/predict", json={"url": "https://www.wikipedia.org/"})
    assert r.status_code == 200
    d = r.json()
    assert 0 <= d["risk_puani"] <= 100
    assert d["duzey"] in ("dusuk", "orta", "yuksek", "belirsiz")
    assert len(d["en_etkili_ozellikler"]) == 3
    assert {"ozellik", "aciklama", "deger", "katki", "yon"} <= set(d["en_etkili_ozellikler"][0])


def test_obvious_phishing_scores_higher_than_known_site(client):
    bad = client.post("/v1/predict", json={"url": "http://paypal.com.secure-login.verify-account.xyz/webscr/login.php?id=83921"}).json()
    good = client.post("/v1/predict", json={"url": "https://www.wikipedia.org/"}).json()
    assert bad["risk_puani"] > good["risk_puani"]


def test_shortener_is_never_reported_as_low_risk(client):
    d = client.post("/v1/predict", json={"url": "https://bit.ly/3xYz12"}).json()
    assert d["duzey"] != "dusuk" and d["notlar"]


@pytest.mark.parametrize("bad", ["not a url", "ftp://example.com/a", "javascript:alert(1)"])
def test_invalid_url_is_rejected(client, bad):
    assert client.post("/v1/predict", json={"url": bad}).status_code == 422


def test_explanation_can_be_disabled(client):
    d = client.post("/v1/predict", json={"url": "https://example.com/", "aciklama": False}).json()
    assert d["en_etkili_ozellikler"] == []


def test_stats_and_model_expose_live_settings(client):
    before = client.get("/v1/stats").json()["toplam_denetim"]
    client.post("/v1/predict", json={"url": "https://example.org/a"})
    s = client.get("/v1/stats").json()
    assert s["toplam_denetim"] == before + 1
    assert set(s["duzeyler"]) == {"yuksek", "orta", "belirsiz", "dusuk"}
    info = client.get("/v1/model").json()
    assert info["ortam"] in ("yerel", "canli") and 1 <= info["toplu_sinir"] <= 200


def test_security_headers(client):
    h = client.get("/").headers
    assert h["x-content-type-options"] == "nosniff" and "default-src 'self'" in h["content-security-policy"]


def test_detailed_result_is_opt_in(client):
    u = "http://paypal.com.secure-login.example.xyz/verify/account?id=42"
    assert client.post("/v1/predict", json={"url": u}).json()["ayrinti"] is None
    d = client.post("/v1/predict", json={"url": u, "ayrinti": True}).json()
    a = d["ayrinti"]
    assert d["parcalar"]["kayitli_alan_adi"] == "example.xyz"
    assert a["bulgular"] and a["oneriler"] and a["adres"]["alt_alan_adi"] == "paypal.com.secure-login"
    assert len(a["ozellikler"]) + len(a["kullanilmayan_ozellikler"]) == 38
    assert abs(a["ozellikler"][0]["katki"]) >= abs(a["ozellikler"][-1]["katki"])
    assert a["puan"]["sonuc"] == d["risk_puani"]


def test_analysis_endpoint_shape(client):
    r = client.get("/v1/analysis")
    if r.status_code == 404:
        pytest.skip("Derin analiz üretilmemiş")
    a = r.json()["analiz"]
    assert {"esik_egrisi", "kalibrasyon", "dilimler", "hatalar", "ozellik_grubu_cikarma", "ogrenme_egrisi"} <= set(a)
    assert all("hxxp" in x["adres"] for x in a["hatalar"]["kacirilan_oltalama"]["ornekler"])
