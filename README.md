---
title: Oltalama URL Tespiti
emoji: 🛡️
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Açıklanabilir ve Saldırıya Dayanıklı Makine Öğrenmesi ile Gerçek Zamanlı Oltalama URL Tespiti

**Bitirme projesi.** Hazırlayan: İrem Menken

Bir bağlantının oltalama (phishing) olup olmadığını **sayfayı hiç açmadan**, yalnızca adres metninden
değerlendiren; 0–100 arası bir risk puanı, bir uyarı düzeyi ve bu kararın **nedenlerini** veren bir karar destek
sistemi. Sistem bir Python paketi, bir REST servisi, bir web paneli ve bir tarayıcı eklentisinden oluşur.

> Bu dosyadaki bütün ölçümler `scripts/readme_uret.py` tarafından veri, model ve sonuç dosyalarından okunarak
> yazılmıştır (model sürümü `1.1.0+veri.2026-12-20`). Metni değiştirmek için `scripts/readme_kalip.md` düzenlenir.

## Bir bakışta

| Soru | Yanıt |
|---|---|
| Ne yapıyor? | Adres metnini inceler; risk puanı, düzey (düşük, orta, yüksek, belirsiz), saptanan işaretler ve öneri verir |
| Seçilen sistem | Birleşik yapı: Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi ile yerel dil modeli puanının logit ortalaması |
| Veri | 101.320 adres (PhishTank ve USOM oltalama, Tranco meşru), 4 bölme |
| Normal test | PR-AUC 0,984, duyarlılık %86,1, yanlış pozitif oranı %1,13 |
| Zamansal test | PR-AUC 0,979, duyarlılık %83,7 |
| Saldırı testi (birleşik) | PR-AUC 0,992, duyarlılık %92,5 |
| Gecikme | ortanca 89,6 ms, p95 116,4 ms (süreç içi, açıklama dahil); HTTP uçtan uca p95 104,0 ms |
| Gizlilik | Adresler diske veya kayıtlara yazılmaz, üçüncü taraflara gönderilmez; dil modeli yerelde çalışır |

## İçindekiler

