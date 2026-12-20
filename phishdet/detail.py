"""Tek bir URL için ayrıntılı inceleme: adresin bölümleri, okunabilir bulgular ve öneriler.

Buradaki bulgular kural tabanlı gözlemlerdir ve yalnızca adres metninden türetilir; risk puanını
model belirler. Bulgular, puanın neden böyle çıktığını insanın okuyabileceği biçimde destekler.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, unquote

from .features import (ABUSED_TLDS, BRANDS, CONFUSABLES, SUSPICIOUS_TOKENS, _ALPHA_TOKEN, _TOKEN, _leet_variants,
                       decode_host, deobfuscate)
from .urls import UrlParts

# önem sırası: panel bulguları bu sırayla gösterir
SEVERITIES = ("uyari", "dikkat", "bilgi", "olumlu")


# Resmi kurum uzantısına benzeyen etiketler: "gov.com" bir devlet uzantısı değil, herkesin alabileceği bir .com adıdır.
OFFICIAL_LABELS = frozenset({"gov", "govt", "gouv", "gob", "edu", "mil", "k12", "bel", "pol", "tsk", "devlet"})
OFFICIAL_SUFFIXES = ("gov.tr", "edu.tr", "k12.tr", "bel.tr", "pol.tr", "tsk.tr", "mil.tr")
# Türkiye'de sık taklit edilen kamu hizmetleri ve resmi adresleri. Model özelliklerine dahil değildir;
# yalnızca bulgu ve kural koruması için kullanılır.
PUBLIC_SERVICES = {"mhrs": "mhrs.gov.tr", "enabiz": "enabiz.gov.tr", "edevlet": "turkiye.gov.tr", "uyap": "uyap.gov.tr",
                   "eokul": "e-okul.meb.gov.tr", "osym": "osym.gov.tr", "sgk": "sgk.gov.tr", "gib": "gib.gov.tr",
                   "ivd": "ivd.gib.gov.tr", "nvi": "nvi.gov.tr", "egm": "egm.gov.tr", "meb": "meb.gov.tr"}


def _near(a: str, b: str) -> bool:
    """Tek harf ekleme, silme veya değiştirme uzaklığında mı (a != b)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def official_imitation(p: UrlParts) -> list[dict]:
    """Resmi kurum taklidi kalıpları. Bu bulgular "kural koruması"nı tetikler (bkz. predictor.predict).

    Tek kalıp düzeyi en az Orta yapar. Kamu hizmeti adı ile sahte ya da benzetilmiş resmi uzantı birlikte
    görülürse (mhrs.gov.com, mhrs.gosv.tr) düzey Yüksek olur: bu birleşimin masum bir açıklaması yoktur.
    """
    if p.is_ip or any(p.suffix == s or p.suffix.endswith("." + s) for s in OFFICIAL_SUFFIXES):
        return []
    out, reg = [], p.registered_domain or p.host
    labels = [x for part in decode_host(p.host).lower().split(".") for x in part.split("-")]
    hit = next((s for s in PUBLIC_SERVICES if s in labels), None)
    dom = deobfuscate(decode_host(p.domain)).lower()
    fake = p.domain in OFFICIAL_LABELS
    lookalike = not fake and bool(hit) and any(v == "gov" or _near(v, "gov") for v in {dom, *_leet_variants(dom)})
    strong = "yuksek" if hit and (fake or lookalike) else "orta"
    if fake:
        out.append({"siddet": "uyari", "koruma": strong, "baslik": "Alan adı resmi kurum uzantısını taklit ediyor",
                    "aciklama": f"{reg} bir devlet veya kurum uzantısı değildir; herkesin satın alabileceği sıradan bir "
                                f".{p.suffix} alan adıdır. Solundaki her şeyi alan adının sahibi dilediği gibi yazabilir. "
                                "Türkiye'deki resmi adresler .gov.tr ile biter."})
    if lookalike:
        out.append({"siddet": "uyari", "koruma": strong, "baslik": "Alan adı resmi uzantıya benzetilmiş",
                    "aciklama": f"{reg} alan adı, resmi “gov” uzantısının bir harf farklı yazılmış halidir. "
                                "Göz ucuyla bakınca .gov.tr gibi okunur, ama sıradan bir alan adıdır."})
    if hit:
        out.append({"siddet": "uyari", "koruma": strong, "baslik": "Bir kamu hizmetinin adı geçiyor ama adres resmi değil",
                    "aciklama": f"Adreste “{hit}” adı var. Bu hizmetin resmi adresi {PUBLIC_SERVICES[hit]}; "
                                f"bu bağlantı ise {reg} alan adına gidiyor."})
    return out


