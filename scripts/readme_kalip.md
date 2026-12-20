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
> yazılmıştır (model sürümü `{{surum}}`). Metni değiştirmek için `scripts/readme_kalip.md` düzenlenir.

## Bir bakışta

{{bakis}}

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

{{hedefler}}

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
2. **Özellik çıkarımı** (`phishdet/features.py`): adres metninden {{ozellik_sayisi}} sayısal özellik hesaplanır.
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
| Özellik çıkarımı | `phishdet/features.py` | {{ozellik_sayisi}} sözcüksel ve yapısal özellik |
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

{{kaynaklar}}

Özetlerin tamamı `data/raw/{{veri_surumu}}/manifest.json` dosyasındadır; aynı dosyalar indirilirse özetler eşleşir.

- **PhishTank**, topluluk tarafından doğrulanmış ve bildirim anında çevrimiçi olan oltalama adreslerini verir.
- **Tranco**, en çok ziyaret edilen sitelerin araştırma amaçlı sıralamasıdır ve yalnızca alan adı içerir.
{{veri_tr}}
Meşru sınıfı yalnızca alan adlarından kurmak ciddi bir yanlılık üretir: oltalama örneklerinin hepsinde yol ve
sorgu varken meşru örneklerde hiç olmaz ve model "yolu olan adres oltalamadır" kısa yolunu öğrenir. Bunu
önlemek için `phishdet/data/crawl_benign.py` Tranco'daki sitelerin ana sayfalarına birer istek atar ve aynı
kayıtlı alan adına giden bağlantıları toplar ({{crawl_denenen}} alan adı denenmiş, {{crawl_basarili}} tanesinden yanıt
alınmış, alan adı başına en fazla {{crawl_sinir}} adres olmak üzere {{crawl_url}} adres toplanmıştır). Yalnızca meşru siteler ziyaret edilir; **oltalama sayfaları hiçbir
aşamada ziyaret edilmez**.

### 3.2 Temizleme

{{temizleme}}

Aynı kayıtlı alan adından gelen çok sayıda oltalama adresi (ücretsiz barındırma hizmetleri gibi) veriyi tek bir
alan adının kalıbına boğmasın diye alan adı başına örnek sayısı sınırlandırılmıştır.

### 3.3 Bölmeler

{{bolmeler}}

- **Sızıntı yok.** Her kayıtlı alan adı tek bir bölmede yer alır; model, testte gördüğü bir alan adını eğitimde
  görmemiştir. Bu yapılmazsa aynı sitenin farklı sayfaları eğitim ve teste dağılır ve başarı olduğundan yüksek ölçülür.
- **Zamansal test.** PhishTank'e {{zaman_kesim}} (UTC) anından sonra bildirilen {{zaman_toplam}} oltalama
  kaydından, alan adı eğitimde hiç görülmemiş {{zaman_gorulmemis}} tanesi ayrılmıştır. Bu küme, modelin
  kendisinden sonra ortaya çıkan saldırılardaki başarısını ölçer.{{zaman_usom}}
- Rastgelelik gerektiren bütün adımlar sabit tohumla ({{tohum}}) çalışır.

## 4. Özellik çıkarımı

Her adres için {{ozellik_sayisi}} özellik hesaplanır. Hiçbiri ağ isteği gerektirmez; WHOIS, DNS veya sayfa içeriği
kullanılmaz. Özellik şeması model ile birlikte sürümlenir (`models/<sürüm>/meta.json`).

{{ozellikler}}

Yardımcı sözlükler: {{marka}} marka adı, {{kelime}} şüpheli kelime (login, verify, secure gibi), kötüye kullanımı sık
{{kotu_tld}} üst düzey alan adı, {{kisaltici}} bağlantı kısaltma hizmeti ve Latin harflerine benzeyen Unicode karakter
tablosu. "Gizlenmiş şüpheli kelime" özelliği, `l0g1n` gibi harf yerine rakam yazılmış kelimeleri çözerek arar;
"marka alan adının dışında" özelliği, marka adının kayıtlı alan adında değil alt alan adında veya yolda geçtiği
durumu yakalar (`paypal.com.ornek.xyz` gibi).

