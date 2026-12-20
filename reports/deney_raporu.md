# Deney Raporu – Oltalama URL Tespiti

Model sürümü: `1.0.0+veri.2026-12-19` · Veri sürümü: `2026-12-19` · Oluşturma: 2026-12-20T17:57:24+00:00 (UTC)

Bu rapor `python -m phishdet.evaluate` tarafından ölçüm sonuçlarından otomatik üretilir; tablolardaki değerler bootstrap ortalaması ve köşeli parantez içinde %95 güven aralığıdır (200 yeniden örnekleme).

## 1. Özet

- **Seçilen sistem:** birleşik yapı (puan modeli: Birleşik (özellik + LLM, logit ortalaması)).
- **Normal test:** PR-AUC 0,977, duyarlılık %85,9, yanlış pozitif oranı %0,87.
- **Zamansal test:** PR-AUC 0,971, duyarlılık %80,3.
- **Birleşik saldırı testi:** PR-AUC 0,990, duyarlılık %91,9.
- **Gecikme (süreç içi, açıklama dahil):** ortanca 88,8 ms, p95 117,1 ms.

### Başarı ölçütleri

| Ölçüt | Hedef | Gerçekleşen | Durum |
|---|---|---|---|
| Temel modele (Lojistik Regresyon) göre daha yüksek PR-AUC (normal test) | > 0,931 | 0,977 | Sağlandı |
| Yanlış pozitif oranı (normal test, yüksek risk eşiği) | ≤ %1 | %0,87 | Sağlandı |
| p95 gecikme (süreç içi) | ≤ 200 ms | 117,1 ms | Sağlandı |
| p95 gecikme (HTTP uçtan uca) | ≤ 200 ms | 133,0 ms | Sağlandı |

Öneri raporundaki "kabul edilebilir yanlış uyarı oranı" ve "düşük gecikme" ifadeleri bu çalışmada yukarıdaki sayısal hedeflerle somutlaştırılmıştır. Eşikler ve sistem seçimi yalnızca doğrulama kümesinde belirlenmiştir; test kümeleri yalnızca raporlama için kullanılmıştır.

## 2. Veri

| Kaynak | Dosya | İndirme zamanı (UTC) | SHA-256 (ilk 16) |
|---|---|---|---|
| http://data.phishtank.com/data/online-valid.csv | phishtank_online_valid.csv | 2026-12-19T23:02:02+00:00 | 425cfc3e56aa6dae |
| https://tranco-list.eu/top-1m.csv.zip | tranco_top1m.csv.zip | 2026-12-19T23:02:12+00:00 | 8ec80efad049f3f3 |

- **Oltalama:** PhishTank doğrulanmış ve çevrimiçi kayıtlar. Ham 41563, geçersiz 11, yinelenen 173, temiz 41379; kayıtlı alan adı başına en fazla 30 kayıt sınırından sonra 16150.
- **Meşru:** Tranco sıralamasının ilk 15000 alan adının ana sayfasına birer istek atılmış, 7528 alan adından aynı alan adına giden bağlantılar toplanmıştır (alan adı başına en fazla 8 bağlantı + ana sayfa). Ham 36771, temiz 35685. Tranco yalnızca alan adı verdiği için bu adım, modelin "yolu olan URL oltalamadır" kısa yolunu öğrenmesini önlemek üzere eklenmiştir. Oltalama sayfaları hiçbir aşamada ziyaret edilmemiştir.
- **Temizleme:** parça (#) ve izleme parametreleri (utm_*, fbclid, gclid vb.) atılır; şema ve ana bilgisayar küçük harfe çevrilir; http/https dışı, boşluk içeren veya 2048 karakterden uzun adresler geçersiz sayılır.
- **Bölme:** her kayıtlı alan adı tek bir bölmeye düşer (%70 eğitim, %10 doğrulama, %20 test). Zamansal test, PhishTank'e 2026-11-28 23:32:33+00:00 tarihinden sonra bildirilen en yeni %15'lik dilimdir (2423 kayıt); eğitim/doğrulamada görülen alan adları çıkarıldıktan sonra 2250 kayıt kalmıştır.

| Bölme | Toplam | Oltalama | Meşru | Kayıtlı alan adı |
|---|---|---|---|---|
| train | 34523 | 9611 | 24912 | 11663 |
| val | 4995 | 1439 | 3556 | 1689 |
| test | 9891 | 2677 | 7214 | 3307 |
| temporal_test | 9464 | 2250 | 7214 | 3040 |

## 3. Özellikler ve modeller

URL'den 38 düşük maliyetli özellik çıkarılır (uzunluklar, nokta/tire/rakam sayıları, IP kullanımı, alt alan adı derinliği, şüpheli kelimeler, punycode, benzer Unicode karakterleri, entropi, üst düzey alan adı türü vb.). Özellik seçimi (sabit ve 0,95'ten yüksek korelasyonlu özelliklerin elenmesi) model hattının bir adımıdır ve yalnızca eğitim verisinde hesaplanır. Hiperparametreler alan adı gruplu 3 katlı çapraz doğrulamayla (ölçüt: PR-AUC) seçilmiştir.