def _matches(tokens, vocab) -> list[str]:
    """features._count_keywords ile aynı eşleşme kuralı; sayı yerine eşleşen kelimeleri döndürür."""
    out = []
    for tok in tokens:
        if tok in vocab:
            out.append(tok)
        elif len(tok) > 5:
            hit = next((k for k in sorted(vocab) if len(k) >= 5 and k in tok), None)
            if hit:
                out.append(hit)
    return sorted(set(out))


def _join(words) -> str:
    return ", ".join(words)


def address_parts(p: UrlParts) -> dict:
    host_u = decode_host(p.host)
    try:
        params = [{"ad": k, "deger": v} for k, v in parse_qsl(p.query, keep_blank_values=True)]
    except ValueError:
        params = []
    path_decoded = unquote(p.path)
    return {"temizlenmis_adres": p.url, "uzunluk": len(p.url), "sema": p.scheme,
            "ana_bilgisayar": p.host, "ana_bilgisayar_cozulmus": host_u if host_u != p.host else None,
            "alt_alan_adi": p.subdomain or None, "kayitli_alan_adi": p.registered_domain or p.host,
            "ust_duzey_alan_adi": p.suffix or None, "ip": p.is_ip, "kapi": p.port,
            "yol": p.path, "yol_cozulmus": path_decoded if path_decoded != p.path else None,
            "yol_bolumleri": [s for s in p.path.split("/") if s], "sorgu_parametreleri": params}


