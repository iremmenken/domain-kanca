# Deney Raporu – Oltalama URL Tespiti

Model sürümü: `1.1.0+veri.2026-12-20` · Veri sürümü: `2026-12-20` · Oluşturma: 2026-12-20T20:45:50+00:00 (UTC)

Bu rapor `python -m phishdet.evaluate` tarafından ölçüm sonuçlarından otomatik üretilir; tablolardaki değerler bootstrap ortalaması ve köşeli parantez içinde %95 güven aralığıdır (200 yeniden örnekleme).

## 1. Özet

- **Seçilen sistem:** birleşik yapı (puan modeli: Birleşik (özellik + LLM, logit ortalaması)).
- **Normal test:** PR-AUC 0,984, duyarlılık %86,1, yanlış pozitif oranı %1,13.
- **Zamansal test:** PR-AUC 0,979, duyarlılık %83,7.
- **Birleşik saldırı testi:** PR-AUC 0,992, duyarlılık %92,5.
- **Gecikme (süreç içi, açıklama dahil):** ortanca 89,6 ms, p95 116,4 ms.

### Başarı ölçütleri

| Ölçüt | Hedef | Gerçekleşen | Durum |
|---|---|---|---|
| Temel modele (Lojistik Regresyon) göre daha yüksek PR-AUC (normal test) | > 0,947 | 0,984 | Sağlandı |
| Yanlış pozitif oranı (normal test, yüksek risk eşiği) | ≤ %1 | %1,13 | Sağlanmadı |
| p95 gecikme (süreç içi) | ≤ 200 ms | 116,4 ms | Sağlandı |
| p95 gecikme (HTTP uçtan uca) | ≤ 200 ms | 104,0 ms | Sağlandı |

Öneri raporundaki "kabul edilebilir yanlış uyarı oranı" ve "düşük gecikme" ifadeleri bu çalışmada yukarıdaki sayısal hedeflerle somutlaştırılmıştır. Eşikler ve sistem seçimi yalnızca doğrulama kümesinde belirlenmiştir; test kümeleri yalnızca raporlama için kullanılmıştır.

## 2. Veri

| Kaynak | Dosya | İndirme zamanı (UTC) | SHA-256 (ilk 16) |
|---|---|---|---|
| http://data.phishtank.com/data/online-valid.csv | phishtank_online_valid.csv | 2026-12-19T23:02:02+00:00 | 425cfc3e56aa6dae |
| https://tranco-list.eu/top-1m.csv.zip | tranco_top1m.csv.zip | 2026-12-19T23:02:12+00:00 | 8ec80efad049f3f3 |
| https://siberguvenlik.gov.tr/api/address/index?connectiontype=PH | usom_phishing.csv | 2026-12-20T20:43:21+00:00 | c49682b58543b9b4 |

- **Oltalama:** PhishTank doğrulanmış ve çevrimiçi kayıtlar. Ham 41563, geçersiz 11, yinelenen 173, temiz 41379; kayıtlı alan adı başına en fazla 30 kayıt sınırından sonra 16150.
- **Meşru:** Tranco sıralamasının ilk 15000 alan adının ana sayfasına birer istek atılmış, 7528 alan adından aynı alan adına giden bağlantılar toplanmıştır (alan adı başına en fazla 8 bağlantı + ana sayfa). Ham 44299, temiz 41073. Tranco yalnızca alan adı verdiği için bu adım, modelin "yolu olan URL oltalamadır" kısa yolunu öğrenmesini önlemek üzere eklenmiştir. Oltalama sayfaları hiçbir aşamada ziyaret edilmemiştir.
- **Temizleme:** parça (#) ve izleme parametreleri (utm_*, fbclid, gclid vb.) atılır; şema ve ana bilgisayar küçük harfe çevrilir; http/https dışı, boşluk içeren veya 2048 karakterden uzun adresler geçersiz sayılır.
- **Bölme:** her kayıtlı alan adı tek bir bölmeye düşer (%70 eğitim, %10 doğrulama, %20 test). Zamansal test, PhishTank'e 2026-11-28 23:32:33+00:00 tarihinden sonra bildirilen en yeni %15'lik dilimdir (5405 kayıt); eğitim/doğrulamada görülen alan adları çıkarıldıktan sonra 5157 kayıt kalmıştır.

| Bölme | Toplam | Oltalama | Meşru | Kayıtlı alan adı |
|---|---|---|---|---|
| train | 59545 | 21436 | 38109 | 24508 |
| val | 8522 | 3111 | 5411 | 3514 |
| test | 17087 | 6078 | 11009 | 6986 |
| temporal_test | 16166 | 5157 | 11009 | 6489 |

## 3. Özellikler ve modeller

URL'den 38 düşük maliyetli özellik çıkarılır (uzunluklar, nokta/tire/rakam sayıları, IP kullanımı, alt alan adı derinliği, şüpheli kelimeler, punycode, benzer Unicode karakterleri, entropi, üst düzey alan adı türü vb.). Özellik seçimi (sabit ve 0,95'ten yüksek korelasyonlu özelliklerin elenmesi) model hattının bir adımıdır ve yalnızca eğitim verisinde hesaplanır. Hiperparametreler alan adı gruplu 3 katlı çapraz doğrulamayla (ölçüt: PR-AUC) seçilmiştir.