| Model | ÇD PR-AUC | Seçilen hiperparametreler | Elenen özellikler |
|---|---|---|---|
| Lojistik Regresyon | 0,9058 | C=0.1 | mixed_script |
| Rastgele Orman | 0,9330 | n_estimators=200, min_samples_leaf=3, max_features=sqrt, max_depth=None | mixed_script |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,9371 | subsample_freq=1, subsample=0.8, num_leaves=31, n_estimators=900, min_child_samples=50, learning_rate=0.03, colsample_bytree=0.7 | mixed_script |
| LLM gömmeleri + Lojistik Regresyon | 0,9722 | C=0.003 | – |

**LLM yolu.** `Qwen/Qwen2.5-0.5B-Instruct` modeli yerelde çalıştırılır; URL'ler üçüncü taraf bir hizmete gönderilmez. (a) Son katman gizli durumlarının ortalamasından elde edilen gömmeler üzerinde Lojistik Regresyon eğitilir. (b) Aynı model eğitimsiz olarak sıfır örnekli ve az örnekli (6 örnek) istemle sınanır; maliyet nedeniyle istem ölçümleri her kümenin sabit bir alt örnekleminde yapılır.

**Saldırı eğitimi.** "+ saldırı eğitimi" modelleri, eğitim kümesine şu dönüşümlerle üretilmiş 15363 kopya eklenerek eğitilmiştir: benzer unicode karakteri, gereksiz alt alan adı ekleme, belirteç doldurma, yüzde kodlama. Harf-rakam değiştirme dönüşümü eğitimde hiç kullanılmamış, yalnızca teste ayrılmıştır.

## 4. Sonuçlar

**Eşik kuralı.** Yüksek risk eşiği her model için yalnızca doğrulama kümesinde belirlenir. Doğrulama kümesi küçüktür ve aynı alan adından gelen meşru URL'ler birbirinden bağımsız değildir; eşiği doğrudan %99'luk yüzdelikten almak hedefi yeni veride kolayca aşar. Bu nedenle alan adları 500 kez yeniden örneklenir (kümeli bootstrap) ve eşik, yanlış pozitif oranının %95'lik üst sınırı %1 değerini aşmayacak biçimde seçilir. Karşılaştırma için: seçilen puan modelinde (Birleşik (özellik + LLM, logit ortalaması)) güvenlik payı olmayan eşikle normal testte yanlış pozitif oranı %1,15, duyarlılık %87,0 olurdu; güvenlik paylı eşikle yanlış pozitif oranı %0,87, duyarlılık %85,9 olmuştur.

### 4.1 Normal test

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
| Birleşik (özellik + LLM, logit ortalaması) | 0,973 [0,967–0,979] | 0,859 [0,848–0,873] | 0,912 [0,905–0,921] | 0,977 [0,974–0,980] | 0,988 [0,986–0,990] | 0,009 [0,007–0,011] |
| LLM sıfır örnekli istem | 0,675 [0,555–0,778] | 0,054 [0,039–0,070] | 0,099 [0,072–0,128] | 0,550 [0,507–0,593] | 0,781 [0,764–0,798] | 0,009 [0,006–0,014] |
| LLM az örnekli istem | 0,467 [0,333–0,616] | 0,023 [0,014–0,034] | 0,043 [0,027–0,065] | 0,426 [0,394–0,461] | 0,682 [0,662–0,702] | 0,010 [0,006–0,014] |

