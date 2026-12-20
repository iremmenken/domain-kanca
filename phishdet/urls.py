"""URL temizleme ve ayrıştırma. Hiçbir işlev ağa bağlanmaz; yalnızca metin üzerinde çalışır."""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import tldextract

# Paketle gelen Public Suffix List kopyası kullanılır; ağ isteği yapılmaz.
_EXTRACT = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)

MAX_URL_LENGTH = 2048

TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "igshid",
    "mc_cid", "mc_eid", "_ga", "_gl", "_hsenc", "_hsmi", "mkt_tok", "ref_src",
    "vero_id", "oly_anon_id", "oly_enc_id", "s_cid", "twclid", "ttclid",
})

SHORTENER_DOMAINS = frozenset({
    "bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "rb.gy", "goo.gl", "ow.ly",
    "buff.ly", "shorturl.at", "tiny.cc", "t.ly", "s.id", "rebrand.ly", "lnkd.in",
    "v.gd", "qr.ae", "bl.ink", "short.io", "tr.im", "kisa.link", "bitly.com",
    "qrco.de", "q-r.to", "ead.me",
})

_STRIP = re.compile(r"[\t\r\n]")
_CTRL = re.compile(r"[\x00-\x20\x7f]")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")
_HEX_PART = re.compile(r"^0x[0-9a-f]+$", re.I)


@dataclass(frozen=True)
class UrlParts:
    url: str
    scheme: str
    host: str
    port: int | None
    path: str
    query: str
    subdomain: str          # kayıtlı alan adının solundaki kısım
    domain: str             # kayıtlı alan adının etiketi (ör. "example")
    suffix: str             # genel son ek (ör. "com.tr")
    registered_domain: str  # ör. "example.com.tr"; IP ise IP'nin kendisi
    is_ip: bool


def is_ip_host(host: str) -> bool:
    """Onluk, onaltılık, tamsayı biçimli IPv4 veya IPv6 ana bilgisayarlarını tanır."""
    h = host.strip("[]")
    if not h:
        return False
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    parts = h.split(".")
    return len(parts) <= 4 and all(p.isdigit() or _HEX_PART.match(p) for p in parts)


def clean_url(raw: str) -> str | None:
    """Ham URL'yi normalleştirir; geçersizse None döner.

    Parça (#...) ve izleme parametreleri atılır, şema ve ana bilgisayar küçük harfe çevrilir.
    """
    if not isinstance(raw, str):
        return None
    s = _STRIP.sub("", raw.strip())  # tarayıcılar gibi sekme/satır sonlarını at
    if not s or len(s) > MAX_URL_LENGTH or _CTRL.search(s):
        return None
    if not _SCHEME.match(s):
        s = "http://" + s
    try:
        sp = urlsplit(s)
        host = (sp.hostname or "").lower().rstrip(".")
        port = sp.port
    except ValueError:
        return None
    if sp.scheme.lower() not in ("http", "https") or not host:
        return None
    if not is_ip_host(host) and "." not in host:
        return None
    if any(c in host for c in " <>\"'\\^`{|}"):
        return None
    netloc = f"[{host}]" if ":" in host else host
    if port and not ((sp.scheme.lower() == "http" and port == 80) or (sp.scheme.lower() == "https" and port == 443)):
        netloc += f":{port}"
    query = sp.query
    if query:
        try:
            pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=False)
            kept = [(k, v) for k, v in pairs if k.lower() not in TRACKING_PARAMS]
            if len(kept) != len(pairs):
                query = urlencode(kept, doseq=True)
        except ValueError:
            pass
    return urlunsplit((sp.scheme.lower(), netloc, sp.path or "/", query, ""))


@lru_cache(maxsize=50_000)
def _extract(host: str):
    return _EXTRACT(host)


def parse_url(url: str) -> UrlParts:
    """Temizlenmiş URL'yi bileşenlerine ayırır. Geçersiz URL için ValueError atar."""
    cleaned = clean_url(url)
    if cleaned is None:
        raise ValueError(f"Geçersiz URL: {url!r}")
    sp = urlsplit(cleaned)
    host = (sp.hostname or "").lower()
    ip = is_ip_host(host)
    if ip:
        sub, dom, suf, reg = "", host, "", host
    else:
        ext = _extract(host)
        sub, dom, suf = ext.subdomain, ext.domain, ext.suffix
        reg = f"{dom}.{suf}" if dom and suf else host
        if not suf:  # bilinmeyen son ek: son etiketi son ek say
            labels = host.split(".")
            suf, dom = labels[-1], labels[-2] if len(labels) > 1 else ""
            sub = ".".join(labels[:-2])
            reg = f"{dom}.{suf}" if dom else host
    return UrlParts(cleaned, sp.scheme, host, sp.port, sp.path, sp.query, sub, dom, suf, reg, ip)


def registered_domain(url: str) -> str | None:
    try:
        return parse_url(url).registered_domain
    except ValueError:
        return None


def is_shortener(parts: UrlParts) -> bool:
    return parts.registered_domain in SHORTENER_DOMAINS or parts.host in SHORTENER_DOMAINS
