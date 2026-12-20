import random

import pytest

from phishdet import adversarial as adv
from phishdet.features import extract_features
from phishdet.urls import clean_url, parse_url

URL = "http://secure-login.example.com/account/verify?id=42"


@pytest.mark.parametrize("name", adv.ALL + ("shortener",))
def test_transforms_yield_valid_urls(name):
    for seed in range(20):
        out = adv.apply(name, URL, random.Random(seed))
        assert clean_url(out) == out


def test_transforms_are_deterministic():
    assert adv.transform_many("combined", [URL] * 5, seed=3) == adv.transform_many("combined", [URL] * 5, seed=3)


def test_homoglyph_keeps_suffix_and_is_detectable():
    out = adv.homoglyph(URL, random.Random(1))
    assert out != URL and parse_url(out).suffix == "com"
    f = extract_features(out)
    assert f["confusable_chars"] >= 1


def test_subdomain_keeps_registered_domain():
    out = adv.subdomain(URL, random.Random(1))
    assert parse_url(out).registered_domain == "example.com"
    assert extract_features(out)["subdomain_depth"] > extract_features(URL)["subdomain_depth"]


def test_percent_encoding_decodes_back():
    from urllib.parse import unquote
    out = adv.percent_encoding(URL, random.Random(2))
    assert "%" in out and unquote(out) == URL


def test_leet_hides_keywords_but_features_recover_them():
    out = adv.leet("http://example.com/login/secure", random.Random(0))
    f = extract_features(out)
    assert f["suspicious_tokens"] + f["hidden_suspicious_tokens"] >= 1


def test_shortener_is_flagged():
    assert extract_features(adv.shortener(URL, random.Random(0)))["is_shortener"] == 1


def test_augmentation_only_uses_seen_transforms_and_keeps_labels():
    urls = [URL, "https://www.wikipedia.org/wiki/Main_Page"] * 50
    labels = [1, 0] * 50
    new_urls, new_labels = adv.augment_training(urls, labels, seed=1, rate=1.0)
    assert len(new_urls) == len(new_labels) > 0
    assert all(clean_url(u) == u for u in new_urls)
    # meşru örneklere benzer karakter dönüşümü uygulanmaz
    assert all(extract_features(u)["confusable_chars"] == 0 for u, y in zip(new_urls, new_labels) if y == 0)