### 4.2 Zamansal test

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
| Birleşik (özellik + LLM, logit ortalaması) | 0,967 [0,959–0,974] | 0,803 [0,786–0,820] | 0,877 [0,865–0,888] | 0,971 [0,967–0,975] | 0,990 [0,988–0,991] | 0,009 [0,007–0,011] |
| LLM sıfır örnekli istem | 0,370 [0,226–0,511] | 0,022 [0,012–0,032] | 0,041 [0,023–0,060] | 0,480 [0,448–0,512] | 0,797 [0,780–0,813] | 0,011 [0,007–0,016] |
| LLM az örnekli istem | 0,139 [0,000–0,273] | 0,004 [0,000–0,009] | 0,008 [0,000–0,017] | 0,317 [0,294–0,340] | 0,678 [0,660–0,694] | 0,008 [0,005–0,012] |

![Kesinlik-duyarlılık eğrileri](figures/pr_egrileri.png)

### 4.3 Karışıklık matrisleri – Birleşik (özellik + LLM, logit ortalaması)

| Küme | Doğru negatif | Yanlış pozitif | Yanlış negatif | Doğru pozitif |
|---|---|---|---|---|
| Normal test | 7151 | 63 | 377 | 2300 |
| Zamansal test | 7152 | 62 | 443 | 1807 |
| Saldırı (birleşik) | 7152 | 62 | 217 | 2460 |

## 5. Saldırıya dayanıklılık

Test kümesindeki oltalama URL'lerine dönüşüm uygulanmış, meşru URL'ler değiştirilmemiştir. Tablo, sabit eşikte duyarlılığı (yakalanan oltalama oranı) gösterir; "Temiz" sütunu aynı URL'lerin dönüşümsüz halidir.

| Model | Temiz | Benzer Unicode karakteri | Gereksiz alt alan adı ekleme | Belirteç doldurma | Yüzde kodlama | Harf-rakam değiştirme (yalnız test) | Birleşik (iki dönüşüm) |
|---|---|---|---|---|---|---|---|
| Lojistik Regresyon | %53,2 | %88,3 | %58,0 | %44,3 | %49,6 | %68,8 | %67,8 |
| Rastgele Orman | %70,9 | %74,2 | %66,3 | %37,2 | %61,0 | %75,9 | %62,0 |
| Gradyan artırmalı ağaçlar (LightGBM) | %77,2 | %76,7 | %86,9 | %58,4 | %65,1 | %84,3 | %76,5 |
| Lojistik Regresyon + saldırı eğitimi | %52,6 | %98,9 | %64,8 | %41,5 | %48,6 | %68,7 | %72,9 |
| Rastgele Orman + saldırı eğitimi | %71,4 | %91,2 | %86,6 | %61,1 | %62,7 | %77,0 | %79,4 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | %77,1 | %99,4 | %90,1 | %72,3 | %70,4 | %85,1 | %88,5 |
| LLM gömmeleri + Lojistik Regresyon | %81,9 | %90,7 | %79,9 | %52,1 | %88,8 | %97,0 | %84,1 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | %78,5 | %94,5 | %86,1 | %63,3 | %64,4 | %95,7 | %80,6 |
| Kademeli (özellik → belirsizse LLM) | %83,1 | %99,4 | %92,2 | %74,1 | %72,1 | %95,5 | %90,4 |
| Birleşik (özellik + LLM, logit ortalaması) | %85,9 | %99,1 | %93,9 | %78,3 | %75,4 | %95,8 | %91,9 |

PR-AUC (aynı kümeler):

