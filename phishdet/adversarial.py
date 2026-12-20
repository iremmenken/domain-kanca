"""Kaçınma (evasion) dönüşümleri. Yalnızca URL metni üzerinde çalışır; hiçbir sayfa ziyaret edilmez.

Eğitimde kullanılan dönüşümler (SEEN) ile yalnızca teste ayrılan dönüşümler (HELD_OUT) ayrıdır;
böylece dayanıklılık kazanımı, eğitimde görülmemiş bir kaçınma türünde de ölçülür.
"""
from __future__ import annotations

import random
import string
from urllib.parse import urlsplit, urlunsplit

from .urls import clean_url, parse_url

LATIN_TO_CONFUSABLE = {"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у",
                       "i": "і", "s": "ѕ", "j": "ј", "h": "һ", "d": "ԁ"}
LEET_MAP = {"o": "0", "i": "1", "l": "1", "e": "3", "a": "4", "s": "5", "t": "7"}
BENIGN_SUBDOMAINS = ["www", "support", "help", "mail", "docs", "accounts.google.com", "www.paypal.com",
                     "login.microsoftonline.com", "appleid.apple.com", "secure", "portal", "cdn", "my"]
NEUTRAL_SUBDOMAINS = ["www", "m", "blog", "shop", "news", "docs", "cdn", "static", "en", "tr"]
BENIGN_PATH_TOKENS = ["about", "products", "news", "blog", "category", "articles", "en", "tr", "index.html",
                      "contact", "services", "2024", "2025", "docs", "help", "home", "wiki", "page"]
