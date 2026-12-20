"""URL'den düşük maliyetli sözcüksel ve yapısal özellik çıkarımı (sayfa içeriği indirilmez)."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from urllib.parse import unquote

import numpy as np

from .urls import UrlParts, is_shortener, parse_url

SUSPICIOUS_TOKENS = frozenset({
    "login", "signin", "logon", "verify", "verification", "secure", "security", "account",
    "update", "confirm", "password", "passwd", "bank", "banking", "wallet", "webscr", "auth",
    "authenticate", "billing", "invoice", "payment", "recover", "recovery", "unlock", "suspend",
    "suspended", "limited", "alert", "validate", "validation", "credential", "session", "token",
    "giris", "dogrula", "dogrulama", "guvenlik", "hesap", "sifre", "odeme", "guncelle",
})

BRANDS = frozenset({
    "paypal", "apple", "icloud", "microsoft", "office365", "outlook", "google", "gmail", "amazon",
    "netflix", "facebook", "instagram", "whatsapp", "telegram", "dhl", "fedex", "usps", "chase",
    "wellsfargo", "binance", "coinbase", "metamask", "steam", "roblox", "linkedin", "dropbox",
    "adobe", "docusign", "yahoo", "ebay", "spotify", "twitter", "tiktok", "garanti", "ziraat",
    "akbank", "isbank", "yapikredi", "halkbank", "vakifbank", "edevlet", "turkiye", "trendyol",
    "hepsiburada", "sahibinden", "ptt",
})

LEGACY_TLDS = frozenset({"com", "org", "net", "edu", "gov", "mil", "int"})
ABUSED_TLDS = frozenset({
    "tk", "ml", "ga", "cf", "gq", "xyz", "top", "club", "online", "site", "icu", "buzz", "cyou",
    "click", "link", "live", "shop", "work", "info", "cfd", "sbs", "rest", "monster", "quest",
    "store", "fun", "space", "website", "vip", "win", "bid", "loan", "date", "men", "review",
    "country", "stream", "download", "gdn", "racing", "zip", "mov", "support", "app", "dev", "page",
})

# Latin harflerine benzeyen Kiril/Yunan/Ermeni karakterleri -> Latin karşılığı
CONFUSABLES = {
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "ɡ": "g", "ո": "n", "ս": "u", "ν": "v", "ο": "o",
    "α": "a", "ρ": "p", "τ": "t", "κ": "k", "ι": "i", "ε": "e", "ԛ": "q", "ѡ": "w", "м": "m",
    "к": "k", "т": "t", "в": "b", "н": "h", "ı": "i", "ɑ": "a", "ʏ": "y", "ᴏ": "o",
}
LEET = str.maketrans({"0": "o", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "@": "a", "$": "s"})

_TOKEN = re.compile(r"[a-z0-9]+")
_ALPHA_TOKEN = re.compile(r"[a-z]+")
_SPECIAL = set("@!~*'();:$,+=&_|^<>{}[]\\\"`")

# (özellik adı, kullanıcıya gösterilen Türkçe açıklama)
FEATURES: list[tuple[str, str]] = [
    ("url_length", "URL uzunluğu"),
    ("host_length", "Ana bilgisayar adı uzunluğu"),
    ("path_length", "Yol uzunluğu"),
    ("query_length", "Sorgu uzunluğu"),
    ("num_dots", "Nokta sayısı"),
    ("num_hyphens", "Tire sayısı"),
    ("num_digits", "Rakam sayısı"),
    ("digit_ratio", "Rakam oranı"),
    ("num_special", "Özel karakter sayısı"),
    ("num_percent", "Yüzde kodlamalı karakter sayısı"),
    ("num_params", "Sorgu parametresi sayısı"),
    ("path_depth", "Yol derinliği"),
    ("has_ip", "Alan adı yerine IP adresi kullanımı"),
    ("has_port", "Standart dışı port kullanımı"),
    ("is_https", "HTTPS kullanımı"),
    ("subdomain_depth", "Alt alan adı derinliği"),
    ("subdomain_length", "Alt alan adı uzunluğu"),
    ("domain_length", "Kayıtlı alan adı uzunluğu"),
    ("domain_digits", "Alan adındaki rakam sayısı"),
    ("domain_hyphens", "Alan adındaki tire sayısı"),
    ("suspicious_tokens", "Şüpheli kelime sayısı (giriş, doğrulama vb.)"),
    ("hidden_suspicious_tokens", "Gizlenmiş şüpheli kelime sayısı (kodlama/harf-rakam değişimi)"),
    ("brand_outside_domain", "Alan adı dışında marka adı kullanımı"),
    ("is_punycode", "Punycode (xn--) alan adı"),
    ("non_ascii_chars", "ASCII dışı karakter sayısı"),
    ("confusable_chars", "Latin harflerine benzeyen Unicode karakter sayısı"),
    ("mixed_script", "Aynı etikette karışık alfabe kullanımı"),
    ("url_entropy", "URL karakter entropisi"),
    ("host_entropy", "Ana bilgisayar adı karakter entropisi"),
    ("longest_token", "En uzun belirteç uzunluğu"),
    ("tld_length", "Üst düzey alan adı uzunluğu"),
    ("tld_is_legacy", "Yaygın üst düzey alan adı (com, org, net...)"),
    ("tld_is_country", "Ülke kodlu üst düzey alan adı"),
    ("tld_is_abused", "Kötüye kullanımı sık görülen üst düzey alan adı"),
    ("is_shortener", "URL kısaltma servisi"),
    ("has_www", "www öneki"),
    ("double_slash_in_path", "Yol içinde çift eğik çizgi"),
    ("has_at_symbol", "@ işareti kullanımı"),
]
FEATURE_NAMES = [n for n, _ in FEATURES]
FEATURE_LABELS = dict(FEATURES)


def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def decode_host(host: str) -> str:
    """Punycode (xn--) etiketlerini Unicode'a çevirir; çözülemeyen etiket olduğu gibi kalır."""
    out = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label[4:].encode("ascii").decode("punycode")
            except (UnicodeError, ValueError):
                pass
        out.append(label)
    return ".".join(out)