| Model | Temiz | Benzer Unicode karakteri | Gereksiz alt alan adı ekleme | Belirteç doldurma | Yüzde kodlama | Harf-rakam değiştirme (yalnız test) | Birleşik (iki dönüşüm) |
|---|---|---|---|---|---|---|---|
| Lojistik Regresyon | 0,931 | 0,989 | 0,940 | 0,907 | 0,900 | 0,964 | 0,948 |
| Rastgele Orman | 0,952 | 0,964 | 0,974 | 0,900 | 0,940 | 0,970 | 0,955 |
| Gradyan artırmalı ağaçlar (LightGBM) | 0,954 | 0,953 | 0,982 | 0,898 | 0,917 | 0,972 | 0,943 |
| Lojistik Regresyon + saldırı eğitimi | 0,934 | 0,998 | 0,957 | 0,909 | 0,920 | 0,967 | 0,965 |
| Rastgele Orman + saldırı eğitimi | 0,950 | 0,996 | 0,983 | 0,934 | 0,936 | 0,969 | 0,976 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,953 | 0,999 | 0,982 | 0,936 | 0,939 | 0,973 | 0,979 |
| LLM gömmeleri + Lojistik Regresyon | 0,975 | 0,989 | 0,976 | 0,921 | 0,985 | 0,996 | 0,981 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,972 | 0,994 | 0,985 | 0,954 | 0,953 | 0,995 | 0,980 |
| Kademeli (özellik → belirsizse LLM) | 0,971 | 0,999 | 0,989 | 0,960 | 0,956 | 0,989 | 0,987 |
| Birleşik (özellik + LLM, logit ortalaması) | 0,977 | 0,999 | 0,991 | 0,967 | 0,965 | 0,994 | 0,990 |

**URL kısaltma.** Kısaltılmış bir adresin hedefi sayfa ziyaret edilmeden anlaşılamaz; bu nedenle model puanı bu durumda bilgi taşımaz (seçilen modelin kısaltılmış oltalama adreslerindeki duyarlılığı %98,1). Sistem bunu bir model başarısı gibi sunmak yerine kural olarak ele alır: bilinen kısaltma servislerindeki adresler model puanından bağımsız olarak "Belirsiz" düzeyiyle ve açıklayıcı bir notla gösterilir.

## 6. Özellik tabanlı, LLM tabanlı, kademeli ve birleşik yaklaşımın karşılaştırması

| Aday | Puan modeli | PR-AUC normal | PR-AUC zamansal | PR-AUC saldırı | Seçim puanı (doğrulama) | YPO (normal) | Duyarlılık (normal) | Gecikme ortanca / p95 (ms) | LLM çağrı oranı |
|---|---|---|---|---|---|---|---|---|---|
| Özellik tabanlı model | Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,953 | 0,927 | 0,979 | 0,9592 | %0,60 | %77,1 | 13,7 / 14,5 | %0,0 |
| LLM tabanlı model | LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,972 | 0,962 | 0,980 | 0,9739 | %0,72 | %78,5 | 70,5 / 112,0 | %100,0 |
| Kademeli yapı | Kademeli (özellik → belirsizse LLM) | 0,971 | 0,964 | 0,987 | 0,9798 | %0,71 | %83,1 | 21,6 / 114,3 | %37,0 |
| Birleşik yapı **(seçilen)** | Birleşik (özellik + LLM, logit ortalaması) | 0,977 | 0,971 | 0,990 | 0,9818 | %0,87 | %85,9 | 88,8 / 117,1 | %100,0 |

**Seçim kuralı:** p95 gecikme sınırını sağlayan adaylar arasında doğrulama kümesinin normal ve birleşik saldırı uygulanmış hallerindeki ortalama PR-AUC'si en yüksek olan; fark 0,002'den küçükse daha basit olan. Test kümeleri seçimde kullanılmaz. Tablodaki seçim puanı bu doğrulama ortalamasıdır; test PR-AUC sütunları yalnızca bilgi içindir.

Birleşik yapıda her URL için özellik modelinin ve LLM gömme sınıflandırıcısının puanları logit uzayında ortalanır; LLM her istekte çağrılır.

Kademeli yapıda özellik modelinin puanı (0,0434; 0,9372) aralığındaysa karar LLM gömme sınıflandırıcısına bırakılır; aralık doğrulama kümesinde belirlenmiştir (alt sınır: oltalama puanlarının %1'lik dilimi, üst sınır: meşru puanlarının %99,8'lik dilimi). Normal testte URL'lerin %38,2 kadarı LLM'e yönlendirilmiştir.

