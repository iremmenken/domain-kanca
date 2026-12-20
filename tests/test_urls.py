import pytest

from phishdet.urls import clean_url, is_ip_host, parse_url, registered_domain


def test_clean_lowercases_and_drops_fragment():
    assert clean_url("HTTP://Example.COM/Path#frag") == "http://example.com/Path"


def test_clean_adds_scheme_and_root_path():
    assert clean_url("example.com") == "http://example.com/"


def test_clean_removes_tracking_params_only():
    u = clean_url("https://a.example.com/p?utm_source=x&id=5&fbclid=abc")
    assert u == "https://a.example.com/p?id=5"


@pytest.mark.parametrize("bad", ["", "   ", "ftp://example.com/x", "javascript:alert(1)", "http://", "http://nodot/",
                                 "http://exa mple.com/", None, "http://" + "a" * 3000 + ".com/"])
def test_clean_rejects_invalid(bad):
    assert clean_url(bad) is None


def test_default_port_dropped_custom_kept():
    assert clean_url("https://example.com:443/a") == "https://example.com/a"
    assert clean_url("http://example.com:8080/a") == "http://example.com:8080/a"


def test_parse_multi_level_suffix():
    p = parse_url("https://login.secure.example.co.uk/a/b?x=1")
    assert (p.subdomain, p.domain, p.suffix, p.registered_domain) == ("login.secure", "example", "co.uk", "example.co.uk")
    assert p.path == "/a/b" and p.query == "x=1" and not p.is_ip


def test_parse_private_suffix_separates_hosting_tenants():
    assert registered_domain("https://evil.github.io/x") == "evil.github.io"
    assert registered_domain("https://other.github.io/x") == "other.github.io"


@pytest.mark.parametrize("host", ["192.168.1.10", "0xC0A8010A", "3232235786", "0x7f.0.0.1", "[2001:db8::1]"])
def test_ip_hosts(host):
    assert is_ip_host(host)
    assert parse_url(f"http://{host}/login").is_ip


@pytest.mark.parametrize("host", ["example.com", "123abc.com", "a.b.c.d.e"])
def test_non_ip_hosts(host):
    assert not is_ip_host(host)


def test_parse_invalid_raises():
    with pytest.raises(ValueError):
        parse_url("not a url")