| Model | ÇD PR-AUC | Seçilen hiperparametreler | Elenen özellikler |
|---|---|---|---|
| Lojistik Regresyon | 0,9354 | C=0.03 | – |
| Rastgele Orman | 0,9555 | n_estimators=200, min_samples_leaf=3, max_features=sqrt, max_depth=None | – |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,9592 | subsample_freq=1, subsample=0.8, num_leaves=31, n_estimators=900, min_child_samples=50, learning_rate=0.03, colsample_bytree=0.7 | – |
| LLM gömmeleri + Lojistik Regresyon | 0,9759 | C=0.003 | – |

**LLM yolu.** `Qwen/Qwen2.5-0.5B-Instruct` modeli yerelde çalıştırılır; URL'ler üçüncü taraf bir hizmete gönderilmez. (a) Son katman gizli durumlarının ortalamasından elde edilen gömmeler üzerinde Lojistik Regresyon eğitilir. (b) Aynı model eğitimsiz olarak sıfır örnekli ve az örnekli (6 örnek) istemle sınanır; maliyet nedeniyle istem ölçümleri her kümenin sabit bir alt örnekleminde yapılır.

**Saldırı eğitimi.** "+ saldırı eğitimi" modelleri, eğitim kümesine şu dönüşümlerle üretilmiş 25269 kopya eklenerek eğitilmiştir: benzer unicode karakteri, gereksiz alt alan adı ekleme, belirteç doldurma, yüzde kodlama. Harf-rakam değiştirme dönüşümü eğitimde hiç kullanılmamış, yalnızca teste ayrılmıştır.

## 4. Sonuçlar

**Eşik kuralı.** Yüksek risk eşiği her model için yalnızca doğrulama kümesinde belirlenir. Doğrulama kümesi küçüktür ve aynı alan adından gelen meşru URL'ler birbirinden bağımsız değildir; eşiği doğrudan %99'luk yüzdelikten almak hedefi yeni veride kolayca aşar. Bu nedenle alan adları 500 kez yeniden örneklenir (kümeli bootstrap) ve eşik, yanlış pozitif oranının %95'lik üst sınırı %1 değerini aşmayacak biçimde seçilir. Karşılaştırma için: seçilen puan modelinde (Birleşik (özellik + LLM, logit ortalaması)) güvenlik payı olmayan eşikle normal testte yanlış pozitif oranı %1,31, duyarlılık %87,2 olurdu; güvenlik paylı eşikle yanlış pozitif oranı %1,13, duyarlılık %86,1 olmuştur.

### 4.1 Normal test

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
| Birleşik (özellik + LLM, logit ortalaması) | 0,977 [0,973–0,981] | 0,862 [0,853–0,870] | 0,916 [0,911–0,921] | 0,984 [0,982–0,985] | 0,989 [0,988–0,990] | 0,011 [0,009–0,013] |
| LLM sıfır örnekli istem | 0,531 [0,395–0,691] | 0,022 [0,014–0,031] | 0,042 [0,028–0,059] | 0,540 [0,507–0,570] | 0,726 [0,706–0,743] | 0,010 [0,007–0,015] |
| LLM az örnekli istem | 0,471 [0,303–0,636] | 0,015 [0,008–0,022] | 0,028 [0,016–0,043] | 0,475 [0,448–0,504] | 0,666 [0,646–0,684] | 0,009 [0,005–0,013] |