LLM ölçümleri bu makinedeki GPU üzerinde alınmıştır; GPU'suz bir makinede LLM yolunun gecikmesi belirgin biçimde artar. Çalıştırma maliyeti açısından özellik tabanlı model yalnızca CPU ve birkaç MB bellek isterken LLM yolu yaklaşık 1 GB model ağırlığı ve tercihen GPU gerektirir.

## 7. Gecikme, model boyutu ve bellek

| Sistem | Ortanca (ms) | p95 (ms) | Ortalama (ms) | Örnek |
|---|---|---|---|---|
| Özellik tabanlı model | 13,74 | 14,46 | 14,05 | 300 |
| LLM tabanlı model | 70,46 | 111,97 | 77,09 | 300 |
| Kademeli yapı | 21,64 | 114,32 | 45,09 | 300 |
| Birleşik yapı | 88,76 | 117,14 | 89,05 | 300 |

Süreler tek URL için özellik çıkarımı + tahmin + SHAP açıklamasını kapsar.

Seçilen sistemle HTTP uçtan uca (yerel servis, 300 istek): ortanca 99,23 ms, p95 133,02 ms. Servis sürecinin bellek kullanımı: 2594 MB.

| Model dosyası | Boyut (MB) |
|---|---|
| Gradyan artırmalı ağaçlar (LightGBM) | 1,25 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 1,25 |
| LLM gömmeleri + Lojistik Regresyon | 0,02 |
| LLM gömmeleri + Lojistik Regresyon + saldırı eğitimi | 0,02 |
| Lojistik Regresyon | 0,00 |
| Lojistik Regresyon + saldırı eğitimi | 0,00 |
| Rastgele Orman | 13,94 |
| Rastgele Orman + saldırı eğitimi | 20,49 |

## 8. Açıklanabilirlik

Kullanıcıya gösterilen açıklama her durumda özellik tabanlı modelin SHAP katkılarından üretilir; LLM'in kendi ürettiği gerekçeler kararın güvenilir açıklaması olarak sunulmaz. Aşağıdaki grafik, test alt örnekleminde ortalama mutlak SHAP katkısına göre en etkili özellikleri gösterir.

![SHAP özellik önemi](figures/shap_onem.png)

## 9. Derin analiz

Bu bölüm `python -m phishdet.analysis` çıktısından üretilir. Aksi belirtilmedikçe sayılar seçilen puan modeline (Birleşik (özellik + LLM, logit ortalaması)) ve normal test kümesine aittir. Hiçbir eşik veya seçim kararı bu bölüme göre verilmemiştir.

### 9.1 Hangi özellik grubu ne kadar işe yarıyor

Özellik tabanlı model (LightGBM + saldırı eğitimi, aynı hiperparametreler) her seferinde bir özellik grubu çıkarılarak yeniden eğitilmiştir. Tablo, tüm özelliklerle eğitilen modele göre PR-AUC farkını gösterir; eksi değer o grubun katkı sağladığı anlamına gelir.

| Çıkarılan grup | Özellik sayısı | Normal test PR-AUC | Zamansal test PR-AUC | Saldırı (birleşik) PR-AUC | Fark (normal test) | Fark (zamansal test) | Fark (saldırı (birleşik)) |
|---|---|---|---|---|---|---|---|
| Tüm özellikler | 38 | 0,9529 | 0,9270 | 0,9792 | – | – | – |
| Uzunluk ve sayımlar | 13 | 0,9241 | 0,9067 | 0,9717 | −0,0288 | −0,0202 | −0,0075 |
| Alan adı yapısı | 6 | 0,9396 | 0,9041 | 0,9757 | −0,0133 | −0,0229 | −0,0035 |
| Kelime ve marka | 3 | 0,9521 | 0,9252 | 0,9793 | −0,0008 | −0,0018 | +0,0001 |
| Karakter oyunları | 4 | 0,9517 | 0,9266 | 0,9702 | −0,0012 | −0,0004 | −0,0090 |
| Entropi | 2 | 0,9534 | 0,9288 | 0,9781 | +0,0005 | +0,0018 | −0,0011 |
| Üst düzey alan adı | 4 | 0,9494 | 0,9021 | 0,9777 | −0,0035 | −0,0248 | −0,0015 |
| Protokol ve adres biçimi | 6 | 0,9484 | 0,9259 | 0,9769 | −0,0045 | −0,0011 | −0,0023 |

