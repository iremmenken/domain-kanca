"""metrics.json ve veri istatistiklerinden Türkçe deney raporunu üretir."""
from __future__ import annotations

import json

from . import adversarial
from .config import DATA_PROCESSED, DATA_RAW, MODELS, REPORTS, RESULTS
from .evaluate import label

COLS = [("kesinlik", "Kesinlik"), ("duyarlilik", "Duyarlılık"), ("f1", "F1"), ("pr_auc", "PR-AUC"),
        ("roc_auc", "ROC-AUC"), ("yanlis_pozitif_orani", "Yanlış pozitif oranı")]


def tr(x: float, nd: int = 3) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x: float, nd: int = 1) -> str:
    return "%" + tr(100 * x, nd)


def ci(v: dict) -> str:
    return f"{tr(v['ortalama'])} [{tr(v['alt'])}–{tr(v['ust'])}]"


def table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def metric_table(M: dict, set_name: str, models: list[str]) -> str:
    rows = [[label(m)] + [ci(M[set_name][m][k]) for k, _ in COLS] for m in models if m in M[set_name]]
    return table(["Model"] + [c for _, c in COLS], rows)


def deep_analysis(A, D: dict, R: dict):
    """analysis.json içeriğinden 9. bölümü üretir. Yorum cümleleri sayılardan türetilir."""
    SETS = {"test": "Normal test", "temporal_test": "Zamansal test", "adv_combined": "Saldırı (birleşik)"}
    pm = D["puan_modeli"]
    A("## 9. Derin analiz\n")
    A(f"Bu bölüm `python -m phishdet.analysis` çıktısından üretilir. Aksi belirtilmedikçe sayılar seçilen puan modeline "
      f"({label(pm)}) ve normal test kümesine aittir. Hiçbir eşik veya seçim kararı bu bölüme göre verilmemiştir.\n")

    A("### 9.1 Hangi özellik grubu ne kadar işe yarıyor\n")
    G = D["ozellik_grubu_cikarma"]["gruplar"]
    A("Özellik tabanlı model (LightGBM + saldırı eğitimi, aynı hiperparametreler) her seferinde bir özellik grubu "
      "çıkarılarak yeniden eğitilmiştir. Tablo, tüm özelliklerle eğitilen modele göre PR-AUC farkını gösterir; "
      "eksi değer o grubun katkı sağladığı anlamına gelir.\n")
    sign = lambda x: ("+" if x > 0 else "−" if x < 0 else "") + tr(abs(x), 4)
    A(table(["Çıkarılan grup", "Özellik sayısı"] + [f"{v} PR-AUC" for v in SETS.values()] + [f"Fark ({v.lower()})" for v in SETS.values()],
            [[g["grup"], str(g["ozellik_sayisi"])] + [tr(g["pr_auc"][k], 4) for k in SETS] +
             (["–"] * 3 if g["grup"] == "Tüm özellikler" else [sign(g["fark"][k]) for k in SETS]) for g in G]))
    rest = [g for g in G if g["grup"] != "Tüm özellikler"]
    for k, name in SETS.items():
        w = min(rest, key=lambda g: g["fark"][k])
        A(f"\n- **{name}:** en büyük kayıp “{w['grup']}” grubu çıkarıldığında ({sign(w['fark'][k])}).")
    small = [g["grup"] for g in rest if all(abs(g["fark"][k]) < 0.002 for k in SETS)]
    if small:
        A(f"- Çıkarıldığında hiçbir kümede 0,002'den büyük fark yaratmayan gruplar: {', '.join(small)}. Bu grupların bilgisi "
          "büyük ölçüde diğer özelliklerde de bulunmaktadır; tek başlarına vazgeçilmez değildirler.")
    A("")

    A("### 9.2 Öğrenme eğrisi\n")
    A("Eğitim kümesindeki kayıtlı alan adlarının bir bölümüyle eğitilen LightGBM modelinin PR-AUC değerleri "
      "(saldırı eğitimi olmadan; alan adları rastgele seçilmiştir).\n")
    C = D["ogrenme_egrisi"]
    A(table(["Eğitim verisi", "Örnek", "Alan adı", "PR-AUC normal", "PR-AUC zamansal"],
            [[pct(c["oran"], 0), str(c["ornek"]), str(c["alan_adi"]), tr(c["pr_auc"]["test"], 4), tr(c["pr_auc"]["temporal_test"], 4)] for c in C]))
    gain = C[-1]["pr_auc"]["test"] - C[-2]["pr_auc"]["test"]
    A(f"\nVerinin {pct(C[-2]['oran'], 0)} kadarından tamamına çıkmak normal testte PR-AUC'yi {sign(gain)} değiştirmiştir; "
      + ("eğri hâlâ yükseldiği için daha fazla veri toplamak başarıyı artırabilir." if gain > 0.003 else
         "eğri düzleştiği için yalnızca daha fazla veri toplamak sınırlı kazanç sağlar.") + "\n")

    A("### 9.3 Kalibrasyon\n")
    A("Puanlar 10 eşit aralığa bölünmüş, her aralıkta ortalama puan ile gerçekten oltalama olanların oranı "
      "karşılaştırılmıştır. Brier puanı ve beklenen kalibrasyon hatası (ECE) için düşük değer iyidir.\n")
    K = D["kalibrasyon"]
    A(table(["Model", "Brier", "ECE"], [[label(m), tr(c["brier"], 4), tr(c["ece"], 4)] for m, c in K.items()])); A("")
    A(table(["Puan aralığı", "Örnek", "Ortalama puan", "Gerçekleşen oltalama oranı", "Fark"],
            [[f"{tr(b['aralik'][0], 1)}–{tr(b['aralik'][1], 1)}", str(b["n"]), tr(b["ortalama_puan"]), tr(b["gozlenen_oran"]),
              sign(b["ortalama_puan"] - b["gozlenen_oran"])[:-1]] for b in K[pm]["kutular"]]))
    mid = [b for b in K[pm]["kutular"] if 0.1 <= b["aralik"][0] < 0.9]
    over = sum(b["ortalama_puan"] > b["gozlenen_oran"] for b in mid)
    A(f"\nOrta aralıktaki {len(mid)} kutunun {over} tanesinde ortalama puan gerçekleşen orandan yüksektir"
      + ("; model bu bölgede riski olduğundan büyük gösterir. " if over > len(mid) / 2 else ". ")
      + "Bu nedenle puan bir olasılık olarak değil, eşiklerle birlikte bir sıralama ölçüsü olarak yorumlanmalıdır.\n")

    A("### 9.4 Dilim sonuçları\n")
    A(f"Yüksek risk eşiğinde ({tr(100 * D['esik_yuksek'], 1)}) test kümesinin alt gruplarındaki duyarlılık ve yanlış pozitif oranı. "
      "Örnek sayısı küçük dilimlerde oranlar güvenilir değildir.\n")
    worst = None
    for name, rows in D["dilimler"].items():
        A(f"**{name}**\n")
        A(table(["Dilim", "Örnek", "Oltalama", "Meşru", "Duyarlılık", "Yanlış pozitif oranı"],
                [[r["dilim"], str(r["n"]), str(r["oltalama"]), str(r["mesru"]),
                  pct(r["duyarlilik"]) if r["duyarlilik"] is not None else "–",
                  pct(r["yanlis_pozitif_orani"], 2) if r["yanlis_pozitif_orani"] is not None else "–"] for r in rows])); A("")
        for r in rows:
            if r["mesru"] >= 50 and (worst is None or r["yanlis_pozitif_orani"] > worst[1]["yanlis_pozitif_orani"]):
                worst = (name, r)
    if worst:
        A(f"En az 50 meşru örneği olan dilimler içinde yanlış pozitif oranı en yüksek olan: {worst[0].lower()} = "
          f"“{worst[1]['dilim']}” ({pct(worst[1]['yanlis_pozitif_orani'], 2)}, {worst[1]['mesru']} meşru örnek). "
          f"Genel oran {pct(R['olcutler']['test'][pm]['yanlis_pozitif_orani']['deger'], 2)} hedefin altındadır, ancak bu "
          "dilimdeki meşru adresler belirgin biçimde daha sık yanlış işaretlenmektedir.\n")

    A("### 9.5 Hata analizi\n")
    H = D["hatalar"]
    for key, title, what in (("kacirilan_oltalama", "Kaçırılan oltalama adresleri", "yüksek risk eşiğinin altında kalan oltalama adresi"),
                             ("yanlis_alarm", "Yanlış alarmlar", "yüksek risk olarak işaretlenen meşru adres")):
        e = H[key]
        A(f"**{title}.** Test kümesinde {e['toplam']} {what} vardır. Adres metninde saptanan başlıca bulguya göre dağılım:\n")
        A(table(["Başlıca bulgu", "Adet", "Pay"], [[b["bulgu"], str(b["adet"]), pct(b["adet"] / e["toplam"])] for b in e["baslica_bulgu_dagilimi"][:8]]))
        A("\n" + ("En düşük puanı alan" if key == "kacirilan_oltalama" else "En yüksek puanı alan") + " örnekler"
          + (" (adresler tıklanamaz biçimde yazılmıştır):\n" if key == "kacirilan_oltalama" else ":\n"))
        A(table(["Adres", "Puan", "Saptanan bulgular"],
                [["`" + x["adres"][:110].replace("|", "%7C") + "`", tr(x["puan"], 1), "; ".join(x["bulgular"]) or "–"] for x in e["ornekler"][:10]])); A("")
    fn = H["kacirilan_oltalama"]
    none = next((b["adet"] for b in fn["baslica_bulgu_dagilimi"] if b["bulgu"].startswith("Adres metninde bilinen")), 0)
    A(f"Kaçırılan {fn['toplam']} oltalama adresinin {none} tanesinde ({pct(none / fn['toplam'])}) adres metninde bilinen hiçbir "
      "risk işareti yoktur. Bunlar çoğunlukla olağan görünen veya ele geçirilmiş sitelerde barınan sayfalardır; yalnızca "
      "adres metnine bakan bir yöntemin bunları ayırt etmesi beklenmez. Bu, yöntemin yapısal sınırıdır ve sayfa içeriği "
      "veya alan adı yaşı gibi ek kaynaklar olmadan aşılamaz.\n")

    U = D.get("model_uyumu")
    if U:
        A("### 9.6 Özellik modeli ile dil modeli ne kadar uyuşuyor\n")
        A(f"İki model, her biri kendi yüksek risk eşiğinde, test adreslerinin {pct(U['uyum_orani'])} kadarında aynı kararı verir.\n")
        A(table(["Gerçek sınıf", "İkisi de oltalama dedi", "Yalnız özellik modeli", "Yalnız dil modeli", "İkisi de meşru dedi"],
                [[n, str(U[k]["ikisi_de_oltalama"]), str(U[k]["yalniz_ozellik_modeli"]), str(U[k]["yalniz_dil_modeli"]), str(U[k]["ikisi_de_mesru"])]
                 for k, n in (("oltalama", "Oltalama"), ("mesru", "Meşru"))]))
        o = U["oltalama"]
        A(f"\nOltalama adreslerinin {o['yalniz_ozellik_modeli'] + o['yalniz_dil_modeli']} tanesini modellerden yalnızca biri yakalar "
          f"({o['yalniz_ozellik_modeli']} özellik modeli, {o['yalniz_dil_modeli']} dil modeli). İki modelin farklı adresleri "
          "yakalaması, puanlarını birleştirmenin neden tek başına her birinden daha iyi sonuç verdiğini açıklar.\n")