### 4.2 Zamansal test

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
| Birleşik (özellik + LLM, logit ortalaması) | 0,972 [0,968–0,977] | 0,837 [0,827–0,847] | 0,899 [0,894–0,905] | 0,979 [0,977–0,981] | 0,989 [0,988–0,990] | 0,011 [0,010–0,013] |
| LLM sıfır örnekli istem | 0,250 [0,115–0,400] | 0,007 [0,003–0,013] | 0,015 [0,006–0,025] | 0,495 [0,463–0,528] | 0,738 [0,719–0,755] | 0,010 [0,006–0,014] |
| LLM az örnekli istem | 0,186 [0,000–0,385] | 0,003 [0,000–0,007] | 0,007 [0,000–0,014] | 0,394 [0,371–0,421] | 0,644 [0,625–0,664] | 0,007 [0,003–0,010] |

![Kesinlik-duyarlılık eğrileri](figures/pr_egrileri.png)

### 4.3 Karışıklık matrisleri – Birleşik (özellik + LLM, logit ortalaması)

| Küme | Doğru negatif | Yanlış pozitif | Yanlış negatif | Doğru pozitif |
|---|---|---|---|---|
| Normal test | 10885 | 124 | 842 | 5236 |
| Zamansal test | 10885 | 124 | 841 | 4316 |
| Saldırı (birleşik) | 10884 | 125 | 456 | 5622 |

## 5. Saldırıya dayanıklılık

Test kümesindeki oltalama URL'lerine dönüşüm uygulanmış, meşru URL'ler değiştirilmemiştir. Tablo, sabit eşikte duyarlılığı (yakalanan oltalama oranı) gösterir; "Temiz" sütunu aynı URL'lerin dönüşümsüz halidir.

| Model | Temiz | Benzer Unicode karakteri | Gereksiz alt alan adı ekleme | Belirteç doldurma | Yüzde kodlama | Harf-rakam değiştirme (yalnız test) | Birleşik (iki dönüşüm) |
|---|---|---|---|---|---|---|---|
| Lojistik Regresyon | %62,5 | %98,9 | %76,6 | %43,2 | %62,1 | %80,1 | %79,4 |
| Rastgele Orman | %72,1 | %79,5 | %65,8 | %21,7 | %68,1 | %77,5 | %58,4 |
| Gradyan artırmalı ağaçlar (LightGBM) | %73,1 | %79,2 | %83,9 | %38,0 | %68,0 | %84,4 | %73,1 |
| Lojistik Regresyon + saldırı eğitimi | %63,3 | %99,2 | %75,9 | %52,7 | %61,5 | %81,0 | %81,6 |
| Rastgele Orman + saldırı eğitimi | %71,6 | %93,1 | %84,7 | %58,9 | %68,6 | %77,5 | %78,8 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | %73,2 | %99,5 | %89,0 | %65,9 | %70,3 | %85,1 | %89,3 |
| LLM gömmeleri + Lojistik Regresyon | %77,7 | %88,7 | %62,7 | %28,7 | %78,5 | %96,4 | %71,5 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | %75,4 | %95,9 | %80,9 | %51,7 | %68,2 | %95,8 | %80,9 |
| Kademeli (özellik → belirsizse LLM) | %82,3 | %99,4 | %91,3 | %67,1 | %76,5 | %96,6 | %90,7 |
| Birleşik (özellik + LLM, logit ortalaması) | %86,1 | %99,5 | %93,0 | %75,4 | %81,3 | %96,8 | %92,5 |

PR-AUC (aynı kümeler):