Model hattındaki özellik seçimi, eğitim verisinde hiç değişmeyen sütunları eler{{elenen}}.

## 5. Modeller

### 5.1 Özellik tabanlı modeller

{{modeller}}

- **Lojistik Regresyon** açıklanabilir temel modeldir; diğer her şeyin onu geçmesi beklenir.
- **Rastgele Orman** ve **LightGBM** özellikler arasındaki etkileşimleri öğrenir. Çapraz doğrulamada en iyi sonucu
  LightGBM vermiştir.
- Her modelin bir de **saldırı eğitimi** uygulanmış hali vardır (`_adv`): {{egitim_ornek}} özgün eğitim örneğine,
  eğitimde görülmesine izin verilen dönüşümlerle üretilmiş {{arttirma}} örnek eklenir.

### 5.2 Yerel dil modeli

Dil modeli olarak `{{llm}}` kullanılır. Model bu bilgisayarda çalışır; adresler hiçbir dış hizmete gönderilmez.
İki ayrı kullanım denenmiştir:

- **Gömme + Lojistik Regresyon.** Adres modele verilir, son katmandaki gizli durumların ortalaması alınarak sabit
  uzunlukta bir vektör elde edilir ve bu vektör üzerinde bir Lojistik Regresyon eğitilir (çapraz doğrulama PR-AUC
  {{llm_cv}}). Dil modelinin kendisi eğitilmez.
- **İstemle sınıflandırma.** Modele adres gösterilip "oltalama mı" diye sorulur (sıfır örnekli) veya birkaç örnekle
  birlikte sorulur (az örnekli). Bu yol belirgin biçimde başarısız olmuştur (normal test PR-AUC: sıfır örnekli
  {{sifir}}, az örnekli {{az}}; hesap süresi nedeniyle test kümelerinin birer alt örnekleminde ölçülmüştür).
  Küçük bir dil modeli hazır bilgisiyle oltalama adresini tanıyamıyor; ama iç temsilleri, üzerine basit bir
  sınıflandırıcı eğitildiğinde çok bilgilendirici.

### 5.3 Aday sistemler

{{adaylar}}

## 6. Saldırıya dayanıklılık

Saldırgan adresi insan gözüne aynı, modele farklı gösterecek biçimde değiştirebilir. `phishdet/adversarial.py`
bu yöntemleri yalnızca **metin üzerinde** uygular; üretilen adresler ziyaret edilmez.

{{donusumler}}

Harf-rakam değiştirme bilerek eğitimin dışında tutulmuştur: modelin **hiç görmediği** bir kaçınma yöntemine karşı
ne yaptığını ölçer. Kısaltma bir kaçınma değil bilgi kaybıdır; hedef adres görünmediği için model puanı ne
olursa olsun sonuç **Belirsiz** gösterilir.

Sabit yüksek risk eşiğinde yakalanan oltalama adresi oranı (duyarlılık). "Temiz" sütunu aynı adreslerin
dönüşüm uygulanmamış halidir:

{{dayaniklilik}}

## 7. Eşik belirleme ve sistem seçimi

**Eşikler yalnızca doğrulama kümesinde belirlenir.** Doğrulama kümesi küçük olduğundan, orada tam %1 yanlış
pozitif veren bir eşik testte kolayca %1'in üzerine çıkar. Bu yüzden güvenlik payı bırakılır: doğrulama kümesi
kayıtlı alan adı düzeyinde {{boot}} kez yeniden örneklenir ve yanlış pozitif oranının %{{guven}}'lik üst sınırı hedefi
aşmayan en küçük eşik seçilir.

{{esikler}}

Güvenlik payı olmasaydı yüksek risk eşiği {{paysiz_esik}} olur ve testte yanlış pozitif oranı {{paysiz_fpr}} çıkardı
({{paysiz_yorum}}); pay ile {{fpr}} ölçülmüştür.

**Seçim kuralı:** {{secim_kurali}}

{{aday_sonuc}}

## 8. Sonuçlar

Değerler {{n_boot}} yeniden örneklemenin ortalamasıdır; köşeli parantez içinde %95 güven aralığı verilmiştir.
Kesinlik, duyarlılık, F1 ve yanlış pozitif oranı her modelin kendi yüksek risk eşiğinde ölçülmüştür.