def findings(p: UrlParts, f: dict[str, float]) -> list[dict]:
    """Özellik değerlerinden okunabilir bulgular üretir. `f`: features.extract_features çıktısı."""
    out: list[dict] = []

    def add(sev, title, text):
        out.append({"siddet": sev, "baslik": title, "aciklama": text})

    reg = p.registered_domain or p.host
    host_u = decode_host(p.host)
    rest = p.path + ("?" + p.query if p.query else "")
    plain_tokens = _TOKEN.findall((host_u + rest).lower())
    deob = deobfuscate(host_u + rest)
    v1, v2 = _leet_variants(deob)
    susp = _matches(plain_tokens, SUSPICIOUS_TOKENS)
    hidden = sorted(set(_matches(_ALPHA_TOKEN.findall(v1), SUSPICIOUS_TOKENS)
                        + _matches(_ALPHA_TOKEN.findall(v2), SUSPICIOUS_TOKENS)) - set(susp))
    brands = sorted({b for v in (v1, v2) for b in BRANDS
                     if (b in set(_ALPHA_TOKEN.findall(v)) or (len(b) >= 6 and b in v)) and p.domain != b})

    if f["has_ip"]:
        add("uyari", "Alan adı yerine IP adresi kullanılıyor",
            f"Adres doğrudan {reg} numarasına gidiyor. Tanınan kurumlar bağlantılarında alan adı kullanır; "
            "IP adresi, kimin sitesi olduğunu gizlemenin yaygın bir yoludur.")
    out.extend(official_imitation(p))
    dom_norm = deobfuscate(decode_host(p.domain))
    imitated = sorted({v for v in _leet_variants(dom_norm) if v in BRANDS and p.domain not in BRANDS})
    if imitated:
        add("uyari", "Alan adı bir markayı taklit ediyor",
            f"{reg} alan adı, benzer karakterler ve harf-rakam değişimleri geri alındığında “{imitated[0]}” olarak "
            f"okunuyor, ama {imitated[0]} markasının alan adı değil.")
    elif f["brand_outside_domain"] and brands:
        add("uyari", "Marka adı gerçek alan adının dışında geçiyor",
            f"Adreste {_join(brands)} adı var, ama bağlantının gittiği alan adı {reg}. "
            "Marka adını alt alan adına veya yola yazmak, adresi o kuruma aitmiş gibi göstermenin bilinen yoludur.")
    elif f["brand_outside_domain"]:
        add("uyari", "Alan adı bir markayı taklit ediyor olabilir",
            f"{reg} alan adı, harf ve rakam değişimleri geri alındığında bilinen bir marka adına dönüşüyor.")
    if f["hidden_suspicious_tokens"] and hidden:
        add("uyari", "Gizlenmiş kelimeler var",
            f"Kodlama ve harf-rakam değişimleri geri alındığında şu kelimeler ortaya çıkıyor: {_join(hidden)}. "
            "Kelimeyi 0, 1, 3 gibi rakamlarla veya yüzde kodlamayla yazmak, süzgeçlerden kaçmak için yapılır.")
    if f["confusable_chars"] or f["mixed_script"]:
        fake = sorted({c for c in host_u if c in CONFUSABLES})
        add("uyari", "Latin harflerine benzeyen yabancı karakterler var",
            f"Alan adında başka alfabelerden {int(max(f['confusable_chars'], 1))} karakter bulunuyor"
            + (f" ({_join(fake)})" if fake else "") + f". Gözle bakınca “{deobfuscate(host_u)}” gibi okunur, "
            "ama farklı bir alan adıdır.")
    elif f["is_punycode"]:
        add("dikkat", "Alan adı punycode ile yazılmış",
            f"{p.host} adresi tarayıcıda “{host_u}” olarak görünür. Uluslararası alan adlarında olağandır, "
            "ama benzer görünümlü sahte adresler de bu yolla kurulur.")
    if f["has_at_symbol"]:
        add("uyari", "Adreste @ işareti var",
            "Tarayıcılar @ işaretinden önceki kısmı kullanıcı adı sayar ve yok sayar; gerçek hedef sonraki kısımdır. "
            "Bu, adresin başına güvenilir görünen bir ad koymak için kullanılır.")
    if f["is_shortener"]:
        add("dikkat", "Kısaltılmış bağlantı",
            f"{reg} bir kısaltma servisidir. Bağlantının asıl hedefi adres metninden anlaşılamaz; "
            "puan yalnızca kısaltılmış adrese aittir.")
    if f["tld_is_abused"] and not f["is_shortener"]:
        tld = p.suffix.split(".")[-1]
        add("dikkat", f".{tld} uzantısı kötüye kullanımda sık görülüyor",
            f".{tld} uzantılı alan adları ucuz ve kolay alındığı için oltalama kampanyalarında sık kullanılır. "
            "Bu uzantıyı kullanan pek çok meşru site de vardır; tek başına kanıt değildir.")
    if susp:
        add("dikkat", "Giriş ve doğrulama çağrıştıran kelimeler var",
            f"Adreste şu kelimeler geçiyor: {_join(susp)}. Oltalama sayfaları kullanıcıyı giriş yapmaya veya "
            "hesabını doğrulamaya yönlendirdiği için bu kelimeler sık görülür.")
    if f["subdomain_depth"] >= 3:
        add("dikkat", "Çok katmanlı alt alan adı",
            f"Gerçek alan adının ({reg}) solunda {int(f['subdomain_depth'])} katman var. Uzun alt alan adları, "
            "dar ekranda gerçek alan adını görünmez kılar.")
    if f["has_port"]:
        add("dikkat", "Standart dışı kapı kullanılıyor",
            f"Adres {p.port} numaralı kapıya gidiyor. Herkese açık siteler neredeyse her zaman 80 veya 443 kullanır.")
    if f["num_percent"] >= 3:
        add("dikkat", "Yoğun yüzde kodlama",
            f"Adreste {int(f['num_percent'])} yüzde kodlamalı karakter var. Çözülmüş hali: {unquote(rest)[:200]}")
    if f["double_slash_in_path"]:
        add("dikkat", "Yol içinde çift eğik çizgi", "Yolda // geçiyor; yönlendirme ve gizleme için kullanılabilir.")
    if not f["is_punycode"] and (f["domain_hyphens"] >= 2 or f["domain_digits"] >= 3):
        add("dikkat", "Alan adında çok sayıda tire veya rakam",
            f"{reg} alan adında {int(f['domain_hyphens'])} tire ve {int(f['domain_digits'])} rakam var. "
            "Kelimeleri tireyle birleştiren uzun alan adları taklit sitelerde yaygındır.")
    if f["url_length"] > 120:
        add("dikkat", "Adres olağandışı uzun", f"Adres {int(f['url_length'])} karakter uzunluğunda.")
    if not f["is_https"]:
        add("dikkat", "Bağlantı şifresiz (http)",
            "Adres https yerine http ile başlıyor. Bu bağlantı üzerinden girilen bilgiler yolda okunabilir.")
    else:
        add("bilgi", "Bağlantı şifreli (https)",
            "Bu yalnızca bağlantının şifrelendiğini gösterir; sitenin kime ait olduğunu veya güvenilir olduğunu göstermez. "
            "Oltalama sitelerinin çoğu da https kullanır.")
    if f["tld_is_legacy"] and not f["has_ip"]:
        add("olumlu", "Yaygın bir alan adı uzantısı", f".{p.suffix.split('.')[-1]} uzantısı yaygın ve köklü bir uzantıdır.")
    if not any(x["siddet"] in ("uyari", "dikkat") for x in out):
        add("olumlu", "Adres metninde bilinen bir risk işareti yok",
            "IP adresi, marka taklidi, gizlenmiş kelime, benzer karakter veya kısaltma servisi saptanmadı.")
    out.sort(key=lambda x: SEVERITIES.index(x["siddet"]))
    return out