- **Normal test:** en büyük kayıp “Uzunluk ve sayımlar” grubu çıkarıldığında (−0,0288).

- **Zamansal test:** en büyük kayıp “Üst düzey alan adı” grubu çıkarıldığında (−0,0248).

- **Saldırı (birleşik):** en büyük kayıp “Karakter oyunları” grubu çıkarıldığında (−0,0090).
- Çıkarıldığında hiçbir kümede 0,002'den büyük fark yaratmayan gruplar: Kelime ve marka, Entropi. Bu grupların bilgisi büyük ölçüde diğer özelliklerde de bulunmaktadır; tek başlarına vazgeçilmez değildirler.

### 9.2 Öğrenme eğrisi

Eğitim kümesindeki kayıtlı alan adlarının bir bölümüyle eğitilen LightGBM modelinin PR-AUC değerleri (saldırı eğitimi olmadan; alan adları rastgele seçilmiştir).

| Eğitim verisi | Örnek | Alan adı | PR-AUC normal | PR-AUC zamansal |
|---|---|---|---|---|
| %5 | 1612 | 583 | 0,9138 | 0,8887 |
| %10 | 3493 | 1166 | 0,9302 | 0,9011 |
| %25 | 8904 | 2915 | 0,9431 | 0,9135 |
| %50 | 17554 | 5831 | 0,9446 | 0,9119 |
| %100 | 34523 | 11663 | 0,9535 | 0,9250 |

Verinin %50 kadarından tamamına çıkmak normal testte PR-AUC'yi +0,0090 değiştirmiştir; eğri hâlâ yükseldiği için daha fazla veri toplamak başarıyı artırabilir.

### 9.3 Kalibrasyon

Puanlar 10 eşit aralığa bölünmüş, her aralıkta ortalama puan ile gerçekten oltalama olanların oranı karşılaştırılmıştır. Brier puanı ve beklenen kalibrasyon hatası (ECE) için düşük değer iyidir.

| Model | Brier | ECE |
|---|---|---|
| Birleşik (özellik + LLM, logit ortalaması) | 0,0341 | 0,0291 |
| Gradyan artırmalı ağaçlar (LightGBM) + saldırı eğitimi | 0,0528 | 0,0455 |
| Lojistik Regresyon | 0,0691 | 0,0791 |

| Puan aralığı | Örnek | Ortalama puan | Gerçekleşen oltalama oranı | Fark |
|---|---|---|---|---|
| 0,0–0,1 | 5960 | 0,020 | 0,008 | +0,011 |
| 0,1–0,2 | 581 | 0,141 | 0,057 | +0,084 |
| 0,2–0,3 | 281 | 0,243 | 0,117 | +0,125 |
| 0,3–0,4 | 174 | 0,347 | 0,155 | +0,192 |
| 0,4–0,5 | 163 | 0,452 | 0,307 | +0,145 |
| 0,5–0,6 | 112 | 0,546 | 0,375 | +0,171 |
| 0,6–0,7 | 111 | 0,654 | 0,495 | +0,158 |
| 0,7–0,8 | 122 | 0,751 | 0,582 | +0,168 |
| 0,8–0,9 | 177 | 0,860 | 0,785 | +0,074 |
| 0,9–1,0 | 2210 | 0,988 | 0,986 | +0,002 |

Orta aralıktaki 8 kutunun 8 tanesinde ortalama puan gerçekleşen orandan yüksektir; model bu bölgede riski olduğundan büyük gösterir. Bu nedenle puan bir olasılık olarak değil, eşiklerle birlikte bir sıralama ölçüsü olarak yorumlanmalıdır.

### 9.4 Dilim sonuçları