### Normal test

{{sonuc_test}}

### Zamansal test

{{sonuc_zamansal}}

### Karışıklık matrisi ({{secilen_kucuk}}, normal test)

{{karisiklik}}

### Gecikme

Süreç içi ölçüm, açıklama üretimi dahil, sistem başına {{gecikme_n}} istek. Deney makinesi: NVIDIA RTX 4050 Laptop GPU (6 GB).

{{gecikme}}

HTTP üzerinden uçtan uca ({{secilen_kucuk}}): ortanca {{api_ortanca}} ms, p95 {{api_p95}} ms; servis belleği yaklaşık
{{api_bellek}} MB.

Ayrıntılı tablolar, eğriler ve yorumlar: [`reports/deney_raporu.md`](reports/deney_raporu.md).

### Kaynağa göre sonuçlar ve Türkiye verisinin etkisi

Seçilen sistemin normal testteki sonuçları, adresin geldiği kaynağa göre:

{{kaynak_tablosu}}

Projenin ilk modeli (`{{onceki_surum}}`) yalnızca PhishTank ve Tranco verisiyle eğitilmişti ve `mhrs.gov.com` gibi
Türkiye'ye özgü taklitlere çok düşük puan veriyordu. Eğitim verisine USOM kayıtları ve .tr uzantılı meşru siteler
eklendikten sonra iki model, yeni test kümesinden kaynak başına en çok 1.500 adres üzerinde karşılaştırılmıştır:

{{surum_tablosu}}

{{surum_alt}}

Okurken dikkat: USOM kayıtlarının çoğu yalın alan adıdır, yani model bu kaynaktan yol ve sorgu kalıbı değil alan adı
kalıbı öğrenmiştir. Önceki modelin eğitiminde bu kaynaktan hiç örnek olmadığı için farkın bir bölümü, kaynağın yazım
alışkanlıklarının öğrenilmesinden gelir.

## 9. Derin analiz bulguları

`python -m phishdet.analysis` test verisinde ek ölçümler yapar. Hiçbir eşik veya seçim kararı bu bulgulara göre
verilmemiştir; amaç modelin nerede ve neden yanıldığını anlamaktır.

**Kaçırılan oltalama adreslerinin çoğu adres metninden anlaşılamıyor.** Kaçırılan {{fn_toplam}} adresin
{{fn_isaretsiz}} tanesinde ({{fn_pay}}) adres metninde bilinen hiçbir risk işareti yok. Bunlar çoğunlukla olağan
görünen veya ele geçirilmiş sitelerde barınan sayfalardır. Bu, yalnızca adres metnine bakan yöntemin yapısal
sınırıdır.

**Yanlış alarmlar belirli adres türlerinde yoğunlaşıyor.** Toplam {{fp_toplam}} yanlış alarm var. Dilimlere göre
sonuçlar (meşru örneği az olan dilimlerde oranlar güvenilir değildir):

{{dilimler}}

**Puan bir olasılık gibi okunmamalı.** Brier puanı {{brier}}, beklenen kalibrasyon hatası {{ece}} (Lojistik Regresyon
için {{lr_brier}} ve {{lr_ece}}). Orta puan aralıklarında model riski olduğundan büyük gösterir; puan, eşiklerle
birlikte bir sıralama ölçüsü olarak yorumlanmalıdır.

**En çok işe yarayan özellik grubu “{{en_grup}}”.** Çıkarıldığında normal testte PR-AUC {{en_grup_fark}} değişir.
Tablo, özellik modeli her seferinde bir grup çıkarılarak yeniden eğitildiğinde PR-AUC'nin ne kadar değiştiğini gösterir:

{{cikarma}}

**Daha fazla veri hâlâ işe yarıyor.** Eğitim verisinin {{veri_oran}} kadarından tamamına çıkmak normal testte PR-AUC'yi
{{veri_kazanc}} değiştirir:

{{ogrenme}}