| Model | Temiz | Benzer Unicode karakteri | Gereksiz alt alan adı ekleme | Belirteç doldurma | Yüzde kodlama | Harf-rakam değiştirme (yalnız test) | Birleşik (iki dönüşüm) |
|---|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,947 | 0,998 | 0,968 | 0,879 | 0,947 | 0,976 | 0,966 |
| Rastgele Orman | 0,964 | 0,975 | 0,968 | 0,866 | 0,961 | 0,977 | 0,955 |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,968 | 0,972 | 0,984 | 0,877 | 0,957 | 0,983 | 0,955 |
| Lojistik Regresyon + saldırı eğitimi | 0,948 | 0,999 | 0,968 | 0,921 | 0,941 | 0,977 | 0,972 |
| Rastgele Orman + saldırı eğitimi | 0,963 | 0,996 | 0,981 | 0,945 | 0,958 | 0,976 | 0,979 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,967 | 0,999 | 0,984 | 0,956 | 0,962 | 0,983 | 0,986 |
| LLM gömmeleri + Lojistik Regresyon | 0,977 | 0,990 | 0,958 | 0,859 | 0,982 | 0,997 | 0,966 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,975 | 0,997 | 0,983 | 0,952 | 0,965 | 0,997 | 0,982 |
| Kademeli (özellik → belirsizse LLM) | 0,978 | 0,999 | 0,990 | 0,966 | 0,971 | 0,994 | 0,989 |
| Birleşik (özellik + LLM, logit ortalaması) | 0,984 | 1,000 | 0,992 | 0,974 | 0,977 | 0,996 | 0,992 |

**URL kısaltma.** Kısaltılmış bir adresin hedefi sayfa ziyaret edilmeden anlaşılamaz; bu nedenle model puanı bu durumda bilgi taşımaz (seçilen modelin kısaltılmış oltalama adreslerindeki duyarlılığı %98,8). Sistem bunu bir model başarısı gibi sunmak yerine kural olarak ele alır: bilinen kısaltma servislerindeki adresler model puanından bağımsız olarak "Belirsiz" düzeyiyle ve açıklayıcı bir notla gösterilir.

## 6. Özellik tabanlı, LLM tabanlı, kademeli ve birleşik yaklaşımın karşılaştırması

| Aday | Puan modeli | PR-AUC normal | PR-AUC zamansal | PR-AUC saldırı | Seçim puanı (doğrulama) | YPO (normal) | Duyarlılık (normal) | Gecikme ortanca / p95 (ms) | LLM çağrı oranı |
|---|---|---|---|---|---|---|---|---|---|
| Özellik tabanlı model | Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,967 | 0,958 | 0,986 | 0,9737 | %0,62 | %73,2 | 21,2 / 27,3 | %0,0 |
| LLM tabanlı model | LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,975 | 0,968 | 0,982 | 0,9792 | %0,96 | %75,5 | 92,3 / 125,7 | %100,0 |
| Kademeli yapı | Kademeli (özellik → belirsizse LLM) | 0,978 | 0,973 | 0,989 | 0,9842 | %0,97 | %82,3 | 23,4 / 105,0 | %33,3 |
| Birleşik yapı **(seçilen)** | Birleşik (özellik + LLM, logit ortalaması) | 0,984 | 0,979 | 0,992 | 0,9873 | %1,13 | %86,1 | 89,6 / 116,4 | %100,0 |

**Seçim kuralı:** p95 gecikme sınırını sağlayan adaylar arasında doğrulama kümesinin normal ve birleşik saldırı uygulanmış hallerindeki ortalama PR-AUC'si en yüksek olan; fark 0,002'den küçükse daha basit olan. Test kümeleri seçimde kullanılmaz. Tablodaki seçim puanı bu doğrulama ortalamasıdır; test PR-AUC sütunları yalnızca bilgi içindir.

Birleşik yapıda her URL için özellik modelinin ve LLM gömme sınıflandırıcısının puanları logit uzayında ortalanır; LLM her istekte çağrılır.

Kademeli yapıda özellik modelinin puanı (0,0529; 0,9565) aralığındaysa karar LLM gömme sınıflandırıcısına bırakılır; aralık doğrulama kümesinde belirlenmiştir (alt sınır: oltalama puanlarının %1'lik dilimi, üst sınır: meşru puanlarının %99,8'lik dilimi). Normal testte URL'lerin %35,9 kadarı LLM'e yönlendirilmiştir.

