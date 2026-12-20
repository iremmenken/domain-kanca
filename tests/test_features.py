import math

import numpy as np
import pytest

from phishdet.features import (FEATURE_NAMES, decode_host, deobfuscate, extract_features, feature_matrix,
                               feature_vector, shannon_entropy)


def test_schema_is_stable_and_complete():
    f = extract_features("https://www.example.com/")
    assert list(f) == FEATURE_NAMES
    assert all(isinstance(v, (int, float)) and math.isfinite(v) for v in f.values())
    assert feature_vector("https://www.example.com/").shape == (len(FEATURE_NAMES),)


def test_basic_counts():
    f = extract_features("http://a.b.example.com:8080/x/y-z/index.php?id=12&q=ab")
    assert f["is_https"] == 0 and f["has_port"] == 1
    assert f["subdomain_depth"] == 2 and f["path_depth"] == 3
    assert f["num_params"] == 2 and f["num_hyphens"] == 1
    assert f["query_length"] == len("id=12&q=ab")


def test_www_not_counted_as_subdomain_depth():
    f = extract_features("https://www.example.com/")
    assert f["has_www"] == 1 and f["subdomain_depth"] == 0


def test_ip_address():
    assert extract_features("http://192.168.0.1/login")["has_ip"] == 1
    assert extract_features("http://example.com/login")["has_ip"] == 0


def test_suspicious_and_brand_tokens():
    f = extract_features("http://paypal.com.secure-login.example.xyz/verify/account")
    assert f["suspicious_tokens"] >= 3
    assert f["brand_outside_domain"] >= 1 and f["tld_is_abused"] == 1
    assert extract_features("https://www.paypal.com/")["brand_outside_domain"] == 0


def test_hidden_tokens_via_leet_and_percent_encoding():
    assert extract_features("http://example.com/l0g1n/")["hidden_suspicious_tokens"] >= 1
    assert extract_features("http://example.com/%6C%6F%67%69%6E")["hidden_suspicious_tokens"] >= 1
    assert extract_features("http://example.com/login")["hidden_suspicious_tokens"] == 0


def test_homoglyph_detected_in_unicode_and_punycode():
    uni = extract_features("https://p\u0430ypal.com/")       # Kiril 'а'
    assert uni["confusable_chars"] == 1 and uni["mixed_script"] == 1 and uni["brand_outside_domain"] == 1
    puny = "https://xn--" + "p\u0430ypal".encode("punycode").decode() + ".com/"
    f = extract_features(puny)
    assert f["is_punycode"] == 1 and f["confusable_chars"] == 1 and f["mixed_script"] == 1


def test_pure_non_latin_domain_is_not_mixed_script():
    f = extract_features("https://пример.рф/")
    assert f["mixed_script"] == 0 and f["non_ascii_chars"] > 0


def test_shortener_flag():
    assert extract_features("https://bit.ly/3xYz12")["is_shortener"] == 1


def test_entropy():
    assert shannon_entropy("") == 0 and shannon_entropy("aaaa") == 0
    assert shannon_entropy("abcd") == pytest.approx(2.0)


def test_helpers():
    assert decode_host("xn--mnchen-3ya.de") == "münchen.de"
    assert deobfuscate("%6C%6Fgin") == "login"


def test_matrix_shape_and_invalid_url():
    X = feature_matrix(["https://a.com/", "http://b.org/x?y=1"])
    assert X.shape == (2, len(FEATURE_NAMES)) and np.isfinite(X).all()
    with pytest.raises(ValueError):
        extract_features("not a url")
