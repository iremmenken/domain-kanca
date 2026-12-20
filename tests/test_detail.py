"""Ayrıntılı inceleme: bulgular, adres bölümleri ve puan açıklaması."""
from phishdet import detail
from phishdet.features import extract_features
from phishdet.urls import parse_url


def _find(url):
    p = parse_url(url)
    return {b["baslik"]: b for b in detail.findings(p, extract_features(p))}


def test_brand_outside_domain_names_the_real_domain():
    f = _find("http://paypal.com.secure-login.example.xyz/verify/account?id=42")
    b = f["Marka adı gerçek alan adının dışında geçiyor"]
    assert b["siddet"] == "uyari" and "paypal" in b["aciklama"] and "example.xyz" in b["aciklama"]
    assert "Bağlantı şifresiz (http)" in f and ".xyz uzantısı kötüye kullanımda sık görülüyor" in f


def test_ip_and_hidden_words():
    f = _find("http://192.168.10.5:8080/l0g1n/")
    assert "Alan adı yerine IP adresi kullanılıyor" in f
    assert "login" in f["Gizlenmiş kelimeler var"]["aciklama"]
    assert "Standart dışı kapı kullanılıyor" in f


def test_lookalike_domain_is_reported_as_imitation():
    f = _find("http://xn--pypal-4ve.com/")
    assert "paypal" in f["Alan adı bir markayı taklit ediyor"]["aciklama"]
    assert "Latin harflerine benzeyen yabancı karakterler var" in f
    assert "Alan adında çok sayıda tire veya rakam" not in f      # punycode öneki tire sayılmaz


def test_clean_address_has_no_warnings_and_https_is_not_praised():
    p = parse_url("https://www.wikipedia.org/wiki/Phishing")
    bs = detail.findings(p, extract_features(p))
    assert not [b for b in bs if b["siddet"] in ("uyari", "dikkat")]
    https = next(b for b in bs if b["baslik"].startswith("Bağlantı şifreli"))
    assert https["siddet"] == "bilgi" and "göstermez" in https["aciklama"]
    assert [b["siddet"] for b in bs] == sorted((b["siddet"] for b in bs), key=detail.SEVERITIES.index)


def test_address_parts_decodes_and_lists_parameters():
    a = detail.address_parts(parse_url("http://sub.example.co.uk:8080/a%20b/c?x=1&y=2"))
    assert a["kayitli_alan_adi"] == "example.co.uk" and a["alt_alan_adi"] == "sub" and a["ust_duzey_alan_adi"] == "co.uk"
    assert a["kapi"] == 8080 and a["yol_cozulmus"] == "/a b/c" and a["yol_bolumleri"] == ["a%20b", "c"]
    assert a["sorgu_parametreleri"] == [{"ad": "x", "deger": "1"}, {"ad": "y", "deger": "2"}]


def test_score_story_explains_cascade_and_thresholds():
    s = detail.score_story("cascade", 0.99, None, 0.99, 0.5, 0.9, (0.04, 0.94))
    assert s["dil_modeli"] is None and "çağrılmadı" in s["yontem"] and "9,0 puan üstünde" in s["esige_uzaklik"]
    s = detail.score_story("ensemble", 0.9, 0.1, 0.5, 0.46, 0.82, None)
    assert s["uyusmazlik"] and s["sonuc"] == 50.0 and "Orta risk eşiğinin 4,0 puan üstünde" in s["esige_uzaklik"]
    assert "altında" in detail.score_story("features", 0.1, None, 0.1, 0.5, 0.9, None)["esige_uzaklik"]


def test_analysis_helpers():
    import numpy as np
    from phishdet import analysis as an
    assert an.defang("http://evil.example.com/a.b?x=1") == "hxxp://evil[.]example[.]com/a.b?x=1"
    y = np.r_[np.zeros(50, int), np.ones(50, int)]
    s = np.r_[np.linspace(0, 0.4, 50), np.linspace(0.6, 1, 50)]
    c = an.threshold_curve(y, s, n=11)
    assert c[0]["duyarlilik"] == 1 and c[0]["yanlis_pozitif_orani"] >= 0.98 and c[5]["duyarlilik"] == 1 and c[5]["yanlis_pozitif_orani"] == 0
    cal = an.calibration(y, s)
    assert 0 <= cal["ece"] <= 1 and sum(b["n"] for b in cal["kutular"]) == 100
    h = an.histogram(y, s)
    assert sum(h["oltalama"]) == 50 and sum(h["mesru"]) == 50
    assert sorted(sum(an.GROUPS.values(), [])) == sorted(an.FEATURE_NAMES)


def test_official_imitation_guard():
    from phishdet import detail
    from phishdet.urls import parse_url
    hit = lambda u: [b["baslik"] for b in detail.official_imitation(parse_url(u))]
    assert len(hit("https://mhrs.gov.com/")) == 2                      # sahte uzantı + kamu hizmeti adı
    assert hit("https://mhrs.gov.tr/vatandas") == []                   # resmi adres
    assert hit("https://www.wikipedia.org/wiki/Phishing") == []
    assert hit("http://e-devlet-mhrs.example.xyz/giris")               # hizmet adı başka alan adında
    assert hit("https://www.gov.uk/") == []                            # gov.uk gerçek bir son ektir
    lv = lambda u: {b["koruma"] for b in detail.official_imitation(parse_url(u))}
    assert lv("https://mhrs.gov.com/") == {"yuksek"} and lv("https://mhrs.gosv.tr/") == {"yuksek"}
    assert lv("https://haber.gov.com/") == {"orta"} and lv("https://enabiz-giris.example.net/") == {"orta"}
    assert hit("https://www.gow.com/") == [] and hit("https://go.tr/") == []   # benzerlik tek başına yetmez