Yüksek risk eşiğinde (82,0) test kümesinin alt gruplarındaki duyarlılık ve yanlış pozitif oranı. Örnek sayısı küçük dilimlerde oranlar güvenilir değildir.

**Üst düzey alan adı türü**

| Dilim | Örnek | Oltalama | Meşru | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|---|
| Yaygın (com, org, net...) | 5791 | 1091 | 4700 | %83,4 | %0,72 |
| Ülke kodlu | 2776 | 496 | 2280 | %68,8 | %0,92 |
| Kötüye kullanımı sık | 1029 | 955 | 74 | %97,6 | %5,41 |
| Diğer | 295 | 135 | 160 | %86,7 | %2,50 |

**Protokol**

| Dilim | Örnek | Oltalama | Meşru | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|---|
| https | 9569 | 2430 | 7139 | %85,5 | %0,77 |
| http | 322 | 247 | 75 | %89,9 | %10,67 |

**Adres uzunluğu (karakter)**

| Dilim | Örnek | Oltalama | Meşru | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|---|
| 30-59 | 5217 | 1491 | 3726 | %86,3 | %0,54 |
| 30'dan kısa | 2666 | 562 | 2104 | %75,8 | %0,71 |
| 60-99 | 1483 | 432 | 1051 | %94,9 | %2,09 |
| 100 ve üstü | 525 | 192 | 333 | %92,2 | %1,80 |

**Alt alan adı**

| Dilim | Örnek | Oltalama | Meşru | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|---|
| Yok (veya yalnız www) | 8309 | 1992 | 6317 | %85,8 | %0,66 |
| 1 katman | 1442 | 562 | 880 | %84,7 | %2,05 |
| 2 ve üstü | 140 | 123 | 17 | %92,7 | %17,65 |

**Yol**

| Dilim | Örnek | Oltalama | Meşru | Duyarlılık | Yanlış pozitif oranı |
|---|---|---|---|---|---|
| Yolu var | 6815 | 1132 | 5683 | %78,6 | %0,83 |
| Yalnız ana sayfa | 3076 | 1545 | 1531 | %91,3 | %1,05 |

En az 50 meşru örneği olan dilimler içinde yanlış pozitif oranı en yüksek olan: protokol = “http” (%10,67, 75 meşru örnek). Genel oran %0,87 hedefin altındadır, ancak bu dilimdeki meşru adresler belirgin biçimde daha sık yanlış işaretlenmektedir.

### 9.5 Hata analizi

**Kaçırılan oltalama adresleri.** Test kümesinde 377 yüksek risk eşiğinin altında kalan oltalama adresi vardır. Adres metninde saptanan başlıca bulguya göre dağılım:

| Başlıca bulgu | Adet | Pay |
|---|---|---|
| Adres metninde bilinen bir işaret yok | 276 | %73,2 |
| Giriş ve doğrulama çağrıştıran kelimeler var | 29 | %7,7 |
| Bağlantı şifresiz (http) | 22 | %5,8 |
| Alan adında çok sayıda tire veya rakam | 6 | %1,6 |
| Marka adı gerçek alan adının dışında geçiyor | 6 | %1,6 |
| Adres olağandışı uzun | 4 | %1,1 |
| .top uzantısı kötüye kullanımda sık görülüyor | 4 | %1,1 |
| Yoğun yüzde kodlama | 4 | %1,1 |

En düşük puanı alan örnekler (adresler tıklanamaz biçimde yazılmıştır):

| Adres | Puan | Saptanan bulgular |
|---|---|---|
| `hxxps://www[.]epicwow[.]com/` | 0,2 | – |
| `hxxps://www[.]edcom[.]fr/amp/29559-vente-flash-le-samsung-galaxy-s7-edge-a-prix-reduit-chez-orange.html` | 0,4 | – |
| `hxxps://www[.]worldchefacademy[.]it/en/italian-culinary-academy-chefs-italy-rome-top-professional-culinary-aca` | 0,4 | Adres olağandışı uzun |
| `hxxps://fr[.]wix[.]com/blog/comment-creer-newsletter-pro` | 1,0 | – |
| `hxxps://eds[.]eu/` | 1,7 | – |
| `hxxps://fr[.]wix[.]com/` | 1,9 | – |
| `hxxps://berve[.]nl/ups-systemen/online/` | 3,1 | – |
| `hxxps://realorigin[.]org/` | 3,4 | – |
| `hxxps://anbiz[.]com/` | 3,8 | – |
| `hxxps://plus[.]sugumail[.]com/usr/boj/home` | 3,9 | – |

