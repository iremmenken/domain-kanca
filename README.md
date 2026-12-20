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
> yazılmıştır (model sürümü `1.0.0+veri.2026-12-19`). Metni değiştirmek için `scripts/readme_kalip.md` düzenlenir.

## Bir bakışta

| Soru | Yanıt |
|---|---|
| Ne yapıyor? | Adres metnini inceler; risk puanı, düzey (düşük, orta, yüksek, belirsiz), saptanan işaretler ve öneri verir |
| Seçilen sistem | Birleşik yapı: Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi ile yerel dil modeli puanının logit ortalaması |
| Veri | 58.873 adres (PhishTank oltalama, Tranco meşru), 4 bölme |
| Normal test | PR-AUC 0,977, duyarlılık %85,9, yanlış pozitif oranı %0,87 |
| Zamansal test | PR-AUC 0,971, duyarlılık %80,3 |
| Saldırı testi (birleşik) | PR-AUC 0,990, duyarlılık %91,9 |
| Gecikme | ortanca 88,8 ms, p95 117,1 ms (süreç içi, açıklama dahil); HTTP uçtan uca p95 133,0 ms |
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
| Temel modelden (Lojistik Regresyon) yüksek PR-AUC, normal test | > 0,931 | 0,977 | Sağlandı |
| Yanlış pozitif oranı, yüksek risk eşiğinde, normal test | ≤ %1 | %0,87 | Sağlandı |
| p95 gecikme, süreç içi, açıklama dahil | ≤ 200 ms | 117,1 ms | Sağlandı |
| p95 gecikme, HTTP uçtan uca | ≤ 200 ms | 133,0 ms | Sağlandı |

## 2. Sistem mimarisi