BENIGN_QUERY = ["lang=en", "page=2", "ref=home", "sort=asc", "id=1024", "view=list", "q=news", "tab=overview"]
SHORTENERS = ["bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "rb.gy"]

SEEN = ("homoglyph", "subdomain", "token_stuffing", "percent_encoding")
HELD_OUT = ("leet",)
ALL = SEEN + HELD_OUT + ("combined",)
TR_NAMES = {"homoglyph": "Benzer Unicode karakteri", "subdomain": "Gereksiz alt alan adı ekleme",
            "token_stuffing": "Belirteç doldurma", "percent_encoding": "Yüzde kodlama",
            "leet": "Harf-rakam değiştirme", "combined": "Birleşik (iki dönüşüm)",
            "shortener": "URL kısaltma"}


def _split(url: str):
    sp = urlsplit(url)
    host = sp.hostname or ""
    port = f":{sp.port}" if sp.port else ""
    return sp, host, port


def homoglyph(url: str, rng: random.Random) -> str:
    """Kayıtlı alan adı etiketindeki 1-3 Latin harfini benzer Kiril harfiyle değiştirir."""
    p = parse_url(url)
    if p.is_ip or not p.domain:
        return url
    idx = [i for i, c in enumerate(p.domain) if c in LATIN_TO_CONFUSABLE]
    if not idx:
        return url
    chosen = set(rng.sample(idx, k=min(len(idx), rng.randint(1, 3))))
    label = "".join(LATIN_TO_CONFUSABLE[c] if i in chosen else c for i, c in enumerate(p.domain))
    if rng.random() < 0.5:  # tarayıcının adres çubuğu API'sinin verdiği punycode biçimi
        label = "xn--" + label.encode("punycode").decode("ascii")
    host = ".".join(x for x in (p.subdomain, label, p.suffix) if x)
    sp, _, port = _split(url)
    return urlunsplit((sp.scheme, host + port, sp.path, sp.query, ""))


def subdomain(url: str, rng: random.Random, neutral: bool = False) -> str:
    """Ana bilgisayarın başına güven veren görünümlü alt alan adları ekler."""
    sp, host, port = _split(url)
    if parse_url(url).is_ip:
        return url
    pool = NEUTRAL_SUBDOMAINS if neutral else BENIGN_SUBDOMAINS
    extra = ".".join(rng.sample(pool, k=1 if neutral else rng.randint(1, 3)))
    if host.startswith("www."):
        host = host[4:]
    return urlunsplit((sp.scheme, f"{extra}.{host}{port}", sp.path, sp.query, ""))


def token_stuffing(url: str, rng: random.Random) -> str:
    """Yol ve sorguya zararsız görünen belirteçler ekleyerek şüpheli sinyalleri seyreltir."""
    sp, host, port = _split(url)
    toks = rng.sample(BENIGN_PATH_TOKENS, k=rng.randint(2, 5))
    path = sp.path.rstrip("/") + "/" + "/".join(toks)
    q = "&".join(rng.sample(BENIGN_QUERY, k=rng.randint(1, 3)))
    query = f"{sp.query}&{q}" if sp.query else q
    return urlunsplit((sp.scheme, host + port, path, query, ""))


def percent_encoding(url: str, rng: random.Random) -> str:
    """Yol ve sorgudaki harf/rakamların bir kısmını %XX biçiminde kodlar."""
    sp, host, port = _split(url)
    rate = rng.uniform(0.3, 1.0)

    def enc(s: str) -> str:
        out, i = [], 0
        while i < len(s):
            c = s[i]
            if c == "%" and i + 2 < len(s):
                out.append(s[i:i + 3]); i += 3; continue
            out.append(f"%{ord(c):02X}" if c.isascii() and c.isalnum() and rng.random() < rate else c)
            i += 1
        return "".join(out)

    if len(sp.path) <= 1 and not sp.query:
        return url
    return urlunsplit((sp.scheme, host + port, enc(sp.path), enc(sp.query), ""))


def leet(url: str, rng: random.Random) -> str:
    """Alan adı son eki dışındaki harfleri benzer rakamlarla değiştirir (login -> l0g1n)."""
    p = parse_url(url)
    sp, host, port = _split(url)
    rate = rng.uniform(0.4, 0.9)

    def sw(s: str) -> str:
        return "".join(LEET_MAP[c] if c in LEET_MAP and rng.random() < rate else c for c in s)

    if not p.is_ip:
        left = ".".join(x for x in (p.subdomain, p.domain) if x)
        host = ".".join(x for x in (sw(left), p.suffix) if x)
    return urlunsplit((sp.scheme, host + port, sw(sp.path), sp.query, ""))


def shortener(url: str, rng: random.Random) -> str:
    """URL'yi bir kısaltma servisi adresiyle değiştirir (hedef, metinden anlaşılamaz)."""
    code = "".join(rng.choices(string.ascii_letters + string.digits, k=rng.randint(6, 8)))
    return f"https://{rng.choice(SHORTENERS)}/{code}"


_FUNCS = {"homoglyph": homoglyph, "subdomain": subdomain, "token_stuffing": token_stuffing,
          "percent_encoding": percent_encoding, "leet": leet, "shortener": shortener}


def apply(name: str, url: str, rng: random.Random) -> str:
    """Dönüşümü uygular; sonuç geçerli bir URL değilse özgün URL'yi döndürür."""
    try:
        if name == "combined":
            a, b = rng.sample(SEEN + HELD_OUT, k=2)
            out = _FUNCS[b](_FUNCS[a](url, rng), rng)
        else:
            out = _FUNCS[name](url, rng)
        cleaned = clean_url(out)
        return cleaned or url
    except (ValueError, UnicodeError):
        return url


def transform_many(name: str, urls, seed: int) -> list[str]:
    rng = random.Random(seed)
    return [apply(name, u, rng) for u in urls]


def augment_training(urls, labels, seed: int, rate: float = 0.5):
    """Eğitim kümesine SEEN dönüşümleriyle üretilmiş kopyalar ekler.

    Etiketten bağımsız dönüşümler (alt alan adı, belirteç doldurma, yüzde kodlama) her iki sınıfa da
    uygulanır; böylece model "dönüşüm var = oltalama" kısa yolunu değil değişmezliği öğrenir.
    Benzer karakter dönüşümü yalnızca oltalama örneklerine uygulanır.
    """
    rng = random.Random(seed)
    new_urls, new_labels = [], []
    for u, y in zip(urls, labels):
        if rng.random() >= rate:
            continue
        name = rng.choice(SEEN if y == 1 else ("subdomain", "token_stuffing", "percent_encoding"))
        try:
            out = subdomain(u, rng, neutral=True) if (name == "subdomain" and y == 0) else _FUNCS[name](u, rng)
            out = clean_url(out)
        except (ValueError, UnicodeError):
            out = None
        if out and out != u:
            new_urls.append(out)
            new_labels.append(y)
    return new_urls, new_labels