def _script(ch: str) -> str:
    if ch.isascii():
        return "LATIN" if ch.isalpha() else ""
    try:
        return unicodedata.name(ch).split(" ")[0]
    except ValueError:
        return "OTHER"


def deobfuscate(text: str) -> str:
    """Yüzde kodlamayı çözer, benzer Unicode karakterlerini Latin'e indirger, küçük harfe çevirir."""
    t = text
    for _ in range(2):
        t2 = unquote(t)
        if t2 == t:
            break
        t = t2
    t = unicodedata.normalize("NFKC", t).lower()
    return "".join(CONFUSABLES.get(c, c) for c in t)


def _count_keywords(tokens: list[str], vocab: frozenset[str]) -> int:
    n = 0
    for tok in tokens:
        if tok in vocab:
            n += 1
        elif len(tok) > 5 and any(k in tok for k in vocab if len(k) >= 5):
            n += 1
    return n


def _leet_variants(text: str) -> tuple[str, str]:
    base = text.translate(LEET)
    return base.replace("1", "l"), base.replace("1", "i")


def extract_features(url: str | UrlParts) -> dict[str, float]:
    """Tek bir URL için özellik sözlüğü üretir. Geçersiz URL'de ValueError atar."""
    p = url if isinstance(url, UrlParts) else parse_url(url)
    u = p.url
    host_u = decode_host(p.host)
    rest = p.path + ("?" + p.query if p.query else "")

    plain = (host_u + rest).lower()
    plain_tokens = _TOKEN.findall(plain)
    susp_plain = _count_keywords(plain_tokens, SUSPICIOUS_TOKENS)

    deob = deobfuscate(host_u + rest)
    v1, v2 = _leet_variants(deob)
    susp_deob = max(_count_keywords(_ALPHA_TOKEN.findall(v1), SUSPICIOUS_TOKENS),
                    _count_keywords(_ALPHA_TOKEN.findall(v2), SUSPICIOUS_TOKENS))

    dom_norm = deobfuscate(decode_host(p.domain))
    dom_l, dom_i = _leet_variants(dom_norm)
    brand_out = 0
    for variant in (v1, v2):
        toks = set(_ALPHA_TOKEN.findall(variant))
        hits = {b for b in BRANDS if b in toks or (len(b) >= 6 and b in variant)}
        hits = {b for b in hits if p.domain != b}  # alan adının kendisi marka ise sayılmaz
        brand_out = max(brand_out, len(hits))
    # alan adı etiketi gizlenmiş bir marka taklidi mi? (ör. paypa1, аpple)
    if p.domain not in BRANDS and (dom_l in BRANDS or dom_i in BRANDS):
        brand_out = max(brand_out, 1)

    non_ascii = sum(1 for c in host_u + unquote(rest) if not c.isascii())
    confus = sum(1 for c in host_u if c in CONFUSABLES)
    mixed = 0
    for label in host_u.split("."):
        scripts = {s for s in map(_script, label) if s}
        if len(scripts) > 1:
            mixed = 1
            break

    n_digits = sum(c.isdigit() for c in u)
    tld = p.suffix.split(".")[-1] if p.suffix else ""
    sub_labels = [x for x in p.subdomain.split(".") if x]
    has_www = bool(sub_labels) and sub_labels[0] == "www"
    depth_labels = sub_labels[1:] if has_www else sub_labels

    f = {
        "url_length": len(u),
        "host_length": len(p.host),
        "path_length": len(p.path),
        "query_length": len(p.query),
        "num_dots": u.count("."),
        "num_hyphens": u.count("-"),
        "num_digits": n_digits,
        "digit_ratio": n_digits / len(u),
        "num_special": sum(1 for c in u if c in _SPECIAL),
        "num_percent": u.count("%"),
        "num_params": (p.query.count("&") + 1) if p.query else 0,
        "path_depth": sum(1 for seg in p.path.split("/") if seg),
        "has_ip": int(p.is_ip),
        "has_port": int(p.port is not None and p.port not in (80, 443)),
        "is_https": int(p.scheme == "https"),
        "subdomain_depth": len(depth_labels),
        "subdomain_length": len(".".join(depth_labels)),
        "domain_length": 0 if p.is_ip else len(p.domain),
        "domain_digits": 0 if p.is_ip else sum(c.isdigit() for c in p.domain),
        "domain_hyphens": p.domain.count("-"),
        "suspicious_tokens": susp_plain,
        "hidden_suspicious_tokens": max(0, susp_deob - susp_plain),
        "brand_outside_domain": brand_out,
        "is_punycode": int("xn--" in p.host),
        "non_ascii_chars": non_ascii,
        "confusable_chars": confus,
        "mixed_script": mixed,
        "url_entropy": shannon_entropy(u),
        "host_entropy": shannon_entropy(p.host),
        "longest_token": max((len(t) for t in plain_tokens), default=0),
        "tld_length": len(tld),
        "tld_is_legacy": int(tld in LEGACY_TLDS),
        "tld_is_country": int(len(tld) == 2 and tld.isalpha()),
        "tld_is_abused": int(tld in ABUSED_TLDS),
        "is_shortener": int(is_shortener(p)),
        "has_www": int(has_www),
        "double_slash_in_path": int("//" in p.path),
        "has_at_symbol": int("@" in u),
    }
    return f


def feature_vector(url: str | UrlParts) -> np.ndarray:
    f = extract_features(url)
    return np.fromiter((f[n] for n in FEATURE_NAMES), dtype=np.float64, count=len(FEATURE_NAMES))


def feature_matrix(urls) -> np.ndarray:
    """URL listesi için (n, özellik sayısı) boyutlu matris."""
    X = np.zeros((len(urls), len(FEATURE_NAMES)), dtype=np.float64)
    for i, u in enumerate(urls):
        X[i] = feature_vector(u)
    return X