LLM ölçümleri bu makinedeki GPU üzerinde alınmıştır; GPU'suz bir makinede LLM yolunun gecikmesi belirgin biçimde artar. Çalıştırma maliyeti açısından özellik tabanlı model yalnızca CPU ve birkaç MB bellek isterken LLM yolu yaklaşık 1 GB model ağırlığı ve tercihen GPU gerektirir.

## 7. Gecikme, model boyutu ve bellek

| Sistem | Ortanca (ms) | p95 (ms) | Ortalama (ms) | Örnek |
|---|---|---|---|---|
| Özellik tabanlı model | 21,22 | 27,28 | 22,33 | 300 |
| LLM tabanlı model | 92,31 | 125,67 | 96,45 | 300 |
| Kademeli yapı | 23,38 | 105,03 | 45,47 | 300 |
| Birleşik yapı | 89,65 | 116,37 | 92,06 | 300 |

Süreler tek URL için özellik çıkarımı + tahmin + SHAP açıklamasını kapsar.

Seçilen sistemle HTTP uçtan uca (yerel servis, 300 istek): ortanca 82,52 ms, p95 103,96 ms. Servis sürecinin bellek kullanımı: 2595 MB.

| Model dosyası | Boyut (MB) |
|---|---|
| Gradyan artırmalı ağaçlar (LightGBM) | 1,25 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 1,25 |
| LLM gömmeleri + Lojistik Regresyon | 0,02 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,02 |
| Lojistik Regresyon | 0,00 |
| Lojistik Regresyon + saldırı eğitimi | 0,00 |
| Rastgele Orman | 20,87 |
| Rastgele Orman + saldırı eğitimi | 31,34 |

## 8. Açıklanabilirlik

Kullanıcıya gösterilen açıklama her durumda özellik tabanlı modelin SHAP katkılarından üretilir; LLM'in kendi ürettiği gerekçeler kararın güvenilir açıklaması olarak sunulmaz. Aşağıdaki grafik, test alt örnekleminde ortalama mutlak SHAP katkısına göre en etkili özellikleri gösterir.

![SHAP özellik önemi](figures/shap_onem.png)

## 10. Sınırlılıklar

- Meşru URL'ler popüler sitelerin ana sayfalarındaki bağlantılardan toplanmıştır; az bilinen meşru sitelerde yanlış pozitif oranı burada ölçülenden yüksek olabilir.
- Meşru URL'lerin zaman damgası yoktur; zamansal test yalnızca oltalama tarafında gerçek bir zaman ayrımı içerir.
- PhishTank akışı yalnızca indirme anında çevrimiçi olan kayıtları içerir; eski kampanyalar eksik temsil edilir.
- Saldırı dönüşümleri kurallıdır; gerçek saldırganlar burada denenmeyen yöntemler kullanabilir.
- Kısaltılmış bağlantıların hedefi çözülmez; sistem bunları yalnızca işaretler.
- Alan adı kayıt (WHOIS/RDAP) özellikleri kullanılmamıştır; model yalnızca URL metninden türetilen özelliklerle çalışır.
- Eşik kuralı ve sistem seçim kuralı, ilk değerlendirmede yanlış pozitif oranı hedefi aşıldığı görüldükten sonra gözden geçirilmiştir (doğrudan yüzdelik yerine güvenlik paylı eşik; test yerine doğrulama kümesinde seçim; birleşik yapının aday olarak eklenmesi). Yeni kurallar yalnızca doğrulama verisini kullanır, ancak kuralın kendisi test sonuçları görüldükten sonra değiştiği için test sayıları hafif iyimser olabilir.
- Sistem bir karar destek prototipidir; hiçbir bağlantı için mutlak güvenlik garantisi vermez.

## 11. Tekrar üretim

```
python -m phishdet.data.download
python -m phishdet.data.crawl_benign data/raw/<sürüm>
python -m phishdet.data.prepare data/raw/<sürüm>
python -m phishdet.train <sürüm>
python -m phishdet.evaluate <model sürümü>
python -m phishdet.analysis <model sürümü>
python -m phishdet.report <model sürümü>
```

Rastgelelik tohumu: 42. Ayrıntılı sayılar: `results/1.1.0+veri.2026-12-20/metrics.json`.