**Yanlış alarmlar.** Test kümesinde 63 yüksek risk olarak işaretlenen meşru adres vardır. Adres metninde saptanan başlıca bulguya göre dağılım:

| Başlıca bulgu | Adet | Pay |
|---|---|---|
| Adres metninde bilinen bir işaret yok | 34 | %54,0 |
| Giriş ve doğrulama çağrıştıran kelimeler var | 9 | %14,3 |
| Bağlantı şifresiz (http) | 8 | %12,7 |
| Adres olağandışı uzun | 6 | %9,5 |
| Alan adında çok sayıda tire veya rakam | 2 | %3,2 |
| .info uzantısı kötüye kullanımda sık görülüyor | 2 | %3,2 |
| .app uzantısı kötüye kullanımda sık görülüyor | 2 | %3,2 |

En yüksek puanı alan örnekler:

| Adres | Puan | Saptanan bulgular |
|---|---|---|
| `https://witty-sand-06796de1e.2.azurestaticapps.net/links?host=1` | 100,0 | Alan adında çok sayıda tire veya rakam |
| `https://vefpostur.1984.is/` | 98,1 | Alan adında çok sayıda tire veya rakam |
| `https://pagibigfundservices.com/Views/HomePage.aspx` | 97,7 | – |
| `https://get-pdf-documents-signed.pdffiller.com/` | 96,8 | – |
| `https://weebcentral.com/chapters/01M9ZTGCGEWQBPV7R0JQAYRFT1` | 96,7 | – |
| `https://weebcentral.com/chapters/01MA7DC85VV120KDYF9FPS23ZW` | 96,5 | – |
| `https://weebcentral.com/chapters/01MA79QR1HRKFB466C97906PBK` | 96,3 | – |
| `http://emptyhammock.com/` | 96,1 | Bağlantı şifresiz (http) |
| `https://bt4gprx.com/cdn-cgi/content?id=HNE3pmt__DiIsMxxsj.yZ0JRdrEMn3k5D2KT0GPUXuo-1797721789.077434-1.2.1.1-6` | 95,5 | Adres olağandışı uzun |
| `https://weebcentral.com/chapters/01MA7SZJPW0H1GCWQ0XSQHMV9G` | 95,5 | – |

Kaçırılan 377 oltalama adresinin 276 tanesinde (%73,2) adres metninde bilinen hiçbir risk işareti yoktur. Bunlar çoğunlukla olağan görünen veya ele geçirilmiş sitelerde barınan sayfalardır; yalnızca adres metnine bakan bir yöntemin bunları ayırt etmesi beklenmez. Bu, yöntemin yapısal sınırıdır ve sayfa içeriği veya alan adı yaşı gibi ek kaynaklar olmadan aşılamaz.

### 9.6 Özellik modeli ile dil modeli ne kadar uyuşuyor

İki model, her biri kendi yüksek risk eşiğinde, test adreslerinin %94,7 kadarında aynı kararı verir.

| Gerçek sınıf | İkisi de oltalama dedi | Yalnız özellik modeli | Yalnız dil modeli | İkisi de meşru dedi |
|---|---|---|---|---|
| Oltalama | 1858 | 205 | 243 | 371 |
| Meşru | 10 | 33 | 42 | 7129 |

Oltalama adreslerinin 448 tanesini modellerden yalnızca biri yakalar (205 özellik modeli, 243 dil modeli). İki modelin farklı adresleri yakalaması, puanlarını birleştirmenin neden tek başına her birinden daha iyi sonuç verdiğini açıklar.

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

Rastgelelik tohumu: 42. Ayrıntılı sayılar: `results/1.0.0+veri.2026-12-19/metrics.json`.
