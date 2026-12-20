"""README.md dosyasını üretir. Sayılar elle yazılmaz; veri, model ve sonuç dosyalarından okunur.

Kullanım: python scripts/readme_uret.py <model sürümü>
Metin kalıbı scripts/readme_kalip.md dosyasındadır; içindeki {{ad}} yer tutucuları burada doldurulur.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phishdet import adversarial as A, features as F  # noqa: E402
from phishdet.analysis import GROUPS  # noqa: E402
from phishdet.config import LLM_MODEL, MEDIUM_FPR, SEED, TARGET_FPR, TARGET_P95_MS  # noqa: E402
from phishdet.models import TR_MODEL_NAMES  # noqa: E402

SYS = {"features": "Özellik tabanlı model", "llm": "LLM tabanlı model", "cascade": "Kademeli yapı", "ensemble": "Birleşik yapı"}


def tr(x, nd=3):
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x, nd=1):
    return "%" + tr(100 * x, nd)


def n(x):
    return f"{x:,}".replace(",", ".")


def label(m):
    return TR_MODEL_NAMES.get(m.removesuffix("_adv"), m) + (" + saldırı eğitimi" if m.endswith("_adv") else "")


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main(version: str):
    R = json.loads((ROOT / "results" / version / "metrics.json").read_text(encoding="utf-8"))
    D = json.loads((ROOT / "results" / version / "analysis.json").read_text(encoding="utf-8"))
    meta = json.loads((ROOT / "models" / version / "meta.json").read_text(encoding="utf-8"))
    data_v = meta["veri_surumu"]
    st = json.loads((ROOT / "data" / "processed" / data_v / "stats.json").read_text(encoding="utf-8"))
    mf = json.loads((ROOT / "data" / "raw" / data_v / "manifest.json").read_text(encoding="utf-8"))
    crawl = json.loads((ROOT / "data" / "raw" / data_v / "benign_crawl.json").read_text(encoding="utf-8"))
    crawl_tr_p = ROOT / "data" / "raw" / data_v / "benign_crawl_tr.json"
    crawl_tr = json.loads(crawl_tr_p.read_text(encoding="utf-8")) if crawl_tr_p.exists() else None
    has_tr = "usom" in st
    fq = T_ = None
    shap = json.loads((ROOT / "results" / version / "shap_importance.json").read_text(encoding="utf-8"))
    M, sel = R["olcutler"], R["secilen"]
    pm = R["adaylar"][sel]["puan_modeli"]
    T, TT, lat = M["test"][pm], M["temporal_test"][pm], R["gecikme"][sel]
    best_feat = R["en_iyi_ozellik_modeli"]
    v = lambda d, k, nd=3: tr(d[k]["deger"], nd)
    ci = lambda d, k: f"{tr(d[k]['ortalama'])} [{tr(d[k]['alt'])}–{tr(d[k]['ust'])}]"
    bold = lambda text, on: f"**{text}**" if on else text
    ok = lambda b: "Sağlandı" if b else "Sağlanmadı"
    fq = T["yanlis_pozitif_orani"]
    fpr_durum = "Sağlandı" if fq["deger"] <= TARGET_FPR else (f"Sınırda (%95 güven aralığı {tr(100 * fq['alt'], 2)}–{tr(100 * fq['ust'], 2)}, hedefi içeriyor)" if fq["alt"] <= TARGET_FPR else "Sağlanmadı")
    cmp_ = D.get("surum_karsilastirma")
    SRCN = {"phishtank": "PhishTank", "usom": "USOM", "tranco_tarama": "Tranco", "tranco_tarama_tr": "Tranco (.tr)"}
    sgn = lambda x: ("+" if x > 0 else "−" if x < 0 else "") + tr(abs(x), 4)
    SPLIT = {"train": "Eğitim", "val": "Doğrulama", "test": "Normal test", "temporal_test": "Zamansal test"}
    USE = {"train": "Model eğitimi, hiperparametre araması", "val": "Eşik belirleme, sistem seçimi", "test": "Yalnızca son ölçüm", "temporal_test": "Yalnızca son ölçüm"}
    lo, hi = R["kademe_bandi"]
    fn, fp = D["hatalar"]["kacirilan_oltalama"], D["hatalar"]["yanlis_alarm"]
    none_fn = next((b["adet"] for b in fn["baslica_bulgu_dagilimi"] if b["bulgu"].startswith("Adres metninde bilinen")), 0)
    U, K, C = D["model_uyumu"], D["kalibrasyon"], D["ogrenme_egrisi"]
    abl = [g for g in D["ozellik_grubu_cikarma"]["gruplar"] if g["grup"] != "Tüm özellikler"]
    worst = min(abl, key=lambda g: g["fark"]["test"])
    rob_models = list(dict.fromkeys(m for m in ("lr", "gb", best_feat, "llm_emb_adv", "cascade", "ensemble") if m in M["test"]))
    plain = R["paysiz_esik_karsilastirmasi"][pm]
    elen = meta["modeller"]["gb"].get("elenen_ozellikler", [])
    cm = T["karisiklik"]
    result_table = lambda key: table(
        ["Model", "Kesinlik", "Duyarlılık", "F1", "PR-AUC", "ROC-AUC", "Yanlış pozitif oranı"],
        [[bold(label(m), m == pm)] + [ci(d, k) for k in ("kesinlik", "duyarlilik", "f1", "pr_auc", "roc_auc", "yanlis_pozitif_orani")] for m, d in M[key].items()])

    V = {
        "surum": version, "veri_surumu": data_v, "tohum": SEED, "llm": LLM_MODEL, "ozellik_sayisi": len(F.FEATURE_NAMES),
        "secilen": SYS[sel], "secilen_kucuk": SYS[sel].lower(), "p95_hedef": f"{TARGET_P95_MS:.0f}",
        "bakis": table(["Soru", "Yanıt"], [
            ["Ne yapıyor?", "Adres metnini inceler; risk puanı, düzey (düşük, orta, yüksek, belirsiz), saptanan işaretler ve öneri verir"],
            ["Seçilen sistem", f"{SYS[sel]}: {label(best_feat)} ile yerel dil modeli puanının logit ortalaması"],
            ["Veri", f"{n(sum(b['toplam'] for b in st['bolmeler'].values()))} adres ({"PhishTank ve USOM" if has_tr else "PhishTank"} oltalama, Tranco meşru), {len(st['bolmeler'])} bölme"],
            ["Normal test", f"PR-AUC {v(T, 'pr_auc')}, duyarlılık {pct(T['duyarlilik']['deger'])}, yanlış pozitif oranı {pct(T['yanlis_pozitif_orani']['deger'], 2)}"],
            ["Zamansal test", f"PR-AUC {v(TT, 'pr_auc')}, duyarlılık {pct(TT['duyarlilik']['deger'])}"],
            ["Saldırı testi (birleşik)", f"PR-AUC {v(M['adv_combined'][pm], 'pr_auc')}, duyarlılık {pct(M['adv_combined'][pm]['duyarlilik']['deger'])}"],
            ["Gecikme", f"ortanca {tr(lat['ortanca_ms'], 1)} ms, p95 {tr(lat['p95_ms'], 1)} ms (süreç içi, açıklama dahil); HTTP uçtan uca p95 {tr(R['api']['p95_ms'], 1)} ms"],
            ["Gizlilik", "Adresler diske veya kayıtlara yazılmaz, üçüncü taraflara gönderilmez; dil modeli yerelde çalışır"],
        ]),
        "hedefler": table(["Başarı ölçütü", "Hedef", "Gerçekleşen", "Durum"], [
            ["Temel modelden (Lojistik Regresyon) yüksek PR-AUC, normal test", "> " + v(M["test"]["lr"], "pr_auc"), v(T, "pr_auc"), ok(T["pr_auc"]["deger"] > M["test"]["lr"]["pr_auc"]["deger"])],
            ["Yanlış pozitif oranı, yüksek risk eşiğinde, normal test", "≤ " + pct(TARGET_FPR, 0), pct(T["yanlis_pozitif_orani"]["deger"], 2), fpr_durum],
            ["p95 gecikme, süreç içi, açıklama dahil", f"≤ {TARGET_P95_MS:.0f} ms", tr(lat["p95_ms"], 1) + " ms", ok(lat["p95_ms"] <= TARGET_P95_MS)],
            ["p95 gecikme, HTTP uçtan uca", f"≤ {TARGET_P95_MS:.0f} ms", tr(R["api"]["p95_ms"], 1) + " ms", ok(R["api"]["p95_ms"] <= TARGET_P95_MS)],
        ]),
        "kaynaklar": table(["Sınıf", "Kaynak", "Dosya", "Boyut", "İndirme zamanı (UTC)", "SHA-256"], [
            ["Oltalama" if ("phishtank" in f["dosya"] or "usom" in f["dosya"]) else "Meşru", f["kaynak"], f"`{f['dosya']}`", n(f["bayt"]) + " bayt", f["indirme_zamani_utc"], f"`{f['sha256'][:16]}…`"] for f in mf["dosyalar"]]),
        "temizleme": table(["Adım", "PhishTank (oltalama)"] + (["USOM (oltalama)"] if has_tr else []) + ["Tranco (meşru)"] + ([".tr siteleri (meşru)"] if has_tr else []), [
            [name, n(st["phishtank"][k]) if k in st["phishtank"] else "–"] + ([n(st["usom"][k]) if k in st["usom"] else "–"] if has_tr else [])
            + [n(st["mesru"][k]) if k in st["mesru"] else "–"] + ([n(st["mesru_tr"][k]) if k in st["mesru_tr"] else "–"] if has_tr else [])
            for name, k in (("Ham kayıt", "ham"), ("Geçersiz adres (atıldı)", "gecersiz"), ("Yinelenen (atıldı)", "yinelenen"), ("Temiz", "temiz"), ("Alan adı başına sınırdan sonra", "alan_adi_siniri_sonrasi"))
        ]),
        "veri_tr": ("" if not has_tr else
            f"- **USOM** (T.C. Siber Güvenlik Başkanlığı zararlı bağlantılar listesi), Türkiye'de bildirilen oltalama adreslerini verir. Listeden yalnızca oltalama türündeki kayıtlar alınmıştır: {n(st['usom']['ham'])} kayıt, "
            f"bunların {n(st['usom']['tur']['domain'])} tanesi yalın alan adı, {n(st['usom']['tur']['url'])} tanesi tam adrestir. {n(st['usom']['phishtank_ile_ortak'])} kayıt PhishTank ile ortaktır.\n"
            + (f"- **Tranco içindeki .tr siteleri**: USOM örneklerinin karşısına Türkiye'deki meşru siteler konmuştur ({n(crawl_tr['denenen_alan_adi'])} alan adı denenmiş, {n(crawl_tr['basarili_alan_adi'])} tanesinden yanıt alınmış, {n(crawl_tr['url_sayisi'])} adres toplanmıştır).\n" if crawl_tr else "")
            + f"\nUSOM kayıtlarının çoğu şema ve yol içermez. Model \"şeması ya da yolu olmayan adres oltalamadır\" kısa yolunu öğrenmesin diye iki önlem alınmıştır: şemasız kayıtlara **iki sınıfta da aynı kuralla**, PhishTank'teki https oranıyla ({pct(st['phishtank_https_orani'], 0)}) şema eklenir; taranan her meşru sitenin yalın alan adı da ayrı bir meşru örnek olarak veriye katılır.\n"),
        "zaman_usom": ("" if not has_tr else f" USOM için kesim anı {st['zamansal_kesim_usom_utc'][:16]} (UTC) olup her kaynağın en yeni %15'lik dilimi ayrı ayrı ayrılmıştır."),
        "kaynak_tablosu": ("" if "kaynaga_gore" not in D else table(["Kaynak", "Sınıf", "Adres", "Yüksek risk", "Orta risk ve üstü"], [
            [k["ad"], "Oltalama" if k["sinif"] == "oltalama" else "Meşru", n(k["n"]), pct(k["yuksek_risk_orani"], 2), pct(k["orta_ustu_orani"], 2)] for k in D["kaynaga_gore"]["test"]])),
        "surum_tablosu": ("" if not cmp_ else table(["Kaynak", "Sınıf", "Adres", "Önceki model: yüksek risk", "Yeni model: yüksek risk", "Yeni model: orta ve üstü"], [
            [SRCN.get(k["kaynak"], k["kaynak"]), "Oltalama" if k["sinif"] == "oltalama" else "Meşru", n(k["n"]), pct(k["onceki"]["yuksek_risk_orani"], 2), pct(k["yeni"]["yuksek_risk_orani"], 2), pct(k["yeni"]["orta_ustu_orani"], 2)] for k in cmp_["kaynaklar"]])),
        "surum_alt": ("" if not cmp_ else " ".join(f"{ {'Türkiye alt kümesi': 'Türkiye alt kümesinde (USOM ve .tr siteleri)', 'Uluslararası alt küme': 'Uluslararası alt kümede (PhishTank ve Tranco)'}.get(name, name)} PR-AUC {tr(a_['onceki_pr_auc'])} değerinden {tr(a_['yeni_pr_auc'])} değerine geçmiştir." for name, a_ in cmp_["alt_kumeler"].items())),
        "onceki_surum": cmp_["onceki_surum"] if cmp_ else "",
        "paket_surumu": version.split("+")[0],
        "bolmeler": table(["Bölme", "Toplam", "Oltalama", "Meşru", "Kayıtlı alan adı", "Kullanımı"],
                          [[SPLIT[k], n(b["toplam"]), n(b["oltalama"]), n(b["mesru"]), n(b["alan_adi"]), USE[k]] for k, b in st["bolmeler"].items()]),
        "crawl_denenen": n(crawl["denenen_alan_adi"]), "crawl_basarili": n(crawl["basarili_alan_adi"]), "crawl_sinir": crawl["alan_adi_basina_en_fazla"], "crawl_url": n(crawl["url_sayisi"]),
        "kk_mesru": n(D["kural_korumasi"]["test"]["mesru"]["toplam"]), "kk_mesru_uyan": n(D["kural_korumasi"]["test"]["mesru"]["kurala_uyan"]),
        "kk_olta": n(D["kural_korumasi"]["test"]["oltalama"]["toplam"]), "kk_olta_uyan": n(D["kural_korumasi"]["test"]["oltalama"]["kurala_uyan"]),
        "kk_zaman_uyan": n(D["kural_korumasi"]["temporal_test"]["oltalama"]["kurala_uyan"]),
        "zaman_kesim": st["zamansal_kesim_utc"][:16], "zaman_toplam": n(st["zamansal_dilim_toplam"]), "zaman_gorulmemis": n(st["zamansal_dilim_gorulmemis_alan_adi"]),
        "ozellikler": "\n\n".join(f"**{g}** ({len(fs)} özellik)\n\n" + table(["Özellik", "Açıklama"], [[f"`{f}`", F.FEATURE_LABELS.get(f, f)] for f in fs]) for g, fs in GROUPS.items()),
        "marka": len(F.BRANDS), "kelime": len(F.SUSPICIOUS_TOKENS), "kotu_tld": len(F.ABUSED_TLDS), "kisaltici": len(A.SHORTENERS),
        "elenen": (" (bu sürümde elenen: " + ", ".join(f"`{e}`" for e in elen) + ")") if elen else "",
        "modeller": table(["Model", "Çapraz doğrulama PR-AUC", "Seçilen hiperparametreler", "Eğitim süresi", "Boyut"], [
            [label(m), tr(meta["modeller"][m]["cv_pr_auc"], 4), ", ".join(f"`{k.replace('clf__', '')}={val}`" for k, val in meta["modeller"][m]["en_iyi_parametreler"].items()),
             tr(meta["modeller"][m]["egitim_sn"], 1) + " sn", tr(R["model_boyutu_mb"][m], 2) + " MB"] for m in ("lr", "rf", "gb")]),
        "arttirma": n(meta["egitim"]["saldiri_arttirma_eklenen"]), "egitim_ornek": n(meta["egitim"]["ornek"]),
        "llm_cv": tr(meta["modeller"]["llm_emb"]["cv_pr_auc"], 4), "sifir": v(M["test"]["llm_zero"], "pr_auc"), "az": v(M["test"]["llm_few"], "pr_auc"),
        "adaylar": table(["Aday", "Nasıl puanlar", "Dil modeli ne zaman çalışır"], [
            [SYS["features"], label(best_feat), "Hiç"],
            [SYS["llm"], label("llm_emb_adv"), "Her istekte"],
            [SYS["cascade"], f"Özellik modelinin puanı {tr(100 * lo, 1)} ile {tr(100 * hi, 1)} arasındaysa (kararsız bölge) dil modeline sorulur", "Ölçümde isteklerin " + pct(R["gecikme"]["cascade"]["llm_cagri_orani"], 0) + " kadarında"],
            [SYS["ensemble"], "İki modelin puanlarının logit ortalaması: sigmoid((logit a + logit b) / 2)", "Her istekte"],
        ]),
        "donusumler": table(["Dönüşüm", "Ne yapar", "Eğitimde"], [
            [A.TR_NAMES["homoglyph"], "Latin harflerini benzer görünen Unicode karakterlerle değiştirir (a yerine Kiril а)", "Görüldü"],
            [A.TR_NAMES["subdomain"], "Adresin başına güven veren alt alan adları ekler", "Görüldü"],
            [A.TR_NAMES["token_stuffing"], "Yola ve sorguya meşru görünen kelimeler ve parametreler ekler", "Görüldü"],
            [A.TR_NAMES["percent_encoding"], "Yoldaki karakterleri %XX biçiminde kodlar", "Görüldü"],
            [A.TR_NAMES["leet"], "Harfleri benzeyen rakamlarla değiştirir (login yerine l0g1n)", "**Görülmedi** (yalnız testte)"],
            [A.TR_NAMES["combined"], "Yukarıdakilerden ikisini art arda uygular", "Bileşenleri görüldü"],
            [A.TR_NAMES["shortener"], "Adresi bir kısaltma hizmetinin arkasına gizler", "Ayrı ele alınır"],
        ]),
        "dayaniklilik": table(["Model", "Temiz"] + [A.TR_NAMES[k] for k in A.ALL], [
            [bold(label(m), m == pm), pct(M["adv_clean_reference"][m]["duyarlilik"]["deger"])] + [pct(M["adv_" + k][m]["duyarlilik"]["deger"]) for k in A.ALL] for m in rob_models]),
        "boot": R["esik_kurali"]["yeniden_ornekleme"], "guven": R["esik_kurali"]["guven_yuzdesi"],
        "esikler": table(["Eşik", "Hedef yanlış pozitif oranı", f"Değer ({SYS[sel].lower()})"], [
            ["Orta risk", "≤ " + pct(MEDIUM_FPR, 0), tr(100 * R["esikler"][pm]["orta"], 1)],
            ["Yüksek risk", "≤ " + pct(TARGET_FPR, 0), tr(100 * R["esikler"][pm]["yuksek"], 1)]]),
        "paysiz_esik": tr(100 * plain["esik"], 1), "paysiz_fpr": pct(plain["yanlis_pozitif_orani"], 2),
        "paysiz_yorum": "hedef aşılırdı" if plain["yanlis_pozitif_orani"] > TARGET_FPR else "hedef yine sağlanırdı",
        "fpr": pct(T["yanlis_pozitif_orani"]["deger"], 2), "secim_kurali": R["secim_kurali"],
        "aday_sonuc": table(["Aday", "Seçim puanı (doğrulama)", "PR-AUC normal", "PR-AUC zamansal", "PR-AUC saldırı", "Duyarlılık", "Yanlış pozitif", "Ortanca / p95 (ms)", "Dil modeli çağrısı"], [
            [bold(SYS[k] + (" (seçilen)" if k == sel else ""), k == sel), tr(s["secim_puani"], 4), tr(s["pr_auc"]["test"]), tr(s["pr_auc"]["temporal_test"]), tr(s["pr_auc"]["adv_combined"]),
             pct(s["test_duyarlilik"]), pct(s["test_fpr"], 2), f"{tr(R['gecikme'][k]['ortanca_ms'], 1)} / {tr(R['gecikme'][k]['p95_ms'], 1)}", pct(R["gecikme"][k]["llm_cagri_orani"], 0)]
            for k, s in R["aday_ozetleri"].items()]),
        "n_boot": R["n_bootstrap"], "sonuc_test": result_table("test"), "sonuc_zamansal": result_table("temporal_test"),
        "karisiklik": table(["", "Tahmin: yüksek risk", "Tahmin: yüksek risk değil"], [
            ["**Gerçek: oltalama**", n(cm["tp"]) + " (doğru alarm)", n(cm["fn"]) + " (kaçırılan)"],
            ["**Gerçek: meşru**", n(cm["fp"]) + " (yanlış alarm)", n(cm["tn"]) + " (doğru)"]]),
        "gecikme_n": lat["n"],
        "gecikme": table(["Sistem", "Ortanca (ms)", "p95 (ms)", "Ortalama (ms)", "Dil modeli çağrı oranı"],
                         [[SYS[k], tr(l["ortanca_ms"], 1), tr(l["p95_ms"], 1), tr(l["ortalama_ms"], 1), pct(l["llm_cagri_orani"], 0)] for k, l in R["gecikme"].items()]),
        "api_ortanca": tr(R["api"]["ortanca_ms"], 1), "api_p95": tr(R["api"]["p95_ms"], 1), "api_bellek": tr(R["api"]["bellek_mb"], 0),
        "fn_toplam": n(fn["toplam"]), "fn_isaretsiz": n(none_fn), "fn_pay": pct(none_fn / fn["toplam"]), "fp_toplam": n(fp["toplam"]),
        "dilimler": table(["Dilim türü", "Dilim", "Meşru örnek", "Duyarlılık", "Yanlış pozitif oranı"], [
            [name, r["dilim"], n(r["mesru"]), pct(r["duyarlilik"]) if r["duyarlilik"] is not None else "–", pct(r["yanlis_pozitif_orani"], 2) if r["yanlis_pozitif_orani"] is not None else "–"]
            for name, rows in D["dilimler"].items() for r in rows]),
        "brier": tr(K[pm]["brier"], 4), "ece": tr(K[pm]["ece"], 4), "lr_brier": tr(K["lr"]["brier"], 4), "lr_ece": tr(K["lr"]["ece"], 4),
        "en_grup": worst["grup"], "en_grup_fark": sgn(worst["fark"]["test"]),
        "cikarma": table(["Çıkarılan grup", "Özellik sayısı", "Fark (normal test)", "Fark (zamansal test)", "Fark (saldırı testi)"],
                         [[g["grup"], g["ozellik_sayisi"], sgn(g["fark"]["test"]), sgn(g["fark"]["temporal_test"]), sgn(g["fark"]["adv_combined"])] for g in abl]),
        "veri_oran": pct(C[-2]["oran"], 0), "veri_kazanc": sgn(C[-1]["pr_auc"]["test"] - C[-2]["pr_auc"]["test"]),
        "ogrenme": table(["Eğitim verisi", "Örnek", "PR-AUC normal", "PR-AUC zamansal"], [[pct(c["oran"], 0), n(c["ornek"]), tr(c["pr_auc"]["test"], 4), tr(c["pr_auc"]["temporal_test"], 4)] for c in C]),
        "uyum": pct(U["uyum_orani"]), "tek_model": n(U["oltalama"]["yalniz_ozellik_modeli"] + U["oltalama"]["yalniz_dil_modeli"]),
        "tek_ozellik": n(U["oltalama"]["yalniz_ozellik_modeli"]), "tek_dil": n(U["oltalama"]["yalniz_dil_modeli"]),
        "shap": table(["Sıra", "Özellik", "Ortalama mutlak katkı"], [[i + 1, F.FEATURE_LABELS.get(k, k) + f" (`{k}`)", tr(val, 3)] for i, (k, val) in enumerate(list(shap.items())[:10])]),
    }
    text = (ROOT / "scripts" / "readme_kalip.md").read_text(encoding="utf-8")
    missing = sorted(set(re.findall(r"\{\{(\w+)\}\}", text)) - set(V))
    if missing:
        raise SystemExit("Kalıpta karşılığı olmayan yer tutucular: " + ", ".join(missing))
    out = re.sub(r"\{\{(\w+)\}\}", lambda m: str(V[m.group(1)]), text)
    (ROOT / "README.md").write_text(out, encoding="utf-8", newline="\n")
    print(ROOT / "README.md", "-", len(out.splitlines()), "satır")


if __name__ == "__main__":
    main(sys.argv[1])