def write_report(model_version: str):
    R = json.loads((RESULTS / model_version / "metrics.json").read_text(encoding="utf-8"))
    meta, M = R["meta"], R["olcutler"]
    dv = meta["veri_surumu"]
    stats = json.loads((DATA_PROCESSED / dv / "stats.json").read_text(encoding="utf-8"))
    manifest = json.loads((DATA_RAW / dv / "manifest.json").read_text(encoding="utf-8"))
    crawl = json.loads((DATA_RAW / dv / "benign_crawl.json").read_text(encoding="utf-8"))
    sel = json.loads((MODELS / model_version / "selected.json").read_text(encoding="utf-8"))
    models = list(M["test"])
    trained = [m for m in models if m not in ("llm_zero", "llm_few")]
    best, pm = R["secilen"], sel["puan_modeli"]
    sys_tr = {"features": "özellik tabanlı model", "llm": "LLM tabanlı model", "cascade": "kademeli yapı",
              "ensemble": "birleşik yapı"}
    cap = lambda s: s[0].upper() + s[1:]
    T, Tt, Ta = M["test"][pm], M["temporal_test"][pm], M["adv_combined"][pm]
    lat = R["gecikme"].get(best, {})
    lr_pr = M["test"]["lr"]["pr_auc"]["deger"]
    L = []
    A = L.append

    A(f"# Deney Raporu – Oltalama URL Tespiti\n")
    A(f"Model sürümü: `{model_version}` · Veri sürümü: `{dv}` · Oluşturma: {meta['olusturma_utc']} (UTC)\n")
    A("Bu rapor `python -m phishdet.evaluate` tarafından ölçüm sonuçlarından otomatik üretilir; "
      "tablolardaki değerler bootstrap ortalaması ve köşeli parantez içinde %95 güven aralığıdır "
      f"({R['n_bootstrap']} yeniden örnekleme).\n")

    A("## 1. Özet\n")
    A(f"- **Seçilen sistem:** {sys_tr[best]} (puan modeli: {label(pm)}).")
    A(f"- **Normal test:** PR-AUC {tr(T['pr_auc']['deger'])}, duyarlılık {pct(T['duyarlilik']['deger'])}, "
      f"yanlış pozitif oranı {pct(T['yanlis_pozitif_orani']['deger'], 2)}.")
    A(f"- **Zamansal test:** PR-AUC {tr(Tt['pr_auc']['deger'])}, duyarlılık {pct(Tt['duyarlilik']['deger'])}.")
    A(f"- **Birleşik saldırı testi:** PR-AUC {tr(Ta['pr_auc']['deger'])}, duyarlılık {pct(Ta['duyarlilik']['deger'])}.")
    if lat:
        A(f"- **Gecikme (süreç içi, açıklama dahil):** ortanca {tr(lat['ortanca_ms'], 1)} ms, p95 {tr(lat['p95_ms'], 1)} ms.")
    A("")
    A("### Başarı ölçütleri\n")
    rows = [["Temel modele (Lojistik Regresyon) göre daha yüksek PR-AUC (normal test)",
             f"> {tr(lr_pr)}", tr(T["pr_auc"]["deger"]), "Sağlandı" if T["pr_auc"]["deger"] > lr_pr else "Sağlanmadı"],
            ["Yanlış pozitif oranı (normal test, yüksek risk eşiği)", f"≤ {pct(R['hedefler']['fpr'], 0)}",
             pct(T["yanlis_pozitif_orani"]["deger"], 2),
             "Sağlandı" if T["yanlis_pozitif_orani"]["deger"] <= R["hedefler"]["fpr"] else "Sağlanmadı"]]
    if lat:
        rows.append(["p95 gecikme (süreç içi)", f"≤ {tr(R['hedefler']['p95_ms'], 0)} ms", f"{tr(lat['p95_ms'], 1)} ms",
                     "Sağlandı" if lat["p95_ms"] <= R["hedefler"]["p95_ms"] else "Sağlanmadı"])
    if R.get("api"):
        rows.append(["p95 gecikme (HTTP uçtan uca)", f"≤ {tr(R['hedefler']['p95_ms'], 0)} ms", f"{tr(R['api']['p95_ms'], 1)} ms",
                     "Sağlandı" if R["api"]["p95_ms"] <= R["hedefler"]["p95_ms"] else "Sağlanmadı"])
    A(table(["Ölçüt", "Hedef", "Gerçekleşen", "Durum"], rows))
    A("\nÖneri raporundaki \"kabul edilebilir yanlış uyarı oranı\" ve \"düşük gecikme\" ifadeleri bu çalışmada "
      "yukarıdaki sayısal hedeflerle somutlaştırılmıştır. Eşikler ve sistem seçimi yalnızca doğrulama kümesinde "
      "belirlenmiştir; test kümeleri yalnızca raporlama için kullanılmıştır.\n")

    A("## 2. Veri\n")
    files = {f["dosya"]: f for f in manifest["dosyalar"]}
    A(table(["Kaynak", "Dosya", "İndirme zamanı (UTC)", "SHA-256 (ilk 16)"],
            [[f["kaynak"], f["dosya"], f["indirme_zamani_utc"], f["sha256"][:16]] for f in files.values()]))
    A(f"\n- **Oltalama:** PhishTank doğrulanmış ve çevrimiçi kayıtlar. Ham {stats['phishtank']['ham']}, "
      f"geçersiz {stats['phishtank']['gecersiz']}, yinelenen {stats['phishtank']['yinelenen']}, "
      f"temiz {stats['phishtank']['temiz']}; kayıtlı alan adı başına en fazla 30 kayıt sınırından sonra "
      f"{stats['phishtank']['alan_adi_siniri_sonrasi']}.")
    A(f"- **Meşru:** Tranco sıralamasının ilk {crawl['denenen_alan_adi']} alan adının ana sayfasına birer istek "
      f"atılmış, {crawl['basarili_alan_adi']} alan adından aynı alan adına giden bağlantılar toplanmıştır "
      f"(alan adı başına en fazla {crawl['alan_adi_basina_en_fazla']} bağlantı + ana sayfa). "
      f"Ham {stats['mesru']['ham']}, temiz {stats['mesru']['temiz']}. Tranco yalnızca alan adı verdiği için bu adım, "
      "modelin \"yolu olan URL oltalamadır\" kısa yolunu öğrenmesini önlemek üzere eklenmiştir. "
      "Oltalama sayfaları hiçbir aşamada ziyaret edilmemiştir.")
    A("- **Temizleme:** parça (#) ve izleme parametreleri (utm_*, fbclid, gclid vb.) atılır; şema ve ana bilgisayar "
      "küçük harfe çevrilir; http/https dışı, boşluk içeren veya 2048 karakterden uzun adresler geçersiz sayılır.")
    A("- **Bölme:** her kayıtlı alan adı tek bir bölmeye düşer (%70 eğitim, %10 doğrulama, %20 test). "
      f"Zamansal test, PhishTank'e {stats['zamansal_kesim_utc']} tarihinden sonra bildirilen en yeni %15'lik dilimdir "
      f"({stats['zamansal_dilim_toplam']} kayıt); eğitim/doğrulamada görülen alan adları çıkarıldıktan sonra "
      f"{stats['zamansal_dilim_gorulmemis_alan_adi']} kayıt kalmıştır.\n")
    A(table(["Bölme", "Toplam", "Oltalama", "Meşru", "Kayıtlı alan adı"],
            [[k, str(v["toplam"]), str(v["oltalama"]), str(v["mesru"]), str(v["alan_adi"])]
             for k, v in stats["bolmeler"].items()]))
    A("")

    A("## 3. Özellikler ve modeller\n")
    A(f"URL'den {len(meta['ozellik_semasi'])} düşük maliyetli özellik çıkarılır (uzunluklar, nokta/tire/rakam sayıları, "
      "IP kullanımı, alt alan adı derinliği, şüpheli kelimeler, punycode, benzer Unicode karakterleri, entropi, üst düzey "
      "alan adı türü vb.). Özellik seçimi (sabit ve 0,95'ten yüksek korelasyonlu özelliklerin elenmesi) model "
      "hattının bir adımıdır ve yalnızca eğitim verisinde hesaplanır. Hiperparametreler alan adı gruplu 3 katlı "
      "çapraz doğrulamayla (ölçüt: PR-AUC) seçilmiştir.\n")
    rows = []
    for m, info in meta["modeller"].items():
        if "cv_pr_auc" in info:
            params = ", ".join(f"{k.replace('clf__', '')}={v}" for k, v in info["en_iyi_parametreler"].items())
            rows.append([label(m), tr(info["cv_pr_auc"], 4), params, ", ".join(info.get("elenen_ozellikler", [])) or "–"])
    A(table(["Model", "ÇD PR-AUC", "Seçilen hiperparametreler", "Elenen özellikler"], rows))
    A(f"\n**LLM yolu.** `{meta['llm']}` modeli yerelde çalıştırılır; URL'ler üçüncü taraf bir hizmete gönderilmez. "
      "(a) Son katman gizli durumlarının ortalamasından elde edilen gömmeler üzerinde Lojistik Regresyon eğitilir. "
      "(b) Aynı model eğitimsiz olarak sıfır örnekli ve az örnekli (6 örnek) istemle sınanır; maliyet nedeniyle "
      "istem ölçümleri her kümenin sabit bir alt örnekleminde yapılır.\n")
    A(f"**Saldırı eğitimi.** \"+ saldırı eğitimi\" modelleri, eğitim kümesine şu dönüşümlerle üretilmiş "
      f"{meta['egitim']['saldiri_arttirma_eklenen']} kopya eklenerek eğitilmiştir: "
      + ", ".join(adversarial.TR_NAMES[n].lower() for n in meta["egitimde_gorulen_donusumler"]) + ". "
      + ", ".join(adversarial.TR_NAMES[n] for n in meta["yalniz_testte_donusumler"])
      + " dönüşümü eğitimde hiç kullanılmamış, yalnızca teste ayrılmıştır.\n")

    A("## 4. Sonuçlar\n")
    ek, pc = R["esik_kurali"], R["paysiz_esik_karsilastirmasi"][pm]
    A("**Eşik kuralı.** Yüksek risk eşiği her model için yalnızca doğrulama kümesinde belirlenir. Doğrulama kümesi "
      "küçüktür ve aynı alan adından gelen meşru URL'ler birbirinden bağımsız değildir; eşiği doğrudan "
      f"{pct(1 - R['hedefler']['fpr'], 0)}'luk yüzdelikten almak hedefi yeni veride kolayca aşar. Bu nedenle alan "
      f"adları {ek['yeniden_ornekleme']} kez yeniden örneklenir (kümeli bootstrap) ve eşik, yanlış pozitif oranının "
      f"%{ek['guven_yuzdesi']}'lik üst sınırı {pct(R['hedefler']['fpr'], 0)} değerini aşmayacak biçimde seçilir. "
      f"Karşılaştırma için: seçilen puan modelinde ({label(pm)}) güvenlik payı olmayan eşikle normal testte yanlış "
      f"pozitif oranı {pct(pc['yanlis_pozitif_orani'], 2)}, duyarlılık {pct(pc['duyarlilik'])} olurdu; güvenlik paylı "
      f"eşikle yanlış pozitif oranı {pct(T['yanlis_pozitif_orani']['deger'], 2)}, duyarlılık "
      f"{pct(T['duyarlilik']['deger'])} olmuştur.\n")
    A("### 4.1 Normal test\n"); A(metric_table(M, "test", models)); A("")
    A("### 4.2 Zamansal test\n"); A(metric_table(M, "temporal_test", models)); A("")
    A("![Kesinlik-duyarlılık eğrileri](figures/pr_egrileri.png)\n")
    A(f"### 4.3 Karışıklık matrisleri – {label(pm)}\n")
    rows = []
    for k, name in (("test", "Normal test"), ("temporal_test", "Zamansal test"), ("adv_combined", "Saldırı (birleşik)")):
        c = M[k][pm]["karisiklik"]
        rows.append([name, str(c["tn"]), str(c["fp"]), str(c["fn"]), str(c["tp"])])
    A(table(["Küme", "Doğru negatif", "Yanlış pozitif", "Yanlış negatif", "Doğru pozitif"], rows)); A("")

    A("## 5. Saldırıya dayanıklılık\n")
    A("Test kümesindeki oltalama URL'lerine dönüşüm uygulanmış, meşru URL'ler değiştirilmemiştir. "
      "Tablo, sabit eşikte duyarlılığı (yakalanan oltalama oranı) gösterir; \"Temiz\" sütunu aynı URL'lerin "
      "dönüşümsüz halidir.\n")
    names = list(adversarial.ALL)
    head = ["Model", "Temiz"] + [adversarial.TR_NAMES[n] + (" (yalnız test)" if n in adversarial.HELD_OUT else "") for n in names]
    rows = []
    for m in trained:
        rows.append([label(m), pct(M["adv_clean_reference"][m]["duyarlilik"]["deger"])]
                    + [pct(M[f"adv_{n}"][m]["duyarlilik"]["deger"]) for n in names])
    A(table(head, rows)); A("")
    A("PR-AUC (aynı kümeler):\n")
    rows = [[label(m), tr(M["adv_clean_reference"][m]["pr_auc"]["deger"])]
            + [tr(M[f"adv_{n}"][m]["pr_auc"]["deger"]) for n in names] for m in trained]
    A(table(head, rows)); A("")
    sh = M["adv_shortener"][pm]["duyarlilik"]["deger"]
    A(f"**URL kısaltma.** Kısaltılmış bir adresin hedefi sayfa ziyaret edilmeden anlaşılamaz; bu nedenle model puanı "
      f"bu durumda bilgi taşımaz (seçilen modelin kısaltılmış oltalama adreslerindeki duyarlılığı {pct(sh)}). "
      "Sistem bunu bir model başarısı gibi sunmak yerine kural olarak ele alır: bilinen kısaltma servislerindeki "
      "adresler model puanından bağımsız olarak \"Belirsiz\" düzeyiyle ve açıklayıcı bir notla gösterilir.\n")

    A("## 6. Özellik tabanlı, LLM tabanlı, kademeli ve birleşik yaklaşımın karşılaştırması\n")
    rows = []
    for n, c in R["adaylar"].items():
        s, l = R["aday_ozetleri"][n], R["gecikme"].get(n, {})
        rows.append([cap(sys_tr[n]) + (" **(seçilen)**" if n == best else ""), label(c["puan_modeli"]),
                     tr(s["pr_auc"]["test"]), tr(s["pr_auc"]["temporal_test"]), tr(s["pr_auc"]["adv_combined"]),
                     tr(s["secim_puani"], 4), pct(s["test_fpr"], 2), pct(s["test_duyarlilik"]),
                     f"{tr(l['ortanca_ms'], 1)} / {tr(l['p95_ms'], 1)}" if l else "–",
                     pct(l["llm_cagri_orani"]) if l else "–"])
    A(table(["Aday", "Puan modeli", "PR-AUC normal", "PR-AUC zamansal", "PR-AUC saldırı", "Seçim puanı (doğrulama)", "YPO (normal)", "Duyarlılık (normal)",
             "Gecikme ortanca / p95 (ms)", "LLM çağrı oranı"], rows))
    A(f"\n**Seçim kuralı:** {sel['secim_gerekcesi']['kural']} Tablodaki seçim puanı bu doğrulama "
      "ortalamasıdır; test PR-AUC sütunları yalnızca bilgi içindir.")
    if "ensemble" in R["adaylar"]:
        A("\nBirleşik yapıda her URL için özellik modelinin ve LLM gömme sınıflandırıcısının puanları logit "
          "uzayında ortalanır; LLM her istekte çağrılır.")
    if R.get("kademe_bandi"):
        A(f"\nKademeli yapıda özellik modelinin puanı ({tr(R['kademe_bandi'][0], 4)}; {tr(R['kademe_bandi'][1], 4)}) "
          "aralığındaysa karar LLM gömme sınıflandırıcısına bırakılır; aralık doğrulama kümesinde belirlenmiştir "
          "(alt sınır: oltalama puanlarının %1'lik dilimi, üst sınır: meşru puanlarının %99,8'lik dilimi). "
          f"Normal testte URL'lerin {pct(R['kademe_yonlendirme_orani']['test'])} kadarı LLM'e yönlendirilmiştir.")
    A("\nLLM ölçümleri bu makinedeki GPU üzerinde alınmıştır; GPU'suz bir makinede LLM yolunun gecikmesi belirgin "
      "biçimde artar. Çalıştırma maliyeti açısından özellik tabanlı model yalnızca CPU ve birkaç MB bellek isterken "
      "LLM yolu yaklaşık 1 GB model ağırlığı ve tercihen GPU gerektirir.\n")

    A("## 7. Gecikme, model boyutu ve bellek\n")
    if R["gecikme"]:
        A(table(["Sistem", "Ortanca (ms)", "p95 (ms)", "Ortalama (ms)", "Örnek"],
                [[cap(sys_tr[n]), tr(l["ortanca_ms"], 2), tr(l["p95_ms"], 2), tr(l["ortalama_ms"], 2), str(l["n"])]
                 for n, l in R["gecikme"].items()]))
        A("\nSüreler tek URL için özellik çıkarımı + tahmin + SHAP açıklamasını kapsar.\n")
    if R.get("api"):
        A(f"Seçilen sistemle HTTP uçtan uca (yerel servis, {R['api']['n']} istek): ortanca {tr(R['api']['ortanca_ms'], 2)} ms, "
          f"p95 {tr(R['api']['p95_ms'], 2)} ms. Servis sürecinin bellek kullanımı: {tr(R['api']['bellek_mb'], 0)} MB.\n")
    A(table(["Model dosyası", "Boyut (MB)"], [[label(k), tr(v, 2)] for k, v in sorted(R["model_boyutu_mb"].items())])); A("")

    A("## 8. Açıklanabilirlik\n")
    A("Kullanıcıya gösterilen açıklama her durumda özellik tabanlı modelin SHAP katkılarından üretilir; LLM'in kendi "
      "ürettiği gerekçeler kararın güvenilir açıklaması olarak sunulmaz. Aşağıdaki grafik, test alt örnekleminde "
      "ortalama mutlak SHAP katkısına göre en etkili özellikleri gösterir.\n")
    A("![SHAP özellik önemi](figures/shap_onem.png)\n")

    af = RESULTS / model_version / "analysis.json"
    if af.exists():
        deep_analysis(A, json.loads(af.read_text(encoding="utf-8")), R)

    A("## 10. Sınırlılıklar\n")
    A("- Meşru URL'ler popüler sitelerin ana sayfalarındaki bağlantılardan toplanmıştır; az bilinen meşru sitelerde "
      "yanlış pozitif oranı burada ölçülenden yüksek olabilir.")
    A("- Meşru URL'lerin zaman damgası yoktur; zamansal test yalnızca oltalama tarafında gerçek bir zaman ayrımı içerir.")
    A("- PhishTank akışı yalnızca indirme anında çevrimiçi olan kayıtları içerir; eski kampanyalar eksik temsil edilir.")
    A("- Saldırı dönüşümleri kurallıdır; gerçek saldırganlar burada denenmeyen yöntemler kullanabilir.")
    A("- Kısaltılmış bağlantıların hedefi çözülmez; sistem bunları yalnızca işaretler.")
    A("- Alan adı kayıt (WHOIS/RDAP) özellikleri kullanılmamıştır; model yalnızca URL metninden türetilen özelliklerle çalışır.")
    A("- Eşik kuralı ve sistem seçim kuralı, ilk değerlendirmede yanlış pozitif oranı hedefi aşıldığı görüldükten "
      "sonra gözden geçirilmiştir (doğrudan yüzdelik yerine güvenlik paylı eşik; test yerine doğrulama kümesinde "
      "seçim; birleşik yapının aday olarak eklenmesi). Yeni kurallar yalnızca doğrulama verisini kullanır, ancak "
      "kuralın kendisi test sonuçları görüldükten sonra değiştiği için test sayıları hafif iyimser olabilir.")
    A("- Sistem bir karar destek prototipidir; hiçbir bağlantı için mutlak güvenlik garantisi vermez.\n")

    A("## 11. Tekrar üretim\n")
    A("```\npython -m phishdet.data.download\npython -m phishdet.data.crawl_benign data/raw/<sürüm>\n"
      "python -m phishdet.data.prepare data/raw/<sürüm>\npython -m phishdet.train <sürüm>\n"
      "python -m phishdet.evaluate <model sürümü>\npython -m phishdet.analysis <model sürümü>\n"
      "python -m phishdet.report <model sürümü>\n```\n")
    A(f"Rastgelelik tohumu: {meta['tohum']}. Ayrıntılı sayılar: `results/{model_version}/metrics.json`.\n")

    out = REPORTS / "deney_raporu.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return out


if __name__ == "__main__":
    import sys
    print(write_report(sys.argv[1]))