**İki model farklı adresleri yakalıyor.** Özellik modeli ile dil modeli test adreslerinin {{uyum}} kadarında aynı
kararı verir; {{tek_model}} oltalama adresini ise yalnızca biri yakalar ({{tek_ozellik}} özellik modeli, {{tek_dil}} dil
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

Bu kuralın test verisindeki etkisi ölçülmüştür: normal testteki {{kk_mesru}} meşru adresin {{kk_mesru_uyan}} tanesi,
{{kk_olta}} oltalama adresinin {{kk_olta_uyan}} tanesi kurala uymaktadır (zamansal testte {{kk_zaman_uyan}} oltalama adresi).
Yani kural, ölçülen yanlış alarm oranını değiştirmemektedir; ancak test verisinde bu türden örnek çok az olduğu için
**yararı da güvenilir biçimde ölçülememiştir**. Kural, verinin kapsamadığı bilinen bir saldırı kalıbına karşı elle eklenmiş bir
güvencedir ve yalnızca listesindeki kurumları tanır.

Ortalama mutlak SHAP değerine göre en etkili on özellik:

{{shap}}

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

Deneylerde seçilen sistem {{secilen_kucuk}} olup GPU ile ölçülmüştür. GPU'suz sunucuda dil modeline giden isteklerin
gecikmesi {{p95_hedef}} ms hedefinin üzerindedir (geliştirme makinesinde 2 çekirdekle 230–290 ms); güncel değer panelin
**Kullanım** sekmesinde görünür. **Docker imajı henüz derlenip denenmemiştir** ve servis henüz canlıya alınmamıştır.

## 18. Deneyleri baştan üretme

```powershell
$py = ".venv\Scripts\python"
& $py -m phishdet.data.download                         # data/raw/<tarih>/ + manifest.json (SHA-256)
& $py -m phishdet.data.crawl_benign data\raw\<tarih>    # Tranco ana sayfalarından meşru tam adresler
& $py -m phishdet.data.download_tr --version <yeni tarih> --base <tarih>   # USOM oltalama kayıtları + .tr meşru siteler
& $py -m phishdet.data.prepare data\raw\<tarih>         # temizleme + bölmeler + stats.json
& $py -m phishdet.train <tarih>                         # modeller + puanlar (dil modeli olmadan: --skip-llm)
& $py -m phishdet.evaluate "{{paket_surumu}}+veri.<tarih>"         # ölçütler, eşikler, gecikme, seçim, deney raporu
& $py -m phishdet.analysis "{{paket_surumu}}+veri.<tarih>" --onceki "<önceki sürüm>"   # derin analiz (+ önceki modelle karşılaştırma)
& $py -m phishdet.report "{{paket_surumu}}+veri.<tarih>"           # raporu derin analiz bölümüyle yeniden üretir
& $py scripts\make_notebooks.py "{{paket_surumu}}+veri.<tarih>"    # not defterlerini üretir ve çalıştırır
& $py scripts\readme_uret.py "{{paket_surumu}}+veri.<tarih>"       # bu dosyayı güncel sayılarla yeniden yazar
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
(`{{surum}}`). Kod, özellik şeması ve deney ayarları Git ile sürümlenir; ham veri ve büyük model dosyaları
`.gitignore` ile dışarıda tutulur, yalnızca servisin çalışması için gereken iki model dosyası depodadır.
PhishTank verisi sürekli değiştiği için bugün indirilen veriyle sayılar birebir aynı çıkmaz; bu depodaki
sonuçlar `{{veri_surumu}}` tarihli indirmeye aittir.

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
| [{{llm}}](https://huggingface.co/{{llm}}) | Yerel dil modeli |
| scikit-learn, LightGBM (Ke ve ark., 2017) | Sınıflandırıcılar |
| SHAP (Lundberg ve Lee, 2017) | Özellik katkıları |
| Transformers, PyTorch | Dil modelinin çalıştırılması |
| FastAPI, Uvicorn | REST servisi |
| tldextract (Public Suffix List) | Kayıtlı alan adının bulunması |
| Atkinson Hyperlegible Next ve Mono (SIL Open Font License) | Panel yazı tipi; benzer karakterleri ayırt etmek için tasarlanmıştır |

Veri kaynaklarının ve modellerin kendi kullanım koşulları geçerlidir. Bu depo ham veriyi yeniden dağıtmaz;
yalnızca indirme betiğini ve özet değerlerini içerir.