1. [Problem ve amaç](#1-problem-ve-amaç)
2. [Sistem mimarisi](#2-sistem-mimarisi)
3. [Veri](#3-veri)
4. [Özellik çıkarımı](#4-özellik-çıkarımı)
5. [Modeller](#5-modeller)
6. [Saldırıya dayanıklılık](#6-saldırıya-dayanıklılık)
7. [Eşik belirleme ve sistem seçimi](#7-eşik-belirleme-ve-sistem-seçimi)
8. [Sonuçlar](#8-sonuçlar)
9. [Derin analiz bulguları](#9-derin-analiz-bulguları)
10. [Açıklanabilirlik](#10-açıklanabilirlik)
11. [Kurulum](#11-kurulum)
12. [Çalıştırma](#12-çalıştırma)
13. [Web paneli](#13-web-paneli)
14. [REST API](#14-rest-api)
15. [Tarayıcı eklentisi](#15-tarayıcı-eklentisi)
16. [Gizlilik ve güvenlik](#16-gizlilik-ve-güvenlik)
17. [Canlıya alma](#17-canlıya-alma)
18. [Deneyleri baştan üretme](#18-deneyleri-baştan-üretme)
19. [Testler](#19-testler)
20. [Depo yapısı](#20-depo-yapısı)
21. [Sınırlılıklar](#21-sınırlılıklar)
22. [Gelecek çalışmalar](#22-gelecek-çalışmalar)
23. [Kullanılan kaynaklar ve lisanslar](#23-kullanılan-kaynaklar-ve-lisanslar)

## 1. Problem ve amaç

Oltalama saldırılarında kullanıcı, güvendiği bir kurumu taklit eden bir bağlantıya yönlendirilir ve parola, kart
veya kimlik bilgisi girmesi istenir. Kara listeler yeni açılan adresleri geç yakalar; sayfa içeriğini indirip
inceleyen yöntemler ise yavaştır ve kullanıcıyı zararlı sayfaya istek atmaya zorlar.

Bu projede bağlantı **tıklanmadan önce**, yalnızca adres metnine bakılarak karar verilir. Üç hedef birlikte
gözetilmiştir:

- **Açıklanabilirlik.** Kullanıcıya yalnızca "tehlikeli" denmez; hangi işaretlerin görüldüğü ve hangi
  özelliklerin kararı ne yönde etkilediği gösterilir.
- **Saldırıya dayanıklılık.** Saldırganın adresi tanınmaz kılmak için kullandığı yöntemler (benzer karakter,
  alt alan adı ekleme, kodlama) modele karşı denenir ve model bu yöntemlerle de eğitilir.
- **Gerçek zamanlılık.** Karar, etkileşimli kullanımı bozmayacak sürede verilir.

Öneri raporundaki "kabul edilebilir" ifadeleri ölçülebilir hedeflere çevrilmiştir (`phishdet/config.py`):

| Başarı ölçütü | Hedef | Gerçekleşen | Durum |
|---|---|---|---|
| Temel modelden (Lojistik Regresyon) yüksek PR-AUC, normal test | > 0,947 | 0,984 | Sağlandı |
| Yanlış pozitif oranı, yüksek risk eşiğinde, normal test | ≤ %1 | %1,13 | Sınırda (%95 güven aralığı 0,93–1,34, hedefi içeriyor) |
| p95 gecikme, süreç içi, açıklama dahil | ≤ 200 ms | 116,4 ms | Sağlandı |
| p95 gecikme, HTTP uçtan uca | ≤ 200 ms | 104,0 ms | Sağlandı |

## 2. Sistem mimarisi

```mermaid
flowchart LR
  subgraph VH[Veri hattı]
    PT[PhishTank ve USOM: oltalama adresleri] --> PR[Temizleme ve alan adı gruplu bölme]
    TR[Tranco: meşru alan adları] --> CR[Ana sayfalardan tam adres toplama] --> PR
  end
  PR --> FE[Özellik çıkarımı]
  PR --> EM[Yerel dil modeli gömmeleri]
  FE --> GB[LightGBM + saldırı eğitimi]
  EM --> LR[Lojistik Regresyon + saldırı eğitimi]
  GB --> EN[Birleşik puan: logit ortalaması]
  LR --> EN
  EN --> TH[Eşikler: düşük, orta, yüksek]
  GB --> SH[SHAP özellik katkıları]
  TH --> API[FastAPI servisi]
  SH --> API
  API --> PANEL[Web paneli]
  API --> EXT[Tarayıcı eklentisi]
```

Bir adres denetlenirken izlenen yol:

1. **Temizleme ve ayrıştırma** (`phishdet/urls.py`): adres şema, alt alan adı, kayıtlı alan adı, üst düzey alan
   adı, kapı, yol ve sorgu bölümlerine ayrılır. Kayıtlı alan adı, adresin gerçekte kime ait olduğunu belirler.
2. **Özellik çıkarımı** (`phishdet/features.py`): adres metninden 38 sayısal özellik hesaplanır.
3. **Puanlama** (`phishdet/predictor.py`): özellik modeli ve dil modeli ayrı ayrı puan verir; seçilen sistemde iki
   puanın logit ortalaması alınır.
4. **Düzey**: puan, doğrulama verisinde belirlenmiş iki eşikle karşılaştırılır. Kısaltılmış bağlantılar hedefi
   gizlediği için puandan bağımsız olarak **Belirsiz** gösterilir.
5. **Açıklama** (`phishdet/detail.py`, SHAP): kural tabanlı bulgular, her özelliğin puana katkısı, puanın iki
   modelden nasıl oluştuğu ve düzeye göre öneriler üretilir.

| Bileşen | Konum | Görevi |
|---|---|---|
| Veri hattı | `phishdet/data/` | İndirme, meşru tam adres toplama, temizleme, alan adı gruplu ve zamansal bölme |
| Adres ayrıştırma | `phishdet/urls.py` | Temizleme, bölümlere ayırma, kayıtlı alan adı |
| Özellik çıkarımı | `phishdet/features.py` | 38 sözcüksel ve yapısal özellik |
| Modeller | `phishdet/models.py`, `phishdet/train.py` | Lojistik Regresyon, Rastgele Orman, LightGBM; hiperparametre araması |
| Dil modeli | `phishdet/llm.py` | Yerel gömme çıkarımı, sıfır ve az örnekli istemle sınıflandırma |
| Saldırılar | `phishdet/adversarial.py` | Kaçınma dönüşümleri ve saldırı eğitimi için veri artırma |
| Değerlendirme | `phishdet/evaluate.py` | Ölçütler, güven aralıkları, eşikler, gecikme, sistem seçimi |
| Derin analiz | `phishdet/analysis.py` | Eşik eğrileri, kalibrasyon, dilimler, hata analizi, özellik grubu çıkarma, öğrenme eğrisi |
| Rapor | `phishdet/report.py` | Deney raporunu sonuç dosyalarından üretir |
| Tahmin | `phishdet/predictor.py`, `phishdet/detail.py` | Tek adres için puan, düzey, bulgular, öneriler |
| Servis | `service/app.py`, `service/runtime.py` | FastAPI, sürümlü REST API, istek sınırı, sayaçlar, güvenlik başlıkları |
| Web paneli | `service/panel/` | Yedi sekme, kontrol merkezi, komut paleti; dış kitaplık kullanmaz |
| Tarayıcı eklentisi | `extension/` | Manifest V3 (Chrome, Edge) |
| Testler | `tests/` | pytest |
| Not defterleri | `notebooks/` | Veri ve özellikler, eğitim, değerlendirme |

## 3. Veri

### 3.1 Kaynaklar

| Sınıf | Kaynak | Dosya | Boyut | İndirme zamanı (UTC) | SHA-256 |
|---|---|---|---|---|---|
| Oltalama | http://data.phishtank.com/data/online-valid.csv | `phishtank_online_valid.csv` | 7.982.743 bayt | 2026-12-19T23:02:02+00:00 | `425cfc3e56aa6dae…` |
| Meşru | https://tranco-list.eu/top-1m.csv.zip | `tranco_top1m.csv.zip` | 9.696.843 bayt | 2026-12-19T23:02:12+00:00 | `8ec80efad049f3f3…` |
| Oltalama | https://siberguvenlik.gov.tr/api/address/index?connectiontype=PH | `usom_phishing.csv` | 1.649.800 bayt | 2026-12-20T20:43:21+00:00 | `c49682b58543b9b4…` |

Özetlerin tamamı `data/raw/2026-12-20/manifest.json` dosyasındadır; aynı dosyalar indirilirse özetler eşleşir.

- **PhishTank**, topluluk tarafından doğrulanmış ve bildirim anında çevrimiçi olan oltalama adreslerini verir.
- **Tranco**, en çok ziyaret edilen sitelerin araştırma amaçlı sıralamasıdır ve yalnızca alan adı içerir.
- **USOM** (T.C. Siber Güvenlik Başkanlığı zararlı bağlantılar listesi), Türkiye'de bildirilen oltalama adreslerini verir. Listeden yalnızca oltalama türündeki kayıtlar alınmıştır: 21.187 kayıt, bunların 19.052 tanesi yalın alan adı, 828 tanesi tam adrestir. 7 kayıt PhishTank ile ortaktır.
- **Tranco içindeki .tr siteleri**: USOM örneklerinin karşısına Türkiye'deki meşru siteler konmuştur (2.660 alan adı denenmiş, 2.200 tanesinden yanıt alınmış, 12.220 adres toplanmıştır).

USOM kayıtlarının çoğu şema ve yol içermez. Model "şeması ya da yolu olmayan adres oltalamadır" kısa yolunu öğrenmesin diye iki önlem alınmıştır: şemasız kayıtlara **iki sınıfta da aynı kuralla**, PhishTank'teki https oranıyla (%95) şema eklenir; taranan her meşru sitenin yalın alan adı da ayrı bir meşru örnek olarak veriye katılır.

Meşru sınıfı yalnızca alan adlarından kurmak ciddi bir yanlılık üretir: oltalama örneklerinin hepsinde yol ve
sorgu varken meşru örneklerde hiç olmaz ve model "yolu olan adres oltalamadır" kısa yolunu öğrenir. Bunu
önlemek için `phishdet/data/crawl_benign.py` Tranco'daki sitelerin ana sayfalarına birer istek atar ve aynı
kayıtlı alan adına giden bağlantıları toplar (15.000 alan adı denenmiş, 7.528 tanesinden yanıt
alınmış, alan adı başına en fazla 8 adres olmak üzere 36.771 adres toplanmıştır). Yalnızca meşru siteler ziyaret edilir; **oltalama sayfaları hiçbir
aşamada ziyaret edilmez**.

### 3.2 Temizleme

| Adım | PhishTank (oltalama) | USOM (oltalama) | Tranco (meşru) | .tr siteleri (meşru) |
|---|---|---|---|---|
| Ham kayıt | 41.563 | 21.187 | 44.299 | 14.420 |
| Geçersiz adres (atıldı) | 11 | 0 | 0 | 0 |
| Yinelenen (atıldı) | 173 | 1 | 3.226 | – |
| Temiz | 41.379 | 21.186 | 41.073 | 13.478 |
| Alan adı başına sınırdan sonra | 16.150 | 19.880 | – | – |

Aynı kayıtlı alan adından gelen çok sayıda oltalama adresi (ücretsiz barındırma hizmetleri gibi) veriyi tek bir
alan adının kalıbına boğmasın diye alan adı başına örnek sayısı sınırlandırılmıştır.

### 3.3 Bölmeler

| Bölme | Toplam | Oltalama | Meşru | Kayıtlı alan adı | Kullanımı |
|---|---|---|---|---|---|
| Eğitim | 59.545 | 21.436 | 38.109 | 24.508 | Model eğitimi, hiperparametre araması |
| Doğrulama | 8.522 | 3.111 | 5.411 | 3.514 | Eşik belirleme, sistem seçimi |
| Normal test | 17.087 | 6.078 | 11.009 | 6.986 | Yalnızca son ölçüm |
| Zamansal test | 16.166 | 5.157 | 11.009 | 6.489 | Yalnızca son ölçüm |

- **Sızıntı yok.** Her kayıtlı alan adı tek bir bölmede yer alır; model, testte gördüğü bir alan adını eğitimde
  görmemiştir. Bu yapılmazsa aynı sitenin farklı sayfaları eğitim ve teste dağılır ve başarı olduğundan yüksek ölçülür.
- **Zamansal test.** PhishTank'e 2026-11-28 23:32 (UTC) anından sonra bildirilen 5.405 oltalama
  kaydından, alan adı eğitimde hiç görülmemiş 5.157 tanesi ayrılmıştır. Bu küme, modelin
  kendisinden sonra ortaya çıkan saldırılardaki başarısını ölçer. USOM için kesim anı 2026-12-02 09:10 (UTC) olup her kaynağın en yeni %15'lik dilimi ayrı ayrı ayrılmıştır.
- Rastgelelik gerektiren bütün adımlar sabit tohumla (42) çalışır.

## 4. Özellik çıkarımı

Her adres için 38 özellik hesaplanır. Hiçbiri ağ isteği gerektirmez; WHOIS, DNS veya sayfa içeriği
kullanılmaz. Özellik şeması model ile birlikte sürümlenir (`models/<sürüm>/meta.json`).

**Uzunluk ve sayımlar** (13 özellik)

| Özellik | Açıklama |
|---|---|
| `url_length` | URL uzunluğu |
| `host_length` | Ana bilgisayar adı uzunluğu |
| `path_length` | Yol uzunluğu |
| `query_length` | Sorgu uzunluğu |
| `num_dots` | Nokta sayısı |
| `num_hyphens` | Tire sayısı |
| `num_digits` | Rakam sayısı |
| `digit_ratio` | Rakam oranı |
| `num_special` | Özel karakter sayısı |
| `num_percent` | Yüzde kodlamalı karakter sayısı |
| `num_params` | Sorgu parametresi sayısı |
| `path_depth` | Yol derinliği |
| `longest_token` | En uzun belirteç uzunluğu |

**Alan adı yapısı** (6 özellik)

| Özellik | Açıklama |
|---|---|
| `subdomain_depth` | Alt alan adı derinliği |
| `subdomain_length` | Alt alan adı uzunluğu |
| `domain_length` | Kayıtlı alan adı uzunluğu |
| `domain_digits` | Alan adındaki rakam sayısı |
| `domain_hyphens` | Alan adındaki tire sayısı |
| `has_www` | www öneki |

**Kelime ve marka** (3 özellik)

| Özellik | Açıklama |
|---|---|
| `suspicious_tokens` | Şüpheli kelime sayısı (giriş, doğrulama vb.) |
| `hidden_suspicious_tokens` | Gizlenmiş şüpheli kelime sayısı (kodlama/harf-rakam değişimi) |
| `brand_outside_domain` | Alan adı dışında marka adı kullanımı |

**Karakter oyunları** (4 özellik)

| Özellik | Açıklama |
|---|---|
| `is_punycode` | Punycode (xn--) alan adı |
| `non_ascii_chars` | ASCII dışı karakter sayısı |
| `confusable_chars` | Latin harflerine benzeyen Unicode karakter sayısı |
| `mixed_script` | Aynı etikette karışık alfabe kullanımı |

**Entropi** (2 özellik)

| Özellik | Açıklama |
|---|---|
| `url_entropy` | URL karakter entropisi |
| `host_entropy` | Ana bilgisayar adı karakter entropisi |

**Üst düzey alan adı** (4 özellik)

| Özellik | Açıklama |
|---|---|
| `tld_length` | Üst düzey alan adı uzunluğu |
| `tld_is_legacy` | Yaygın üst düzey alan adı (com, org, net...) |
| `tld_is_country` | Ülke kodlu üst düzey alan adı |
| `tld_is_abused` | Kötüye kullanımı sık görülen üst düzey alan adı |

**Protokol ve adres biçimi** (6 özellik)

| Özellik | Açıklama |
|---|---|
| `has_ip` | Alan adı yerine IP adresi kullanımı |
| `has_port` | Standart dışı port kullanımı |
| `is_https` | HTTPS kullanımı |
| `is_shortener` | URL kısaltma servisi |
| `double_slash_in_path` | Yol içinde çift eğik çizgi |
| `has_at_symbol` | @ işareti kullanımı |

Yardımcı sözlükler: 46 marka adı, 41 şüpheli kelime (login, verify, secure gibi), kötüye kullanımı sık
46 üst düzey alan adı, 6 bağlantı kısaltma hizmeti ve Latin harflerine benzeyen Unicode karakter
tablosu. "Gizlenmiş şüpheli kelime" özelliği, `l0g1n` gibi harf yerine rakam yazılmış kelimeleri çözerek arar;
"marka alan adının dışında" özelliği, marka adının kayıtlı alan adında değil alt alan adında veya yolda geçtiği
durumu yakalar (`paypal.com.ornek.xyz` gibi).

Model hattındaki özellik seçimi, eğitim verisinde hiç değişmeyen sütunları eler.

## 5. Modeller

### 5.1 Özellik tabanlı modeller

| Model | Çapraz doğrulama PR-AUC | Seçilen hiperparametreler | Eğitim süresi | Boyut |
|---|---|---|---|---|
| Lojistik Regresyon | 0,9354 | `C=0.03` | 6,0 sn | 0,00 MB |
| Rastgele Orman | 0,9555 | `n_estimators=200`, `min_samples_leaf=3`, `max_features=sqrt`, `max_depth=None` | 133,2 sn | 20,87 MB |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,9592 | `subsample_freq=1`, `subsample=0.8`, `num_leaves=31`, `n_estimators=900`, `min_child_samples=50`, `learning_rate=0.03`, `colsample_bytree=0.7` | 86,9 sn | 1,25 MB |

- **Lojistik Regresyon** açıklanabilir temel modeldir; diğer her şeyin onu geçmesi beklenir.
- **Rastgele Orman** ve **LightGBM** özellikler arasındaki etkileşimleri öğrenir. Çapraz doğrulamada en iyi sonucu
  LightGBM vermiştir.
- Her modelin bir de **saldırı eğitimi** uygulanmış hali vardır (`_adv`): 59.545 özgün eğitim örneğine,
  eğitimde görülmesine izin verilen dönüşümlerle üretilmiş 25.269 örnek eklenir.

### 5.2 Yerel dil modeli

Dil modeli olarak `Qwen/Qwen2.5-0.5B-Instruct` kullanılır. Model bu bilgisayarda çalışır; adresler hiçbir dış hizmete gönderilmez.
İki ayrı kullanım denenmiştir:

- **Gömme + Lojistik Regresyon.** Adres modele verilir, son katmandaki gizli durumların ortalaması alınarak sabit
  uzunlukta bir vektör elde edilir ve bu vektör üzerinde bir Lojistik Regresyon eğitilir (çapraz doğrulama PR-AUC
  0,9759). Dil modelinin kendisi eğitilmez.
- **İstemle sınıflandırma.** Modele adres gösterilip "oltalama mı" diye sorulur (sıfır örnekli) veya birkaç örnekle
  birlikte sorulur (az örnekli). Bu yol belirgin biçimde başarısız olmuştur (normal test PR-AUC: sıfır örnekli
  0,539, az örnekli 0,474; hesap süresi nedeniyle test kümelerinin birer alt örnekleminde ölçülmüştür).
  Küçük bir dil modeli hazır bilgisiyle oltalama adresini tanıyamıyor; ama iç temsilleri, üzerine basit bir
  sınıflandırıcı eğitildiğinde çok bilgilendirici.

### 5.3 Aday sistemler

| Aday | Nasıl puanlar | Dil modeli ne zaman çalışır |
|---|---|---|
| Özellik tabanlı model | Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | Hiç |
| LLM tabanlı model | LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | Her istekte |
| Kademeli yapı | Özellik modelinin puanı 5,3 ile 95,6 arasındaysa (kararsız bölge) dil modeline sorulur | Ölçümde isteklerin %33 kadarında |
| Birleşik yapı | İki modelin puanlarının logit ortalaması: sigmoid((logit a + logit b) / 2) | Her istekte |

## 6. Saldırıya dayanıklılık

Saldırgan adresi insan gözüne aynı, modele farklı gösterecek biçimde değiştirebilir. `phishdet/adversarial.py`
bu yöntemleri yalnızca **metin üzerinde** uygular; üretilen adresler ziyaret edilmez.

| Dönüşüm | Ne yapar | Eğitimde |
|---|---|---|
| Benzer Unicode karakteri | Latin harflerini benzer görünen Unicode karakterlerle değiştirir (a yerine Kiril а) | Görüldü |
| Gereksiz alt alan adı ekleme | Adresin başına güven veren alt alan adları ekler | Görüldü |
| Belirteç doldurma | Yola ve sorguya meşru görünen kelimeler ve parametreler ekler | Görüldü |
| Yüzde kodlama | Yoldaki karakterleri %XX biçiminde kodlar | Görüldü |
| Harf-rakam değiştirme | Harfleri benzeyen rakamlarla değiştirir (login yerine l0g1n) | **Görülmedi** (yalnız testte) |
| Birleşik (iki dönüşüm) | Yukarıdakilerden ikisini art arda uygular | Bileşenleri görüldü |
| URL kısaltma | Adresi bir kısaltma hizmetinin arkasına gizler | Ayrı ele alınır |

Harf-rakam değiştirme bilerek eğitimin dışında tutulmuştur: modelin **hiç görmediği** bir kaçınma yöntemine karşı
ne yaptığını ölçer. Kısaltma bir kaçınma değil bilgi kaybıdır; hedef adres görünmediği için model puanı ne
olursa olsun sonuç **Belirsiz** gösterilir.

Sabit yüksek risk eşiğinde yakalanan oltalama adresi oranı (duyarlılık). "Temiz" sütunu aynı adreslerin
dönüşüm uygulanmamış halidir:

| Model | Temiz | Benzer Unicode karakteri | Gereksiz alt alan adı ekleme | Belirteç doldurma | Yüzde kodlama | Harf-rakam değiştirme | Birleşik (iki dönüşüm) |
|---|---|---|---|---|---|---|---|
| Lojistik Regresyon | %62,5 | %98,9 | %76,6 | %43,2 | %62,1 | %80,1 | %79,4 |
| Gradyan artırmalı ağaçlar (LightGBM) | %73,1 | %79,2 | %83,9 | %38,0 | %68,0 | %84,4 | %73,1 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | %73,2 | %99,5 | %89,0 | %65,9 | %70,3 | %85,1 | %89,3 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | %75,4 | %95,9 | %80,9 | %51,7 | %68,2 | %95,8 | %80,9 |
| Kademeli (özellik → belirsizse LLM) | %82,3 | %99,4 | %91,3 | %67,1 | %76,5 | %96,6 | %90,7 |
| **Birleşik (özellik + LLM, logit ortalaması)** | %86,1 | %99,5 | %93,0 | %75,4 | %81,3 | %96,8 | %92,5 |

## 7. Eşik belirleme ve sistem seçimi

**Eşikler yalnızca doğrulama kümesinde belirlenir.** Doğrulama kümesi küçük olduğundan, orada tam %1 yanlış
pozitif veren bir eşik testte kolayca %1'in üzerine çıkar. Bu yüzden güvenlik payı bırakılır: doğrulama kümesi
kayıtlı alan adı düzeyinde 500 kez yeniden örneklenir ve yanlış pozitif oranının %95'lik üst sınırı hedefi
aşmayan en küçük eşik seçilir.

| Eşik | Hedef yanlış pozitif oranı | Değer (birleşik yapı) |
|---|---|---|
| Orta risk | ≤ %5 | 49,7 |
| Yüksek risk | ≤ %1 | 81,8 |

Güvenlik payı olmasaydı yüksek risk eşiği 79,5 olur ve testte yanlış pozitif oranı %1,31 çıkardı
(hedef aşılırdı); pay ile %1,13 ölçülmüştür.

**Seçim kuralı:** p95 gecikme sınırını sağlayan adaylar arasında doğrulama kümesinin normal ve birleşik saldırı uygulanmış hallerindeki ortalama PR-AUC'si en yüksek olan; fark 0,002'den küçükse daha basit olan. Test kümeleri seçimde kullanılmaz.

| Aday | Seçim puanı (doğrulama) | PR-AUC normal | PR-AUC zamansal | PR-AUC saldırı | Duyarlılık | Yanlış pozitif | Ortanca / p95 (ms) | Dil modeli çağrısı |
|---|---|---|---|---|---|---|---|---|
| Özellik tabanlı model | 0,9737 | 0,967 | 0,958 | 0,986 | %73,2 | %0,62 | 21,2 / 27,3 | %0 |
| LLM tabanlı model | 0,9792 | 0,975 | 0,968 | 0,982 | %75,5 | %0,96 | 92,3 / 125,7 | %100 |
| Kademeli yapı | 0,9842 | 0,978 | 0,973 | 0,989 | %82,3 | %0,97 | 23,4 / 105,0 | %33 |
| **Birleşik yapı (seçilen)** | 0,9873 | 0,984 | 0,979 | 0,992 | %86,1 | %1,13 | 89,6 / 116,4 | %100 |

## 8. Sonuçlar

Değerler 200 yeniden örneklemenin ortalamasıdır; köşeli parantez içinde %95 güven aralığı verilmiştir.
Kesinlik, duyarlılık, F1 ve yanlış pozitif oranı her modelin kendi yüksek risk eşiğinde ölçülmüştür.

### Normal test

| Model | Kesinlik | Duyarlılık | F1 | PR-AUC | ROC-AUC | Yanlış pozitif oranı |
|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,977 [0,972–0,982] | 0,625 [0,614–0,637] | 0,763 [0,754–0,771] | 0,947 [0,943–0,950] | 0,964 [0,962–0,966] | 0,008 [0,006–0,010] |
| Rastgele Orman | 0,981 [0,976–0,984] | 0,721 [0,710–0,732] | 0,831 [0,823–0,839] | 0,964 [0,961–0,967] | 0,975 [0,973–0,977] | 0,008 [0,007–0,010] |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,986 [0,983–0,990] | 0,731 [0,721–0,743] | 0,840 [0,833–0,847] | 0,968 [0,965–0,970] | 0,977 [0,975–0,979] | 0,006 [0,004–0,007] |
| Lojistik Regresyon + saldırı eğitimi | 0,979 [0,975–0,983] | 0,632 [0,620–0,644] | 0,768 [0,759–0,777] | 0,947 [0,944–0,950] | 0,963 [0,960–0,965] | 0,008 [0,006–0,009] |
| Rastgele Orman + saldırı eğitimi | 0,981 [0,976–0,984] | 0,716 [0,706–0,729] | 0,828 [0,821–0,837] | 0,964 [0,961–0,966] | 0,975 [0,972–0,977] | 0,008 [0,006–0,009] |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,985 [0,981–0,988] | 0,732 [0,722–0,743] | 0,840 [0,834–0,847] | 0,967 [0,964–0,970] | 0,976 [0,974–0,978] | 0,006 [0,005–0,008] |
| LLM gömmeleri + Lojistik Regresyon | 0,977 [0,973–0,981] | 0,777 [0,767–0,788] | 0,866 [0,858–0,873] | 0,977 [0,976–0,980] | 0,986 [0,985–0,988] | 0,010 [0,008–0,012] |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,977 [0,973–0,982] | 0,754 [0,743–0,765] | 0,851 [0,844–0,859] | 0,975 [0,973–0,977] | 0,985 [0,983–0,986] | 0,010 [0,008–0,011] |
| Kademeli (özellik → belirsizse LLM) | 0,979 [0,976–0,983] | 0,823 [0,814–0,832] | 0,894 [0,889–0,900] | 0,979 [0,976–0,980] | 0,984 [0,983–0,986] | 0,010 [0,008–0,011] |
| **Birleşik (özellik + LLM, logit ortalaması)** | 0,977 [0,973–0,981] | 0,862 [0,853–0,870] | 0,916 [0,911–0,921] | 0,984 [0,982–0,985] | 0,989 [0,988–0,990] | 0,011 [0,009–0,013] |
| LLM sıfır örnekli istem | 0,531 [0,395–0,691] | 0,022 [0,014–0,031] | 0,042 [0,028–0,059] | 0,540 [0,507–0,570] | 0,726 [0,706–0,743] | 0,010 [0,007–0,015] |
| LLM az örnekli istem | 0,471 [0,303–0,636] | 0,015 [0,008–0,022] | 0,028 [0,016–0,043] | 0,475 [0,448–0,504] | 0,666 [0,646–0,684] | 0,009 [0,005–0,013] |

### Zamansal test

| Model | Kesinlik | Duyarlılık | F1 | PR-AUC | ROC-AUC | Yanlış pozitif oranı |
|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,971 [0,966–0,977] | 0,580 [0,567–0,593] | 0,727 [0,716–0,737] | 0,940 [0,936–0,944] | 0,965 [0,962–0,968] | 0,008 [0,007–0,010] |
| Rastgele Orman | 0,975 [0,969–0,980] | 0,648 [0,636–0,661] | 0,778 [0,769–0,789] | 0,952 [0,949–0,956] | 0,973 [0,972–0,976] | 0,008 [0,006–0,010] |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,982 [0,978–0,986] | 0,654 [0,643–0,668] | 0,786 [0,777–0,796] | 0,958 [0,955–0,962] | 0,977 [0,975–0,979] | 0,005 [0,004–0,007] |
| Lojistik Regresyon + saldırı eğitimi | 0,974 [0,968–0,980] | 0,588 [0,574–0,601] | 0,733 [0,721–0,744] | 0,942 [0,937–0,946] | 0,965 [0,962–0,968] | 0,007 [0,006–0,009] |
| Rastgele Orman + saldırı eğitimi | 0,975 [0,970–0,981] | 0,661 [0,648–0,673] | 0,788 [0,779–0,797] | 0,954 [0,949–0,957] | 0,974 [0,972–0,976] | 0,008 [0,006–0,010] |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,981 [0,976–0,985] | 0,670 [0,657–0,682] | 0,796 [0,786–0,805] | 0,958 [0,955–0,962] | 0,977 [0,975–0,979] | 0,006 [0,005–0,008] |
| LLM gömmeleri + Lojistik Regresyon | 0,973 [0,968–0,977] | 0,756 [0,747–0,769] | 0,851 [0,844–0,860] | 0,970 [0,967–0,973] | 0,984 [0,983–0,986] | 0,010 [0,008–0,011] |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,973 [0,968–0,978] | 0,728 [0,717–0,741] | 0,833 [0,825–0,842] | 0,968 [0,965–0,971] | 0,983 [0,982–0,985] | 0,010 [0,008–0,011] |
| Kademeli (özellik → belirsizse LLM) | 0,974 [0,969–0,978] | 0,779 [0,769–0,789] | 0,866 [0,859–0,872] | 0,973 [0,970–0,976] | 0,986 [0,985–0,987] | 0,010 [0,008–0,012] |
| **Birleşik (özellik + LLM, logit ortalaması)** | 0,972 [0,968–0,977] | 0,837 [0,827–0,847] | 0,899 [0,894–0,905] | 0,979 [0,977–0,981] | 0,989 [0,988–0,990] | 0,011 [0,010–0,013] |
| LLM sıfır örnekli istem | 0,250 [0,115–0,400] | 0,007 [0,003–0,013] | 0,015 [0,006–0,025] | 0,495 [0,463–0,528] | 0,738 [0,719–0,755] | 0,010 [0,006–0,014] |
| LLM az örnekli istem | 0,186 [0,000–0,385] | 0,003 [0,000–0,007] | 0,007 [0,000–0,014] | 0,394 [0,371–0,421] | 0,644 [0,625–0,664] | 0,007 [0,003–0,010] |

### Karışıklık matrisi (birleşik yapı, normal test)

|  | Tahmin: yüksek risk | Tahmin: yüksek risk değil |
|---|---|---|
| **Gerçek: oltalama** | 5.236 (doğru alarm) | 842 (kaçırılan) |
| **Gerçek: meşru** | 124 (yanlış alarm) | 10.885 (doğru) |

### Gecikme

Süreç içi ölçüm, açıklama üretimi dahil, sistem başına 300 istek. Deney makinesi: NVIDIA RTX 4050 Laptop GPU (6 GB).

| Sistem | Ortanca (ms) | p95 (ms) | Ortalama (ms) | Dil modeli çağrı oranı |
|---|---|---|---|---|
| Özellik tabanlı model | 21,2 | 27,3 | 22,3 | %0 |
| LLM tabanlı model | 92,3 | 125,7 | 96,4 | %100 |
| Kademeli yapı | 23,4 | 105,0 | 45,5 | %33 |
| Birleşik yapı | 89,6 | 116,4 | 92,1 | %100 |

HTTP üzerinden uçtan uca (birleşik yapı): ortanca 82,5 ms, p95 104,0 ms; servis belleği yaklaşık
2595 MB.

Ayrıntılı tablolar, eğriler ve yorumlar: [`reports/deney_raporu.md`](reports/deney_raporu.md).

### Kaynağa göre sonuçlar ve Türkiye verisinin etkisi

Seçilen sistemin normal testteki sonuçları, adresin geldiği kaynağa göre:

| Kaynak | Sınıf | Adres | Yüksek risk | Orta risk ve üstü |
|---|---|---|---|---|
| PhishTank (oltalama) | Oltalama | 2.677 | %84,50 | %92,57 |
| Tranco (meşru) | Meşru | 8.313 | %1,40 | %5,57 |
| Tranco, .tr siteleri (meşru) | Meşru | 2.696 | %0,30 | %2,23 |
| Siber Güvenlik Başkanlığı (oltalama) | Oltalama | 3.401 | %87,44 | %96,38 |

Projenin ilk modeli (`1.0.0+veri.2026-12-19`) yalnızca PhishTank ve Tranco verisiyle eğitilmişti ve `mhrs.gov.com` gibi
Türkiye'ye özgü taklitlere çok düşük puan veriyordu. Eğitim verisine USOM kayıtları ve .tr uzantılı meşru siteler
eklendikten sonra iki model, yeni test kümesinden kaynak başına en çok 1.500 adres üzerinde karşılaştırılmıştır:

| Kaynak | Sınıf | Adres | Önceki model: yüksek risk | Yeni model: yüksek risk | Yeni model: orta ve üstü |
|---|---|---|---|---|---|
| PhishTank | Oltalama | 1.500 | %85,87 | %83,87 | %92,67 |
| Tranco | Meşru | 1.500 | %1,07 | %1,40 | %6,00 |
| Tranco (.tr) | Meşru | 1.500 | %2,73 | %0,20 | %2,07 |
| USOM | Oltalama | 1.500 | %66,27 | %88,13 | %96,40 |

Türkiye alt kümesinde (USOM ve .tr siteleri) PR-AUC 0,962 değerinden 0,997 değerine geçmiştir. Uluslararası alt kümede (PhishTank ve Tranco) PR-AUC 0,988 değerinden 0,985 değerine geçmiştir.

Okurken dikkat: USOM kayıtlarının çoğu yalın alan adıdır, yani model bu kaynaktan yol ve sorgu kalıbı değil alan adı
kalıbı öğrenmiştir. Önceki modelin eğitiminde bu kaynaktan hiç örnek olmadığı için farkın bir bölümü, kaynağın yazım
alışkanlıklarının öğrenilmesinden gelir.

## 9. Derin analiz bulguları

`python -m phishdet.analysis` test verisinde ek ölçümler yapar. Hiçbir eşik veya seçim kararı bu bulgulara göre
verilmemiştir; amaç modelin nerede ve neden yanıldığını anlamaktır.

**Kaçırılan oltalama adreslerinin çoğu adres metninden anlaşılamıyor.** Kaçırılan 842 adresin
644 tanesinde (%76,5) adres metninde bilinen hiçbir risk işareti yok. Bunlar çoğunlukla olağan
görünen veya ele geçirilmiş sitelerde barınan sayfalardır. Bu, yalnızca adres metnine bakan yöntemin yapısal
sınırıdır.

**Yanlış alarmlar belirli adres türlerinde yoğunlaşıyor.** Toplam 124 yanlış alarm var. Dilimlere göre
sonuçlar (meşru örneği az olan dilimlerde oranlar güvenilir değildir):

| Dilim türü | Dilim | Meşru örnek | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|
| Üst düzey alan adı türü | Yaygın (com, org, net...) | 5.444 | %79,3 | %1,52 |
| Üst düzey alan adı türü | Ülke kodlu | 5.294 | %67,9 | %0,32 |
| Üst düzey alan adı türü | Kötüye kullanımı sık | 86 | %98,1 | %12,79 |
| Üst düzey alan adı türü | Diğer | 185 | %93,2 | %7,03 |
| Protokol | https | 10.784 | %86,0 | %1,08 |
| Protokol | http | 225 | %87,6 | %3,11 |
| Adres uzunluğu (karakter) | 30-59 | 5.174 | %91,0 | %0,62 |
| Adres uzunluğu (karakter) | 30'dan kısa | 3.924 | %77,7 | %1,76 |
| Adres uzunluğu (karakter) | 60-99 | 1.476 | %92,3 | %1,15 |
| Adres uzunluğu (karakter) | 100 ve üstü | 435 | %84,5 | %1,38 |
| Alt alan adı | Yok (veya yalnız www) | 9.936 | %86,3 | %1,03 |
| Alt alan adı | 1 katman | 1.056 | %85,4 | %1,70 |
| Alt alan adı | 2 ve üstü | 17 | %87,4 | %23,53 |
| Yol | Yolu var | 7.571 | %75,2 | %0,54 |
| Yol | Yalnız ana sayfa | 3.438 | %89,2 | %2,41 |

**Puan bir olasılık gibi okunmamalı.** Brier puanı 0,0373, beklenen kalibrasyon hatası 0,0261 (Lojistik Regresyon
için 0,0729 ve 0,0476). Orta puan aralıklarında model riski olduğundan büyük gösterir; puan, eşiklerle
birlikte bir sıralama ölçüsü olarak yorumlanmalıdır.

**En çok işe yarayan özellik grubu “Uzunluk ve sayımlar”.** Çıkarıldığında normal testte PR-AUC −0,0176 değişir.
Tablo, özellik modeli her seferinde bir grup çıkarılarak yeniden eğitildiğinde PR-AUC'nin ne kadar değiştiğini gösterir:

| Çıkarılan grup | Özellik sayısı | Fark (normal test) | Fark (zamansal test) | Fark (saldırı testi) |
|---|---|---|---|---|
| Uzunluk ve sayımlar | 13 | −0,0176 | −0,0158 | −0,0054 |
| Alan adı yapısı | 6 | −0,0062 | −0,0113 | −0,0033 |
| Kelime ve marka | 3 | −0,0013 | −0,0011 | −0,0005 |
| Karakter oyunları | 4 | +0,0001 | +0,0001 | −0,0041 |
| Entropi | 2 | −0,0011 | −0,0025 | −0,0005 |
| Üst düzey alan adı | 4 | −0,0117 | −0,0195 | −0,0065 |
| Protokol ve adres biçimi | 6 | −0,0018 | −0,0009 | −0,0010 |

**Daha fazla veri hâlâ işe yarıyor.** Eğitim verisinin %50 kadarından tamamına çıkmak normal testte PR-AUC'yi
+0,0033 değiştirir:

| Eğitim verisi | Örnek | PR-AUC normal | PR-AUC zamansal |
|---|---|---|---|
| %5 | 2.994 | 0,9396 | 0,9252 |
| %10 | 5.985 | 0,9423 | 0,9321 |
| %25 | 14.977 | 0,9592 | 0,9508 |
| %50 | 30.201 | 0,9645 | 0,9535 |
| %100 | 59.545 | 0,9678 | 0,9585 |

**İki model farklı adresleri yakalıyor.** Özellik modeli ile dil modeli test adreslerinin %91,4 kadarında aynı
kararı verir; 1.330 oltalama adresini ise yalnızca biri yakalar (596 özellik modeli, 734 dil
modeli). Puanları birleştirmenin kazancı buradan gelir.

## 10. Açıklanabilirlik

Her tahminde dört katman açıklama üretilir:

1. **Adresin bölümleri.** Kayıtlı alan adı vurgulanır; "bu bağlantı şu alan adına gider" cümlesi yazılır.
2. **Kural tabanlı bulgular** (`phishdet/detail.py`). Şiddet düzeyiyle (uyarı, dikkat, bilgi, olumlu) birlikte:
   IP adresi kullanımı, marka taklidi, gizlenmiş kelimeler, benzer karakterler ve punycode, `@` işareti,
   kısaltılmış bağlantı, kötüye kullanımı sık uzantı, şüpheli kelimeler, çok katmanlı alt alan adı, kapı
   numarası, yüzde kodlama, çift eğik çizgi, çok sayıda tire veya rakam, olağandışı uzunluk, şifresiz bağlantı.
3. **Özellik katkıları** (SHAP). Özellik modelinin her özelliğinin bu adres için puanı ne kadar artırdığı veya
   azalttığı; en etkili üçü öne çıkarılır, tamamı tabloda verilir.
4. **Puanın oluşumu.** Özellik modelinin puanı, dil modelinin puanı, birleşik sonuç ve eşiğe uzaklık; iki model
   birbirinden çok farklı puan verdiyse bu ayrıca belirtilir.

### Kural koruması: resmi kurum taklidi

Model yalnızca eğitim verisinde gördüğü kalıpları öğrenir. Eğitim verisi ağırlıklı olarak uluslararası
kampanyalardan oluştuğu için `mhrs.gov.com` gibi bir adres (gerçeği `mhrs.gov.tr`) modelden çok düşük puan alır.
Bu açığı kapatmak için modelin dışında, açıkça görülebilen bir kural çalışır (`phishdet/detail.py`,
`official_imitation`):

- Kayıtlı alan adının etiketi resmi bir uzantıya benziyorsa (`gov.com`, `edu.net` gibi) veya
- adreste bir kamu hizmetinin adı geçiyor (MHRS, e-Nabız, e-Devlet, UYAP, e-Okul, ÖSYM, SGK, GİB, NVİ, EGM, MEB)
  ama adres resmi bir uzantıyla bitmiyorsa

uyarı bulgusu üretilir ve model puanı düşük olsa bile düzey **en az Orta risk** gösterilir. İki kalıp birlikte
görülürse (hizmet adı + taklit ya da benzetilmiş uzantı; örneğin `mhrs.gov.com`, `mhrs.gosv.tr`) düzey
**Yüksek risk** olur. Puan değiştirilmez;
panelde ve API yanıtında (`kural_korumasi`) kuralın devreye girdiği açıkça belirtilir.

Bu kuralın test verisindeki etkisi ölçülmüştür: normal testteki 11.009 meşru adresin 0 tanesi,
6.078 oltalama adresinin 11 tanesi kurala uymaktadır (zamansal testte 4 oltalama adresi).
Yani kural, ölçülen yanlış alarm oranını değiştirmemektedir; ancak test verisinde bu türden örnek çok az olduğu için
**yararı da güvenilir biçimde ölçülememiştir**. Kural, verinin kapsamadığı bilinen bir saldırı kalıbına karşı elle eklenmiş bir
güvencedir ve yalnızca listesindeki kurumları tanır.

Ortalama mutlak SHAP değerine göre en etkili on özellik:

| Sıra | Özellik | Ortalama mutlak katkı |
|---|---|---|
| 1 | www öneki (`has_www`) | 1,128 |
| 2 | Ana bilgisayar adı uzunluğu (`host_length`) | 0,705 |
| 3 | Kötüye kullanımı sık görülen üst düzey alan adı (`tld_is_abused`) | 0,605 |
| 4 | Yol uzunluğu (`path_length`) | 0,567 |
| 5 | Ülke kodlu üst düzey alan adı (`tld_is_country`) | 0,399 |
| 6 | Kayıtlı alan adı uzunluğu (`domain_length`) | 0,398 |
| 7 | Ana bilgisayar adı karakter entropisi (`host_entropy`) | 0,391 |
| 8 | Yaygın üst düzey alan adı (com, org, net...) (`tld_is_legacy`) | 0,364 |
| 9 | URL karakter entropisi (`url_entropy`) | 0,315 |
| 10 | Tire sayısı (`num_hyphens`) | 0,281 |

## 11. Kurulum

Bu bölüm, depoyu ilk kez gören birinin sistemi sıfırdan çalıştırabilmesi için adım adım yazılmıştır. Komutlar
Windows PowerShell içindir; Linux ve macOS farkları adımların altında verilmiştir. Depoda eğitilmiş modeller hazır
geldiği için **yeniden eğitim gerekmez**; kurulum yaklaşık 10 dakika sürer (çoğu indirme süresidir).

### 11.1 Gereksinimler

| Gereksinim | Ayrıntı |
|---|---|
| İşletim sistemi | Windows 10/11 (geliştirme ortamı). Linux ve macOS'ta da çalışır. |
| Python | **3.12** (64 bit). Başka sürümlerde kayıtlı modeller yüklenmeyebilir. |
| Git | Depoyu indirmek için. |
| Disk | Yaklaşık 6 GB (paketler ~4 GB, dil modeli ~1 GB, depo ~0,2 GB). |
| Bellek | En az 8 GB RAM. |
| Ekran kartı | İsteğe bağlı. NVIDIA GPU (en az 2 GB bellek, güncel sürücü) varsa dil modeli hızlı çalışır. GPU yoksa sistem CPU'da da çalışır. |
| İnternet | Yalnızca kurulumda (paketler ve dil modeli). Sonrasında servis çevrimdışı çalışır. |

Python kurulu mu, sürümü ne?

```powershell
py -3.12 --version      # Python 3.12.x yazmalı
git --version
```

Python yoksa <https://www.python.org/downloads/> adresinden 3.12 sürümünü kurun; kurulum penceresinde
**"Add python.exe to PATH"** kutusunu işaretleyin. Git yoksa <https://git-scm.com/downloads> adresinden kurun.

### 11.2 Depoyu indirme

```powershell
git clone https://github.com/iremmenken/domain-kanca.git
cd domain-kanca
```

Git kullanmak istemeyenler GitHub sayfasındaki **Code > Download ZIP** ile indirip klasörü açabilir. Bundan sonraki
bütün komutlar depo kökünde (içinde `baslat.bat` olan klasörde) çalıştırılır.

### 11.3 Sanal ortam ve paketler

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements-serve.txt
```

`requirements-serve.txt` servisi çalıştırmak için gereken paketleri **modellerin eğitildiği sürümlerle** kurar
(kayıtlı modeller paket sürümüne duyarlıdır). Modelleri yeniden eğitmek, not defterlerini ya da testleri çalıştırmak
istiyorsanız ek olarak:

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

PowerShell betik çalıştırmayı engellerse sanal ortamı etkinleştirmeye gerek yoktur; yukarıdaki gibi
`.venv\Scripts\python` yolunu doğrudan kullanmak yeterlidir.

Linux / macOS:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-serve.txt
```

### 11.4 PyTorch (dil modeli için)

Ekran kartınıza göre **yalnızca birini** kurun:

```powershell
# NVIDIA GPU varsa (CUDA 12.4):
.venv\Scripts\python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124

# GPU yoksa (yalnızca CPU):
.venv\Scripts\python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
```

GPU'nun görüldüğünü denetlemek için:

```powershell
.venv\Scripts\python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
# GPU'lu kurulumda sonda True yazmalı
```

`False` yazıyorsa ekran kartı sürücüsünü güncelleyin (`nvidia-smi` komutu çalışmalı) ve PyTorch'u GPU satırıyla
yeniden kurun. GPU olmadan da devam edebilirsiniz.

### 11.5 Dil modelini indirme

Dil modeli (Qwen2.5-0.5B-Instruct, yaklaşık 1 GB) Hugging Face'ten bir kez indirilir ve proje içindeki `.cache\hf`
klasörüne kaydedilir. Sonraki açılışlarda internet gerekmez.

```powershell
$env:HF_HOME = "$PWD\.cache\hf"
.venv\Scripts\python -c "from transformers import AutoModelForCausalLM, AutoTokenizer; n='Qwen/Qwen2.5-0.5B-Instruct'; AutoTokenizer.from_pretrained(n); AutoModelForCausalLM.from_pretrained(n); print('indirildi')"
```

Bu adımı atlarsanız model ilk başlatmada kendiliğinden indirilir; yalnızca ilk açılış uzun sürer.

Dil modelini hiç kullanmak istemiyorsanız (indirme yok, PyTorch gerekmez) servisi yalnızca özellik modeliyle
başlatabilirsiniz: `$env:PHISHDET_SYSTEM = "features"`. Bu durumda yanıt süresi kısalır, başarı bir miktar düşer
(bkz. bölüm 8).

### 11.6 Kurulumu doğrulama

```powershell
.venv\Scripts\python -m pytest -q          # (requirements.txt kuruluysa) bütün testler geçmeli
.venv\Scripts\python -c "from phishdet.predictor import Predictor, latest_model_dir; p = Predictor(latest_model_dir()); r = p.predict('https://mhrs.gov.com/giris'); print(r['risk_puani'], r['duzey'])"
```

İkinci komut bir risk puanı ve düzey yazıyorsa kurulum tamamdır.

### 11.7 İlk çalıştırma

Depo kökündeki **`baslat.bat`** dosyasına çift tıklayın (ya da PowerShell'de `.\baslat.bat`). Pencerede
"Model yukleniyor" yazısından sonra panel tarayıcıda kendiliğinden açılır: <http://127.0.0.1:8000/>.
Durdurmak için pencerede `Ctrl+C` yapın. Ayrıntılar bölüm 12'dedir.

### 11.8 Sık karşılaşılan sorunlar

| Belirti | Neden ve çözüm |
|---|---|
| `[HATA] Sanal ortam bulunamadi: .venv` | 11.3 adımı yapılmamış ya da komutlar depo kökünde çalıştırılmamış. |
| `py` komutu bulunamıyor | Python kurulu değil ya da PATH'e eklenmemiş. `python --version` deneyin; gerekirse Python'u yeniden kurun. |
| `Servis baslatilamadi. Kapi 8000 kullaniliyor olabilir` | Başka bir program 8000 kapısını kullanıyor. `$env:PHISHDET_PORT = "8010"` yazıp yeniden başlatın. |
| Model yüklenirken sürüm uyarısı ya da `joblib` hatası | Paket sürümleri farklı. `requirements-serve.txt` ile yeniden kurun; Python 3.12 kullandığınızdan emin olun. |
| `torch.cuda.is_available()` False | Sürücü eski ya da CPU sürümü kurulmuş. 11.4 adımındaki GPU satırıyla yeniden kurun. Sistem CPU'da da çalışır. |
| `CUDA out of memory` | Ekran kartı belleği başka bir programca dolu. Programı kapatın ya da `$env:PHISHDET_DEVICE = "cpu"` ile başlatın. |
| İlk açılış çok uzun sürüyor | Dil modeli indiriliyor (yaklaşık 1 GB). Bir kez olur. |
| Dil modeli indirilemiyor (çevrimdışı ortam) | `.cache\hf` klasörünü internet olan bir bilgisayardan kopyalayın ya da `PHISHDET_SYSTEM=features` ile başlatın. |
| Panelde Türkçe harfler bozuk | Tarayıcı önbelleğini yenileyin (`Ctrl+F5`). Konsolda bozuksa `chcp 65001` yazın. |

### 11.9 Ortam değişkenleri

| Değişken | Varsayılan | Görevi |
|---|---|---|
| `PHISHDET_PORT` | `8000` | `baslat.bat` için kapı numarası |
| `PHISHDET_SYSTEM` | seçilen sistem | `features`, `llm`, `cascade` ya da `ensemble` |
| `PHISHDET_DEVICE` | varsa GPU | `cpu` yazılırsa dil modeli CPU'da çalışır |
| `PHISHDET_MODEL_DIR` | en yeni model | Kullanılacak model klasörü (`models/<sürüm>`) |
| `PHISHDET_PUBLIC` | kapalı | `1` ise canlı ortam ayarları (istek sınırı, kısıtlı toplu denetim) |
| `PHISHDET_RATE_LIMIT` | kapalı | Dakikada izin verilen istek sayısı |
| `PHISHDET_BATCH_MAX` | `200` | Toplu denetimde en çok adres |
| `PHISHDET_NO_BROWSER` | kapalı | `1` ise tarayıcı kendiliğinden açılmaz |
| `HF_HOME` | `.cache\hf` | Dil modelinin indirildiği klasör |

### 11.10 Docker ile (isteğe bağlı)

Python kurmadan, GPU'suz çalıştırmak için:

```bash
docker build -t domain-kanca .
docker run --rm -p 7860:7860 domain-kanca
# panel: http://127.0.0.1:7860/
```

İmaj dil modelini içine gömer ve canlı ortam ayarlarıyla (kademeli yapı, CPU, istek sınırı) çalışır.

## 12. Çalıştırma

En kolay yol, depo kökündeki **`baslat.bat`** dosyasına çift tıklamaktır. Servisi başlatır ve hazır olunca paneli
tarayıcıda açar.

```powershell
.\baslat.bat            # yerel kullanım, http://127.0.0.1:8000
.\baslat.bat canli      # canlı ortam ayarlarıyla (istek sınırı açık, kademeli yapı, CPU)
```

Elle başlatmak için:

```powershell
.\scripts\calistir.ps1
# veya
.venv\Scripts\python -m uvicorn service.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

- Web paneli: <http://127.0.0.1:8000/>
- API belgeleri (Swagger): <http://127.0.0.1:8000/docs>

`baslat.bat` için `PHISHDET_PORT` kapıyı değiştirir, `PHISHDET_NO_BROWSER=1` tarayıcının kendiliğinden açılmasını kapatır.

## 13. Web paneli

Panel tek sayfadır, dış kitaplık veya dış yazı tipi yüklemez; grafikler elle çizilmiş SVG'dir.

### Sekmeler

| Sekme | Ne yapar |
|---|---|
| Adres denetimi | Tek adres için halka göstergeli risk puanı, düzey ve başlıca neden; adresin bölümleri, saptanan bulgular, öneriler, puanın iki modelden nasıl oluştuğu, en etkili üç özellik ve tüm özellik katkıları. Sonuç JSON olarak indirilebilir, yazdırılabilir veya PDF olarak kaydedilebilir |
| Toplu denetim | Her satıra bir adres. Bir e-posta veya ileti metni yapıştırılıp içindeki adresler ayıklanabilir, metin dosyası yüklenebilir. Sonuçlar düzeye göre süzülür, sütunlara göre sıralanır, CSV olarak indirilir |
| Karşılaştırma | İki adresi yan yana puanlar; gittikleri alan adlarını ve değeri farklı çıkan özellikleri katkılarıyla listeler |
| Dayanıklılık denemesi | Girilen adrese kaçınma dönüşümlerini uygular, her halini yeniden puanlar ve puanın ne kadar değiştiğini gösterir |
| Model ve sonuçlar | Başarı ölçütleri, aday sistemlerin karşılaştırması, kümelere göre test tabloları, dayanıklılık tablosu, veri bölmeleri, grafikler |
| Derin analiz | Etkileşimli eşik gezgini, puan dağılımı, kalibrasyon eğrisi, özellik grubu çıkarma, öğrenme eğrisi, dilim sonuçları, kaçırılan adresler ve yanlış alarmlar, iki modelin uyumu |
| Kullanım | Servis açıldığından beri denetim sayısı, düzey dağılımı, gecikme ve dil modeli çağrı oranı. Yalnızca sayaç tutulur |

Adres denetimi sekmesinde ayrıca o oturumda denetlenen adreslerin listesi tutulur: düzeylere göre dağılım
çubuğu, arama, tek satır silme, tümünü temizleme ve CSV indirme.

### Kontrol merkezi

Sağ üstteki **Kontrol merkezi** düğmesi (kısayol: `,`) bütün ayarları tek yerde toplar:

| Bölüm | Ayarlar |
|---|---|
| Görünüm | Tema (açık, koyu, sistem), beş renk, köşe yuvarlaklığı, boyut, yoğunluk, hareket, dar kenar çubuğu, sunum modu |
| Risk eşikleri | Modelin eşikleri yerine kendi orta ve yüksek risk eşikleriniz; hazır ayarlar (temkinli, modelle aynı, rahat). Seçilen yüksek risk eşiğinde test verisindeki duyarlılık ve yanlış pozitif oranı anında gösterilir |
| Sonuç bölümleri | Sonuç kartında hangi bölümlerin görüneceği |
| Sekmeler | Kenar çubuğunda hangi sekmelerin görüneceği |
| Davranış | Yapıştırınca hemen denetleme, sonuca kaydırma, geçmişi tarayıcıda saklama |
| Ayarları yönet | Dışa aktarma, içe aktarma, varsayılanlara dönme |

Kendi eşikleriniz seçildiğinde puan değişmez; yalnızca hangi puandan sonra orta veya yüksek risk deneceği
değişir. Sonuç kartında modelin kendi kararı da ayrıca yazılır. Ayarlar yalnızca tarayıcıda (`localStorage`)
durur ve içlerinde adres bulunmaz.

### Komut paleti ve kısayollar

| Tuş | İşlev |
|---|---|
| `Ctrl K` | Komut paleti: sekmeye gitme, tema ve renk değiştirme, sunum modu, geçmişi temizleme, rapor indirme. Bir adres yapıştırılırsa doğrudan denetlenir |
| `/` | Adres kutusuna gider |
| `,` | Kontrol merkezini açar |
| `1`–`7` | Sekmeler arasında geçer |
| `Esc` | Açık pencereyi kapatır, sunum modundan çıkar |

**Sunum modu** kenar çubuğunu gizler ve içeriği büyütür; savunma sırasında projeksiyonda göstermek için
tasarlanmıştır.

## 14. REST API

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/health` | Servis durumu |
| GET | `/v1/model` | Model sürümü, çalışan sistem, eşikler, sınırlar |
| POST | `/v1/predict` | Tek adres: puan, düzey, adres bölümleri, özet, en etkili özellikler; `ayrinti: true` ile bulgular, puanın oluşumu, tüm özellik katkıları ve öneriler |
| POST | `/v1/batch` | Adres listesi için toplu puanlama |
| POST | `/v1/transform` | Kaçınma dönüşümlerini uygular ve her halini puanlar |
| GET | `/v1/metrics` | Deney sonuçları |
| GET | `/v1/analysis` | Derin analiz çıktısı |
| GET | `/v1/stats` | Kullanım sayaçları (adres veya IP içermez) |

Örnek istek:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/predict -ContentType "application/json" `
  -Body '{"url": "http://paypal.com.secure-login.example.xyz/verify/account?id=42", "aciklama": true, "ayrinti": true}'
```

Yanıtın başlıca alanları:

| Alan | İçerik |
|---|---|
| `risk_puani` | 0–100 arası puan |
| `duzey`, `duzey_etiketi` | `dusuk`, `orta`, `yuksek` veya `belirsiz` ve Türkçe karşılığı |
| `parcalar` | Şema, alt alan adı, kayıtlı alan adı, kapı, yol, sorgu, IP olup olmadığı |
| `ozet` | Başlıca neden ve bulguların şiddete göre sayısı |
| `en_etkili_ozellikler` | En etkili üç özellik: açıklama, değer, katkı, yön |
| `notlar` | Kısaltılmış bağlantı veya kural koruması gibi durumlar için açıklama |
| `kural_korumasi` | Resmi kurum taklidi kuralının devreye girip girmediği |
| `llm_kullanildi`, `gecikme_ms`, `sistem` | Dil modelinin çağrılıp çağrılmadığı, süre, çalışan sistem |
| `ayrinti` | Adres çözümlemesi, bulgular, puanın oluşumu, tüm özellikler, öneriler |

Geçersiz adres için `422`, toplu denetimde sınırın üzerinde adres için `413`, istek sınırı aşıldığında `429`
durum kodu ve `Retry-After` başlığı döner. Alanların tam şeması için Swagger
sayfasına (`/docs`) bakın.

## 15. Tarayıcı eklentisi

1. Servisi başlatın.
2. Chrome'da `chrome://extensions` (Edge'de `edge://extensions`) sayfasını açın.
3. **Geliştirici modu**nu açın, **Paketlenmemiş öğe yükle**'ye basıp `extension` klasörünü seçin.
4. Bir siteye gidip araç çubuğundaki kalkan simgesine tıklayın.

Eklenti yalnızca açık sekmenin **adres metnini** yerel servise (`127.0.0.1:8000`) gönderir. İçerik betiği yoktur;
sayfa içeriğine, parolalara veya form verilerine erişmez. Simge üzerindeki işaret: `!` yüksek risk, `?` orta veya
belirsiz. Eklenti yalnızca yerel servisle çalışır; canlı servise bağlamak için `extension/manifest.json`
içindeki `host_permissions` ve `background.js` içindeki `DEFAULT_API` değerleri değiştirilmelidir.

## 16. Gizlilik ve güvenlik

- **Adresler saklanmaz.** Servis denetlenen adresleri diske veya kayıtlara yazmaz; erişim kaydı kapalıdır
  (`--no-access-log`). Kullanım sekmesi yalnızca sayaç tutar; adres, alan adı veya IP adresi içermez.
- **Üçüncü taraf yok.** Dil modeli yerelde çalışır. Panel dış kaynak yüklemez; yazı tipleri depodadır.
- **Oltalama sayfaları ziyaret edilmez.** Ne veri toplamada ne denetimde ne de dayanıklılık denemesinde.
- **Tarayıcı tarafı.** Denetim geçmişi varsayılan olarak yalnızca sekmenin belleğindedir. Kullanıcı kontrol
  merkezinden açıkça isterse geçmiş o tarayıcının deposunda saklanır; sunucuya yine gönderilmez.
- **İstek sınırı.** İstemci başına dakikalık adres sınırı (jeton kovası); istemci anahtarları özetlenerek tutulur.
- **Güvenlik başlıkları.** İçerik Güvenliği Politikası yalnızca kendi kaynağına izin verir (`default-src 'self'`);
  satır içi betik çalışmaz. Sunucudan gelen bütün metinler sayfaya `textContent` ile yazılır, HTML olarak
  yorumlanmaz.
- **Güvenli gösterim.** Rapor ve panelde örnek olarak verilen oltalama adresleri tıklanamaz biçimde yazılır
  (`hxxp`, `[.]`).

## 17. Canlıya alma

Depodaki `Dockerfile` servisi ve paneli tek imajda çalıştırır; dil modeli imaja gömülür. Hugging Face Spaces'in
ücretsiz CPU ortamı (Docker SDK) için hazırlanmıştır; bu dosyanın başındaki başlık Space ayarlarını içerir.

1. <https://huggingface.co/new-space> adresinden **Docker** türünde boş bir Space açın.
2. Depoyu Space'e gönderin:

```powershell
git remote add space https://huggingface.co/spaces/<kullanıcı>/<space-adı>
git push space main
```

3. İmaj derlenince panel `https://<kullanıcı>-<space-adı>.hf.space` adresinde açılır.

| Ortam değişkeni | Canlı değer | Açıklama |
|---|---|---|
| `PHISHDET_SYSTEM` | `cascade` | Çalışacak aday sistem. GPU olmadığı için kademeli yapı: dil modeli yalnızca kararsız adreslerde çağrılır |
| `PHISHDET_RATE_LIMIT` | `60` | İstemci başına dakikada en çok adres (0: sınırsız) |
| `PHISHDET_BATCH_MAX` | `50` | Toplu denetimde istek başına en çok adres |
| `PHISHDET_PUBLIC` | `1` | Panel metinleri canlı ortama göre gösterilir |
| `PHISHDET_TRUST_PROXY` | `1` | İstemci adresi `X-Forwarded-For` başlığından okunur |
| `PHISHDET_DEVICE` | `cpu` | Dil modelinin çalışacağı aygıt |

Deneylerde seçilen sistem birleşik yapı olup GPU ile ölçülmüştür. GPU'suz sunucuda dil modeline giden isteklerin
gecikmesi 200 ms hedefinin üzerindedir (geliştirme makinesinde 2 çekirdekle 230–290 ms); güncel değer panelin
**Kullanım** sekmesinde görünür. **Docker imajı henüz derlenip denenmemiştir** ve servis henüz canlıya alınmamıştır.

## 18. Deneyleri baştan üretme

```powershell
$py = ".venv\Scripts\python"
& $py -m phishdet.data.download                         # data/raw/<tarih>/ + manifest.json (SHA-256)
& $py -m phishdet.data.crawl_benign data\raw\<tarih>    # Tranco ana sayfalarından meşru tam adresler
& $py -m phishdet.data.download_tr --version <yeni tarih> --base <tarih>   # USOM oltalama kayıtları + .tr meşru siteler
& $py -m phishdet.data.prepare data\raw\<tarih>         # temizleme + bölmeler + stats.json
& $py -m phishdet.train <tarih>                         # modeller + puanlar (dil modeli olmadan: --skip-llm)
& $py -m phishdet.evaluate "1.1.0+veri.<tarih>"         # ölçütler, eşikler, gecikme, seçim, deney raporu
& $py -m phishdet.analysis "1.1.0+veri.<tarih>" --onceki "<önceki sürüm>"   # derin analiz (+ önceki modelle karşılaştırma)
& $py -m phishdet.report "1.1.0+veri.<tarih>"           # raporu derin analiz bölümüyle yeniden üretir
& $py scripts\make_notebooks.py "1.1.0+veri.<tarih>"    # not defterlerini üretir ve çalıştırır
& $py scripts\readme_uret.py "1.1.0+veri.<tarih>"       # bu dosyayı güncel sayılarla yeniden yazar
```

| Çıktı | İçerik |
|---|---|
| `data/raw/<tarih>/manifest.json` | Kaynak, indirme zamanı, SHA-256 |
| `data/processed/<tarih>/stats.json` | Temizleme ve bölme sayıları |
| `models/<sürüm>/meta.json` | Hiperparametreler, özellik şeması, tohum, eğitim bilgisi |
| `models/<sürüm>/selected.json` | Servisin kullandığı sistem ve eşikler |
| `results/<sürüm>/metrics.json` | Bütün ölçütler, güven aralıkları, gecikme, aday karşılaştırması |
| `results/<sürüm>/analysis.json` | Derin analiz |
| `results/<sürüm>/shap_importance.json` | Özelliklerin ortalama mutlak SHAP değerleri |
| `reports/deney_raporu.md`, `reports/figures/` | Deney raporu ve grafikler |
| `notebooks/` | Çalıştırılmış üç not defteri |

**Sürümleme.** Veri sürümü indirme tarihidir. Model sürümü `paket sürümü + veri sürümü` biçimindedir
(`1.1.0+veri.2026-12-20`). Kod, özellik şeması ve deney ayarları Git ile sürümlenir; ham veri ve büyük model dosyaları
`.gitignore` ile dışarıda tutulur, yalnızca servisin çalışması için gereken iki model dosyası depodadır.
PhishTank verisi sürekli değiştiği için bugün indirilen veriyle sayılar birebir aynı çıkmaz; bu depodaki
sonuçlar `2026-12-20` tarihli indirmeye aittir.

## 19. Testler

```powershell
.venv\Scripts\python -m pytest
```

| Dosya | Kapsam |
|---|---|
| `tests/test_urls.py` | Adres temizleme, ayrıştırma, kayıtlı alan adı |
| `tests/test_features.py` | Özellik çıkarımı |
| `tests/test_adversarial.py` | Kaçınma dönüşümleri |
| `tests/test_models.py` | Özellik seçimi, eşik kuralı, ölçüt hesapları, birleşik puan |
| `tests/test_detail.py` | Bulgular, öneriler, puan açıklaması, analiz yardımcıları |
| `tests/test_runtime.py` | İstek sınırı ve kullanım sayaçları |
| `tests/test_service.py` | REST uç noktaları, güvenlik başlıkları, canlı ayarlar (eğitilmiş model varsa) |

Panel ayrıca gerçek tarayıcıda (Edge, uzaktan hata ayıklama protokolüyle) uçtan uca denenmiştir: tek denetim,
kişisel eşikler, komut paleti, tema, kısayollar, karşılaştırma, metinden adres ayıklama, sıralama, sunum modu
ve telefon genişliği. Bu deneme betiği depoda değildir.

## 20. Depo yapısı

```
oltalama-tespit/
├── baslat.bat                  servisi başlatır, paneli açar
├── Dockerfile                  canlı ortam imajı
├── requirements.txt            geliştirme ve deney bağımlılıkları
├── requirements-serve.txt      yalnızca servis için sabitlenmiş bağımlılıklar
├── phishdet/                   Python paketi
│   ├── config.py               yollar, tohum, başarı ölçütleri
│   ├── urls.py                 adres temizleme ve ayrıştırma
│   ├── features.py             özellik çıkarımı
│   ├── adversarial.py          kaçınma dönüşümleri
│   ├── models.py               model hatları ve arama uzayları
│   ├── llm.py                  yerel dil modeli
│   ├── train.py                eğitim
│   ├── evaluate.py             değerlendirme, eşikler, seçim
│   ├── analysis.py             derin analiz
│   ├── report.py               deney raporu üretimi
│   ├── predictor.py            tek adres tahmini
│   ├── detail.py               bulgular ve öneriler
│   └── data/                   download.py, crawl_benign.py, prepare.py
├── service/
│   ├── app.py                  FastAPI uygulaması
│   ├── runtime.py              istek sınırı, sayaçlar
│   └── panel/                  index.html, panel.css, kontrol.css, panel.js, kontrol.js, analiz.js, fonts/
├── extension/                  tarayıcı eklentisi
├── scripts/                    calistir.ps1, make_notebooks.py, readme_uret.py, readme_kalip.md
├── tests/                      pytest testleri
├── notebooks/                  üç not defteri
├── data/                       manifest ve istatistikler (ham veri depoda değildir)
├── models/<sürüm>/             servis modelleri, meta.json, selected.json
├── results/<sürüm>/            metrics.json, analysis.json, shap_importance.json
└── reports/                    deney_raporu.md, figures/
```

## 21. Sınırlılıklar

- **Karar destek prototipidir.** Hiçbir bağlantı için mutlak güvenlik garantisi vermez ve bir güvenlik ürününün
  yerini tutmaz.
- **Yalnızca adres metni.** Sayfa içeriği, alan adı yaşı (WHOIS, RDAP), DNS ve sertifika bilgisi kullanılmaz.
  Olağan görünen bir adreste barınan oltalama sayfası yakalanamaz (bölüm 9).
- **Kısaltılmış bağlantılar çözülmez**, yalnızca Belirsiz olarak işaretlenir.
- **Test sayıları biraz iyimser olabilir.** Eşik kuralı ve sistem seçimi kuralı, ilk değerlendirmede yanlış
  pozitif hedefinin tutmadığı görüldükten sonra gözden geçirilmiştir. Kurallar yalnızca doğrulama verisini
  kullanır, ancak kuralın kendisi test sonucu görüldükten sonra değiştiği için test ölçümleri tam bağımsız sayılmaz.
- **Bazı adres türlerinde yanlış alarm yüksek.** Bölüm 9'daki dilim tablosunda görüldüğü gibi, bazı adres
  türlerindeki meşru adresler genel orandan çok daha sık yanlış işaretlenir.
- **Özellik modeli zayıf işaretlere de yaslanıyor.** SHAP sıralamasının başındaki özelliklerin bir kısmı (bölüm 10)
  oltalamanın kendisinden çok veri toplama biçimini yansıtıyor olabilir.
- **Veri tek bir güne ait.** Oltalama kalıpları zamanla değişir; modelin düzenli olarak yeniden eğitilmesi gerekir.
- **Gecikme GPU ile ölçülmüştür.** GPU'suz ortamda dil modeli kullanan istekler hedefin üzerindedir.
- **Dil ve bölge.** Marka ve kelime sözlükleri ağırlıklı olarak İngilizce ve uluslararası markalardan oluşur;
  eğitim verisinde Türkiye'ye özgü kampanyalar azdır. Türkiye'deki kamu hizmetlerinin taklidi model tarafından
  değil, elle yazılmış ve yararı ölçülememiş bir kuralla yakalanır (bölüm 10).

## 22. Gelecek çalışmalar

- Alan adı yaşı ve sertifika bilgisi gibi ağ tabanlı özelliklerin, gizlilik korunarak eklenmesi
- Puanların kalibre edilmesi (izotonik regresyon veya Platt ölçekleme)
- Farklı tarihlerde toplanmış verilerle zamana karşı dayanıklılığın izlenmesi
- Türkçe marka ve kelime sözlüklerinin genişletilmesi
- Daha geniş bir saldırı kümesi ve modele göre arama yapan uyarlanabilir saldırılarla sınama
- Tarayıcı eklentisinin canlı servisle çalışacak ve bağlantıların üzerine gelindiğinde uyaracak biçimde geliştirilmesi

## 23. Kullanılan kaynaklar ve lisanslar

| Kaynak | Kullanımı |
|---|---|
| [PhishTank](https://phishtank.org/) | Doğrulanmış oltalama adresleri |
| [T.C. Siber Güvenlik Başkanlığı (USOM) zararlı bağlantılar listesi](https://siberguvenlik.gov.tr/zararli-baglantilar) | Türkiye'de bildirilen oltalama adresleri |
| [Tranco](https://tranco-list.eu/) (Le Pochat ve ark., NDSS 2019) | Meşru alan adları sıralaması |
| [Qwen/Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) | Yerel dil modeli |
| scikit-learn, LightGBM (Ke ve ark., 2017) | Sınıflandırıcılar |
| SHAP (Lundberg ve Lee, 2017) | Özellik katkıları |
| Transformers, PyTorch | Dil modelinin çalıştırılması |
| FastAPI, Uvicorn | REST servisi |
| tldextract (Public Suffix List) | Kayıtlı alan adının bulunması |
| Atkinson Hyperlegible Next ve Mono (SIL Open Font License) | Panel yazı tipi; benzer karakterleri ayırt etmek için tasarlanmıştır |

Veri kaynaklarının ve modellerin kendi kullanım koşulları geçerlidir. Bu depo ham veriyi yeniden dağıtmaz;
yalnızca indirme betiğini ve özet değerlerini içerir.
