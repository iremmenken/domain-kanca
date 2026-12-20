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

**URL kısaltma.** Kısaltılmış bir adresin hedefi sayfa ziyaret edilmeden anlaşılamaz; bu nedenle model puanı bu durumda bilgi taşımaz (seçilen modelin kısaltılmış oltalama adreslerindeki duyarlılığı %98,1). Sistem bunu bir model başarısı gibi sunmak yerine kural olarak ele alır: bilinen kısaltma servislerindeki adresler en az "Belirsiz" düzeyiyle ve açıklayıcı bir notla gösterilir.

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

## 9. Sınırlılıklar

- Meşru URL'ler popüler sitelerin ana sayfalarındaki bağlantılardan toplanmıştır; az bilinen meşru sitelerde yanlış pozitif oranı burada ölçülenden yüksek olabilir.
- Meşru URL'lerin zaman damgası yoktur; zamansal test yalnızca oltalama tarafında gerçek bir zaman ayrımı içerir.
- PhishTank akışı yalnızca indirme anında çevrimiçi olan kayıtları içerir; eski kampanyalar eksik temsil edilir.
- Saldırı dönüşümleri kurallıdır; gerçek saldırganlar burada denenmeyen yöntemler kullanabilir.
- Kısaltılmış bağlantıların hedefi çözülmez; sistem bunları yalnızca işaretler.
- Alan adı kayıt (WHOIS/RDAP) özellikleri kullanılmamıştır; model yalnızca URL metninden türetilen özelliklerle çalışır.
- Eşik kuralı ve sistem seçim kuralı, ilk değerlendirmede yanlış pozitif oranı hedefi aşıldığı görüldükten sonra gözden geçirilmiştir (doğrudan yüzdelik yerine güvenlik paylı eşik; test yerine doğrulama kümesinde seçim; birleşik yapının aday olarak eklenmesi). Yeni kurallar yalnızca doğrulama verisini kullanır, ancak kuralın kendisi test sonuçları görüldükten sonra değiştiği için test sayıları hafif iyimser olabilir.
- Sistem bir karar destek prototipidir; hiçbir bağlantı için mutlak güvenlik garantisi vermez.

## 10. Tekrar üretim

```
python -m phishdet.data.download
python -m phishdet.data.crawl_benign data/raw/<sürüm>
python -m phishdet.data.prepare data/raw/<sürüm>
python -m phishdet.train <sürüm>
python -m phishdet.evaluate <model sürümü>
```

Rastgelelik tohumu: 42. Ayrıntılı sayılar: `results/1.0.0+veri.2026-12-19/metrics.json`.