```mermaid
flowchart LR
  subgraph VH[Veri hattı]
    PT[PhishTank: oltalama adresleri] --> PR[Temizleme ve alan adı gruplu bölme]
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

Özetlerin tamamı `data/raw/2026-12-19/manifest.json` dosyasındadır; aynı dosyalar indirilirse özetler eşleşir.

- **PhishTank**, topluluk tarafından doğrulanmış ve bildirim anında çevrimiçi olan oltalama adreslerini verir.
- **Tranco**, en çok ziyaret edilen sitelerin araştırma amaçlı sıralamasıdır ve yalnızca alan adı içerir.

Meşru sınıfı yalnızca alan adlarından kurmak ciddi bir yanlılık üretir: oltalama örneklerinin hepsinde yol ve
sorgu varken meşru örneklerde hiç olmaz ve model "yolu olan adres oltalamadır" kısa yolunu öğrenir. Bunu
önlemek için `phishdet/data/crawl_benign.py` Tranco'daki sitelerin ana sayfalarına birer istek atar ve aynı
kayıtlı alan adına giden bağlantıları toplar (15.000 alan adı denenmiş, 7.528 tanesinden yanıt
alınmış, alan adı başına en fazla 8 adres olmak üzere 36.771 adres toplanmıştır). Yalnızca meşru siteler ziyaret edilir; **oltalama sayfaları hiçbir
aşamada ziyaret edilmez**.

### 3.2 Temizleme

| Adım | Oltalama (PhishTank) | Meşru (Tranco) |
|---|---|---|
| Ham kayıt | 41.563 | 36.771 |
| Geçersiz adres (atıldı) | 11 | 0 |
| Yinelenen (atıldı) | 173 | 1.086 |
| Temiz | 41.379 | 35.685 |
| Alan adı başına sınırdan sonra | 16.150 | – |

Aynı kayıtlı alan adından gelen çok sayıda oltalama adresi (ücretsiz barındırma hizmetleri gibi) veriyi tek bir
alan adının kalıbına boğmasın diye alan adı başına örnek sayısı sınırlandırılmıştır.

### 3.3 Bölmeler

| Bölme | Toplam | Oltalama | Meşru | Kayıtlı alan adı | Kullanımı |
|---|---|---|---|---|---|
| Eğitim | 34.523 | 9.611 | 24.912 | 11.663 | Model eğitimi, hiperparametre araması |
| Doğrulama | 4.995 | 1.439 | 3.556 | 1.689 | Eşik belirleme, sistem seçimi |
| Normal test | 9.891 | 2.677 | 7.214 | 3.307 | Yalnızca son ölçüm |
| Zamansal test | 9.464 | 2.250 | 7.214 | 3.040 | Yalnızca son ölçüm |

- **Sızıntı yok.** Her kayıtlı alan adı tek bir bölmede yer alır; model, testte gördüğü bir alan adını eğitimde
  görmemiştir. Bu yapılmazsa aynı sitenin farklı sayfaları eğitim ve teste dağılır ve başarı olduğundan yüksek ölçülür.
- **Zamansal test.** PhishTank'e 2026-11-28 23:32 (UTC) anından sonra bildirilen 2.423 oltalama
  kaydından, alan adı eğitimde hiç görülmemiş 2.250 tanesi ayrılmıştır. Bu küme, modelin
  kendisinden sonra ortaya çıkan saldırılardaki başarısını ölçer.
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

Model hattındaki özellik seçimi, eğitim verisinde hiç değişmeyen sütunları eler (bu sürümde elenen: `mixed_script`).

## 5. Modeller

### 5.1 Özellik tabanlı modeller

| Model | Çapraz doğrulama PR-AUC | Seçilen hiperparametreler | Eğitim süresi | Boyut |
|---|---|---|---|---|
| Lojistik Regresyon | 0,9058 | `C=0.1` | 4,0 sn | 0,00 MB |
| Rastgele Orman | 0,9330 | `n_estimators=200`, `min_samples_leaf=3`, `max_features=sqrt`, `max_depth=None` | 49,4 sn | 13,94 MB |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,9371 | `subsample_freq=1`, `subsample=0.8`, `num_leaves=31`, `n_estimators=900`, `min_child_samples=50`, `learning_rate=0.03`, `colsample_bytree=0.7` | 53,1 sn | 1,25 MB |

- **Lojistik Regresyon** açıklanabilir temel modeldir; diğer her şeyin onu geçmesi beklenir.
- **Rastgele Orman** ve **LightGBM** özellikler arasındaki etkileşimleri öğrenir. Çapraz doğrulamada en iyi sonucu
  LightGBM vermiştir.
- Her modelin bir de **saldırı eğitimi** uygulanmış hali vardır (`_adv`): 34.523 özgün eğitim örneğine,
  eğitimde görülmesine izin verilen dönüşümlerle üretilmiş 15.363 örnek eklenir.

### 5.2 Yerel dil modeli

Dil modeli olarak `Qwen/Qwen2.5-0.5B-Instruct` kullanılır. Model bu bilgisayarda çalışır; adresler hiçbir dış hizmete gönderilmez.
İki ayrı kullanım denenmiştir:

- **Gömme + Lojistik Regresyon.** Adres modele verilir, son katmandaki gizli durumların ortalaması alınarak sabit
  uzunlukta bir vektör elde edilir ve bu vektör üzerinde bir Lojistik Regresyon eğitilir (çapraz doğrulama PR-AUC
  0,9722). Dil modelinin kendisi eğitilmez.
- **İstemle sınıflandırma.** Modele adres gösterilip "oltalama mı" diye sorulur (sıfır örnekli) veya birkaç örnekle
  birlikte sorulur (az örnekli). Bu yol belirgin biçimde başarısız olmuştur (normal test PR-AUC: sıfır örnekli
  0,546, az örnekli 0,422; hesap süresi nedeniyle test kümelerinin birer alt örnekleminde ölçülmüştür).
  Küçük bir dil modeli hazır bilgisiyle oltalama adresini tanıyamıyor; ama iç temsilleri, üzerine basit bir
  sınıflandırıcı eğitildiğinde çok bilgilendirici.

### 5.3 Aday sistemler

| Aday | Nasıl puanlar | Dil modeli ne zaman çalışır |
|---|---|---|
| Özellik tabanlı model | Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | Hiç |
| LLM tabanlı model | LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | Her istekte |
| Kademeli yapı | Özellik modelinin puanı 4,3 ile 93,7 arasındaysa (kararsız bölge) dil modeline sorulur | Ölçümde isteklerin %37 kadarında |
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
| Lojistik Regresyon | %53,2 | %88,3 | %58,0 | %44,3 | %49,6 | %68,8 | %67,8 |
| Gradyan artırmalı ağaçlar (LightGBM) | %77,2 | %76,7 | %86,9 | %58,4 | %65,1 | %84,3 | %76,5 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | %77,1 | %99,4 | %90,1 | %72,3 | %70,4 | %85,1 | %88,5 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | %78,5 | %94,5 | %86,1 | %63,3 | %64,4 | %95,7 | %80,6 |
| Kademeli (özellik → belirsizse LLM) | %83,1 | %99,4 | %92,2 | %74,1 | %72,1 | %95,5 | %90,4 |
| **Birleşik (özellik + LLM, logit ortalaması)** | %85,9 | %99,1 | %93,9 | %78,3 | %75,4 | %95,8 | %91,9 |

## 7. Eşik belirleme ve sistem seçimi

**Eşikler yalnızca doğrulama kümesinde belirlenir.** Doğrulama kümesi küçük olduğundan, orada tam %1 yanlış
pozitif veren bir eşik testte kolayca %1'in üzerine çıkar. Bu yüzden güvenlik payı bırakılır: doğrulama kümesi
kayıtlı alan adı düzeyinde 500 kez yeniden örneklenir ve yanlış pozitif oranının %95'lik üst sınırı hedefi
aşmayan en küçük eşik seçilir.

| Eşik | Hedef yanlış pozitif oranı | Değer (birleşik yapı) |
|---|---|---|
| Orta risk | ≤ %5 | 46,3 |
| Yüksek risk | ≤ %1 | 82,0 |

Güvenlik payı olmasaydı yüksek risk eşiği 78,0 olur ve testte yanlış pozitif oranı %1,15 çıkardı
(hedef aşılırdı); pay ile %0,87 ölçülmüştür.

**Seçim kuralı:** p95 gecikme sınırını sağlayan adaylar arasında doğrulama kümesinin normal ve birleşik saldırı uygulanmış hallerindeki ortalama PR-AUC'si en yüksek olan; fark 0,002'den küçükse daha basit olan. Test kümeleri seçimde kullanılmaz.

| Aday | Seçim puanı (doğrulama) | PR-AUC normal | PR-AUC zamansal | PR-AUC saldırı | Duyarlılık | Yanlış pozitif | Ortanca / p95 (ms) | Dil modeli çağrısı |
|---|---|---|---|---|---|---|---|---|
| Özellik tabanlı model | 0,9592 | 0,953 | 0,927 | 0,979 | %77,1 | %0,60 | 13,7 / 14,5 | %0 |
| LLM tabanlı model | 0,9739 | 0,972 | 0,962 | 0,980 | %78,5 | %0,72 | 70,5 / 112,0 | %100 |
| Kademeli yapı | 0,9798 | 0,971 | 0,964 | 0,987 | %83,1 | %0,71 | 21,6 / 114,3 | %37 |
| **Birleşik yapı (seçilen)** | 0,9818 | 0,977 | 0,971 | 0,990 | %85,9 | %0,87 | 88,8 / 117,1 | %100 |

## 8. Sonuçlar

Değerler 200 yeniden örneklemenin ortalamasıdır; köşeli parantez içinde %95 güven aralığı verilmiştir.
Kesinlik, duyarlılık, F1 ve yanlış pozitif oranı her modelin kendi yüksek risk eşiğinde ölçülmüştür.

### Normal test

| Model | Kesinlik | Duyarlılık | F1 | PR-AUC | ROC-AUC | Yanlış pozitif oranı |
|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,973 [0,965–0,983] | 0,532 [0,513–0,548] | 0,688 [0,673–0,702] | 0,931 [0,923–0,938] | 0,967 [0,963–0,971] | 0,005 [0,004–0,007] |
| Rastgele Orman | 0,989 [0,985–0,994] | 0,709 [0,690–0,727] | 0,826 [0,812–0,838] | 0,952 [0,945–0,956] | 0,971 [0,967–0,975] | 0,003 [0,002–0,004] |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,976 [0,968–0,982] | 0,772 [0,755–0,787] | 0,862 [0,850–0,872] | 0,954 [0,948–0,959] | 0,971 [0,967–0,975] | 0,007 [0,005–0,009] |
| Lojistik Regresyon + saldırı eğitimi | 0,982 [0,974–0,989] | 0,527 [0,510–0,545] | 0,686 [0,671–0,701] | 0,934 [0,927–0,941] | 0,968 [0,964–0,971] | 0,004 [0,002–0,005] |
| Rastgele Orman + saldırı eğitimi | 0,987 [0,983–0,992] | 0,714 [0,700–0,730] | 0,829 [0,818–0,841] | 0,951 [0,946–0,956] | 0,970 [0,966–0,973] | 0,003 [0,002–0,005] |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,980 [0,975–0,985] | 0,771 [0,753–0,785] | 0,863 [0,851–0,872] | 0,953 [0,949–0,959] | 0,971 [0,967–0,975] | 0,006 [0,004–0,008] |
| LLM gömmeleri + Lojistik Regresyon | 0,973 [0,966–0,978] | 0,819 [0,805–0,835] | 0,889 [0,880–0,899] | 0,975 [0,971–0,978] | 0,989 [0,987–0,990] | 0,008 [0,007–0,011] |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,976 [0,969–0,982] | 0,786 [0,770–0,802] | 0,871 [0,859–0,881] | 0,972 [0,968–0,975] | 0,987 [0,985–0,989] | 0,007 [0,005–0,009] |
| Kademeli (özellik → belirsizse LLM) | 0,978 [0,972–0,982] | 0,831 [0,819–0,844] | 0,899 [0,891–0,906] | 0,971 [0,967–0,974] | 0,981 [0,978–0,984] | 0,007 [0,005–0,009] |
| **Birleşik (özellik + LLM, logit ortalaması)** | 0,973 [0,967–0,979] | 0,859 [0,848–0,873] | 0,912 [0,905–0,921] | 0,977 [0,974–0,980] | 0,988 [0,986–0,990] | 0,009 [0,007–0,011] |
| LLM sıfır örnekli istem | 0,675 [0,555–0,778] | 0,054 [0,039–0,070] | 0,099 [0,072–0,128] | 0,550 [0,507–0,593] | 0,781 [0,764–0,798] | 0,009 [0,006–0,014] |
| LLM az örnekli istem | 0,467 [0,333–0,616] | 0,023 [0,014–0,034] | 0,043 [0,027–0,065] | 0,426 [0,394–0,461] | 0,682 [0,662–0,702] | 0,010 [0,006–0,014] |

### Zamansal test

| Model | Kesinlik | Duyarlılık | F1 | PR-AUC | ROC-AUC | Yanlış pozitif oranı |
|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,965 [0,954–0,975] | 0,477 [0,457–0,497] | 0,639 [0,619–0,656] | 0,903 [0,892–0,912] | 0,955 [0,949–0,960] | 0,005 [0,004–0,007] |
| Rastgele Orman | 0,984 [0,976–0,990] | 0,543 [0,524–0,564] | 0,700 [0,683–0,717] | 0,921 [0,914–0,929] | 0,964 [0,961–0,968] | 0,003 [0,002–0,004] |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,965 [0,955–0,974] | 0,621 [0,604–0,641] | 0,756 [0,741–0,770] | 0,925 [0,916–0,932] | 0,965 [0,961–0,969] | 0,007 [0,005–0,009] |
| Lojistik Regresyon + saldırı eğitimi | 0,976 [0,968–0,985] | 0,482 [0,462–0,505] | 0,645 [0,628–0,665] | 0,907 [0,898–0,916] | 0,956 [0,952–0,961] | 0,004 [0,002–0,005] |
| Rastgele Orman + saldırı eğitimi | 0,981 [0,972–0,988] | 0,571 [0,548–0,594] | 0,722 [0,703–0,741] | 0,926 [0,917–0,934] | 0,967 [0,963–0,971] | 0,003 [0,002–0,005] |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,971 [0,962–0,979] | 0,635 [0,614–0,655] | 0,768 [0,752–0,782] | 0,927 [0,919–0,934] | 0,969 [0,965–0,972] | 0,006 [0,004–0,008] |
| LLM gömmeleri + Lojistik Regresyon | 0,966 [0,956–0,976] | 0,761 [0,739–0,776] | 0,851 [0,836–0,861] | 0,964 [0,959–0,968] | 0,987 [0,985–0,989] | 0,008 [0,006–0,011] |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,970 [0,960–0,978] | 0,733 [0,714–0,750] | 0,835 [0,820–0,847] | 0,962 [0,956–0,967] | 0,986 [0,984–0,988] | 0,007 [0,005–0,009] |
| Kademeli (özellik → belirsizse LLM) | 0,971 [0,963–0,979] | 0,763 [0,747–0,780] | 0,855 [0,843–0,865] | 0,964 [0,959–0,968] | 0,986 [0,984–0,988] | 0,007 [0,005–0,009] |
| **Birleşik (özellik + LLM, logit ortalaması)** | 0,967 [0,959–0,974] | 0,803 [0,786–0,820] | 0,877 [0,865–0,888] | 0,971 [0,967–0,975] | 0,990 [0,988–0,991] | 0,009 [0,007–0,011] |
| LLM sıfır örnekli istem | 0,370 [0,226–0,511] | 0,022 [0,012–0,032] | 0,041 [0,023–0,060] | 0,480 [0,448–0,512] | 0,797 [0,780–0,813] | 0,011 [0,007–0,016] |
| LLM az örnekli istem | 0,139 [0,000–0,273] | 0,004 [0,000–0,009] | 0,008 [0,000–0,017] | 0,317 [0,294–0,340] | 0,678 [0,660–0,694] | 0,008 [0,005–0,012] |

### Karışıklık matrisi (birleşik yapı, normal test)

|  | Tahmin: yüksek risk | Tahmin: yüksek risk değil |
|---|---|---|
| **Gerçek: oltalama** | 2.300 (doğru alarm) | 377 (kaçırılan) |
| **Gerçek: meşru** | 63 (yanlış alarm) | 7.151 (doğru) |

### Gecikme

Süreç içi ölçüm, açıklama üretimi dahil, sistem başına 300 istek. Deney makinesi: NVIDIA RTX 4050 Laptop GPU (6 GB).

| Sistem | Ortanca (ms) | p95 (ms) | Ortalama (ms) | Dil modeli çağrı oranı |
|---|---|---|---|---|
| Özellik tabanlı model | 13,7 | 14,5 | 14,0 | %0 |
| LLM tabanlı model | 70,5 | 112,0 | 77,1 | %100 |
| Kademeli yapı | 21,6 | 114,3 | 45,1 | %37 |
| Birleşik yapı | 88,8 | 117,1 | 89,0 | %100 |

HTTP üzerinden uçtan uca (birleşik yapı): ortanca 99,2 ms, p95 133,0 ms; servis belleği yaklaşık
2594 MB.

Ayrıntılı tablolar, eğriler ve yorumlar: [`reports/deney_raporu.md`](reports/deney_raporu.md).

## 9. Derin analiz bulguları

`python -m phishdet.analysis` test verisinde ek ölçümler yapar. Hiçbir eşik veya seçim kararı bu bulgulara göre
verilmemiştir; amaç modelin nerede ve neden yanıldığını anlamaktır.

**Kaçırılan oltalama adreslerinin çoğu adres metninden anlaşılamıyor.** Kaçırılan 377 adresin
276 tanesinde (%73,2) adres metninde bilinen hiçbir risk işareti yok. Bunlar çoğunlukla olağan
görünen veya ele geçirilmiş sitelerde barınan sayfalardır. Bu, yalnızca adres metnine bakan yöntemin yapısal
sınırıdır.

**Yanlış alarmlar belirli adres türlerinde yoğunlaşıyor.** Toplam 63 yanlış alarm var. Dilimlere göre
sonuçlar (meşru örneği az olan dilimlerde oranlar güvenilir değildir):

| Dilim türü | Dilim | Meşru örnek | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|
| Üst düzey alan adı türü | Yaygın (com, org, net...) | 4.700 | %83,4 | %0,72 |
| Üst düzey alan adı türü | Ülke kodlu | 2.280 | %68,8 | %0,92 |
| Üst düzey alan adı türü | Kötüye kullanımı sık | 74 | %97,6 | %5,41 |
| Üst düzey alan adı türü | Diğer | 160 | %86,7 | %2,50 |
| Protokol | https | 7.139 | %85,5 | %0,77 |
| Protokol | http | 75 | %89,9 | %10,67 |
| Adres uzunluğu (karakter) | 30-59 | 3.726 | %86,3 | %0,54 |
| Adres uzunluğu (karakter) | 30'dan kısa | 2.104 | %75,8 | %0,71 |
| Adres uzunluğu (karakter) | 60-99 | 1.051 | %94,9 | %2,09 |
| Adres uzunluğu (karakter) | 100 ve üstü | 333 | %92,2 | %1,80 |
| Alt alan adı | Yok (veya yalnız www) | 6.317 | %85,8 | %0,66 |
| Alt alan adı | 1 katman | 880 | %84,7 | %2,05 |
| Alt alan adı | 2 ve üstü | 17 | %92,7 | %17,65 |
| Yol | Yolu var | 5.683 | %78,6 | %0,83 |
| Yol | Yalnız ana sayfa | 1.531 | %91,3 | %1,05 |

**Puan bir olasılık gibi okunmamalı.** Brier puanı 0,0341, beklenen kalibrasyon hatası 0,0291 (Lojistik Regresyon
için 0,0691 ve 0,0791). Orta puan aralıklarında model riski olduğundan büyük gösterir; puan, eşiklerle
birlikte bir sıralama ölçüsü olarak yorumlanmalıdır.

**En çok işe yarayan özellik grubu “Uzunluk ve sayımlar”.** Çıkarıldığında normal testte PR-AUC −0,0288 değişir.
Tablo, özellik modeli her seferinde bir grup çıkarılarak yeniden eğitildiğinde PR-AUC'nin ne kadar değiştiğini gösterir:

| Çıkarılan grup | Özellik sayısı | Fark (normal test) | Fark (zamansal test) | Fark (saldırı testi) |
|---|---|---|---|---|
| Uzunluk ve sayımlar | 13 | −0,0288 | −0,0202 | −0,0075 |
| Alan adı yapısı | 6 | −0,0133 | −0,0229 | −0,0035 |
| Kelime ve marka | 3 | −0,0008 | −0,0018 | +0,0001 |
| Karakter oyunları | 4 | −0,0012 | −0,0004 | −0,0090 |
| Entropi | 2 | +0,0005 | +0,0018 | −0,0011 |
| Üst düzey alan adı | 4 | −0,0035 | −0,0248 | −0,0015 |
| Protokol ve adres biçimi | 6 | −0,0045 | −0,0011 | −0,0023 |

**Daha fazla veri hâlâ işe yarıyor.** Eğitim verisinin %50 kadarından tamamına çıkmak normal testte PR-AUC'yi
+0,0090 değiştirir:

| Eğitim verisi | Örnek | PR-AUC normal | PR-AUC zamansal |
|---|---|---|---|
| %5 | 1.612 | 0,9138 | 0,8887 |
| %10 | 3.493 | 0,9302 | 0,9011 |
| %25 | 8.904 | 0,9431 | 0,9135 |
| %50 | 17.554 | 0,9446 | 0,9119 |
| %100 | 34.523 | 0,9535 | 0,9250 |

**İki model farklı adresleri yakalıyor.** Özellik modeli ile dil modeli test adreslerinin %94,7 kadarında aynı
kararı verir; 448 oltalama adresini ise yalnızca biri yakalar (205 özellik modeli, 243 dil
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

uyarı bulgusu üretilir ve model puanı düşük olsa bile düzey **en az Orta risk** gösterilir. Puan değiştirilmez;
panelde ve API yanıtında (`kural_korumasi`) kuralın devreye girdiği açıkça belirtilir.

Bu kuralın test verisindeki etkisi ölçülmüştür: normal testteki 7.214 meşru adresin 0 tanesi,
2.677 oltalama adresinin 0 tanesi kurala uymaktadır (zamansal testte 0 oltalama adresi).
Yani kural, ölçülen yanlış alarm oranını değiştirmemektedir; ancak test verisinde bu türden örnek bulunmadığı için
**yararı da ölçülememiştir**. Kural, verinin kapsamadığı bilinen bir saldırı kalıbına karşı elle eklenmiş bir
güvencedir ve yalnızca listesindeki kurumları tanır.

Ortalama mutlak SHAP değerine göre en etkili on özellik:

| Sıra | Özellik | Ortalama mutlak katkı |
|---|---|---|
| 1 | www öneki (`has_www`) | 1,356 |
| 2 | Ana bilgisayar adı uzunluğu (`host_length`) | 0,845 |
| 3 | Yol uzunluğu (`path_length`) | 0,491 |
| 4 | Ana bilgisayar adı karakter entropisi (`host_entropy`) | 0,481 |
| 5 | URL karakter entropisi (`url_entropy`) | 0,354 |
| 6 | Kayıtlı alan adı uzunluğu (`domain_length`) | 0,344 |
| 7 | Rakam oranı (`digit_ratio`) | 0,343 |
| 8 | Yaygın üst düzey alan adı (com, org, net...) (`tld_is_legacy`) | 0,340 |
| 9 | Alt alan adı derinliği (`subdomain_depth`) | 0,294 |
| 10 | Tire sayısı (`num_hyphens`) | 0,292 |

## 11. Kurulum

Gereksinimler: Windows 10 veya 11, Python 3.12. Dil modeli için NVIDIA GPU önerilir; GPU yoksa CPU'da da
çalışır, yalnızca daha yavaştır.

```powershell
cd oltalama-tespit
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
# GPU'lu PyTorch (CUDA 12.4). GPU yoksa: .venv\Scripts\python -m pip install torch
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu124
```

Dil modeli ilk kullanımda Hugging Face'ten indirilir (yaklaşık 1 GB). İndirme klasörünü proje içine almak için:

```powershell
$env:HF_HOME = "$PWD\.cache\hf"
```

Depoda eğitilmiş modeller hazır gelir (`models/1.0.0+veri.2026-12-19/`); servisi çalıştırmak için yeniden eğitim gerekmez.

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
& $py -m phishdet.data.prepare data\raw\<tarih>         # temizleme + bölmeler + stats.json
& $py -m phishdet.train <tarih>                         # modeller + puanlar (dil modeli olmadan: --skip-llm)
& $py -m phishdet.evaluate "1.0.0+veri.<tarih>"         # ölçütler, eşikler, gecikme, seçim, deney raporu
& $py -m phishdet.analysis "1.0.0+veri.<tarih>"         # derin analiz
& $py -m phishdet.report "1.0.0+veri.<tarih>"           # raporu derin analiz bölümüyle yeniden üretir
& $py scripts\make_notebooks.py "1.0.0+veri.<tarih>"    # not defterlerini üretir ve çalıştırır
& $py scripts\readme_uret.py "1.0.0+veri.<tarih>"       # bu dosyayı güncel sayılarla yeniden yazar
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
(`1.0.0+veri.2026-12-19`). Kod, özellik şeması ve deney ayarları Git ile sürümlenir; ham veri ve büyük model dosyaları
`.gitignore` ile dışarıda tutulur, yalnızca servisin çalışması için gereken iki model dosyası depodadır.
PhishTank verisi sürekli değiştiği için bugün indirilen veriyle sayılar birebir aynı çıkmaz; bu depodaki
sonuçlar `2026-12-19` tarihli indirmeye aittir.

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