ADVICE = {
    "yuksek": ["Bağlantıyı açmayın; açtıysanız parola, kart veya kimlik bilgisi girmeyin.",
               "İleti bir kurumdan geliyor görünüyorsa kurumun adresini tarayıcıya kendiniz yazarak gidin.",
               "Göndereni tanıyorsanız, bağlantıyı gerçekten onun gönderdiğini başka bir yoldan doğrulayın.",
               "Bilgi girdiyseniz ilgili parolayı hemen değiştirin ve bankanıza veya kurumunuza haber verin."],
    "orta": ["Bağlantıyı açmadan önce yukarıdaki gerçek alan adının beklediğiniz kuruma ait olduğunu denetleyin.",
             "Emin değilseniz bağlantıya tıklamak yerine kurumun adresini tarayıcıya kendiniz yazın.",
             "Açtığınız sayfa parola veya ödeme bilgisi istiyorsa durun ve kaynağı doğrulayın."],
    "belirsiz": ["Kısaltılmış bağlantının hedefi bilinmiyor; göndereni tanımıyorsanız açmayın.",
                 "Gönderenden bağlantının tam adresini isteyin ve o adresi burada denetleyin."],
    "dusuk": ["Adres metninde belirgin bir risk işareti yok; yine de gerçek alan adının beklediğiniz site olduğuna bakın.",
              "Düşük puan güvenlik garantisi değildir: yeni kurulmuş veya ele geçirilmiş bir site adres metninden anlaşılamaz."],
}


def _n(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def score_story(system: str, feat: float, llm: float | None, final: float, t_med: float, t_high: float,
                band: tuple[float, float] | None) -> dict:
    """Puanın nasıl oluştuğunu açıklar. Tüm puanlar 0-1 aralığındadır; çıktı 0-100 ölçeğindedir."""
    if system == "features":
        how = "Puan, adresten çıkarılan özelliklerle çalışan modelin verdiği olasılıktır."
    elif system == "llm":
        how = "Puan, dil modelinin adres için ürettiği gömme üzerinde çalışan sınıflandırıcının verdiği olasılıktır."
    elif system == "ensemble":
        how = "Puan, özellik modeli ile dil modelinin puanlarının logit ortalamasıdır; iki model eşit ağırlıkla sayılır."
    elif llm is None:
        how = ("Özellik modeli yeterince emindi; dil modeli çağrılmadı. Dil modeli yalnızca özellik modelinin puanı "
               f"{_n(100 * band[0], 0)} ile {_n(100 * band[1], 0)} arasında kaldığında devreye girer.")
    else:
        how = (f"Özellik modeli kararsız kaldı (puanı {_n(100 * band[0], 0)} ile {_n(100 * band[1], 0)} arasında), bu yüzden "
               "karar dil modeline bırakıldı ve onun puanı bu aralığa ölçeklendi.")
    if final > t_high:
        gap = f"Yüksek risk eşiğinin {_n(100 * (final - t_high))} puan üstünde."
    elif final > t_med:
        gap = f"Orta risk eşiğinin {_n(100 * (final - t_med))} puan üstünde, yüksek risk eşiğinin {_n(100 * (t_high - final))} puan altında."
    else:
        gap = f"Orta risk eşiğinin {_n(100 * (t_med - final))} puan altında."
    return {"ozellik_modeli": round(100 * feat, 1), "dil_modeli": None if llm is None else round(100 * llm, 1),
            "sonuc": round(100 * final, 1), "esik_orta": round(100 * t_med, 1), "esik_yuksek": round(100 * t_high, 1),
            "yontem": how, "esige_uzaklik": gap,
            "uyusmazlik": llm is not None and abs(feat - llm) > 0.4}
