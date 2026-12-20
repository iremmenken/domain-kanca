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

Bir bağlantıyı **sayfa içeriğini indirmeden**, yalnızca URL metninden inceleyen; risk puanı, uyarı düzeyi ve
kararı en çok etkileyen üç özelliği gösteren bir karar destek prototipi.

Bileşenler:

| Bileşen | Konum | Açıklama |
|---|---|---|
| Veri hattı | `phishdet/data/` | PhishTank + Tranco indirme, meşru tam URL toplama, temizleme, alan adı gruplu ve zamansal bölme |
| Özellik çıkarımı | `phishdet/features.py` | 38 sözcüksel/yapısal özellik |
| Modeller | `phishdet/models.py`, `phishdet/train.py` | Lojistik Regresyon, Rastgele Orman, LightGBM; yerel LLM gömmeleri ve istemle sınıflandırma |
| Dayanıklılık | `phishdet/adversarial.py` | Altı kaçınma dönüşümü, saldırı eğitimi |
| Değerlendirme | `phishdet/evaluate.py`, `phishdet/report.py` | Ölçütler, %95 güven aralıkları, gecikme, sistem seçimi, deney raporu |
| Tahmin servisi | `service/app.py` | FastAPI, sürümlü REST API (`/v1/...`) |
| Web paneli | `service/panel/` | Tek/toplu denetim, dayanıklılık denemesi, model sonuçları |
| Tarayıcı eklentisi | `extension/` | Manifest V3 (Chrome / Edge) |
| Testler | `tests/` | pytest |
| Not defterleri | `notebooks/` | Veri-özellik, eğitim, değerlendirme |
| Deney raporu | `reports/deney_raporu.md` | Ölçüm sonuçlarından otomatik üretilir |

## 1. Kurulum

Gereksinimler: Windows 10/11, Python 3.12. LLM yolu için NVIDIA GPU önerilir (GPU yoksa CPU'da da çalışır, yavaştır).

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

## 2. Servisi ve web panelini çalıştırma

Depoda eğitilmiş bir model varsa (`models/<sürüm>/selected.json`) doğrudan başlatılabilir:

```powershell
.\scripts\calistir.ps1
# veya
.venv\Scripts\python -m uvicorn service.app:app --host 127.0.0.1 --port 8000
```

- Web paneli: <http://127.0.0.1:8000/>
- API belgeleri (Swagger): <http://127.0.0.1:8000/docs>

Paneldeki sekmeler:

- **URL denetimi** – tek adres için risk puanı, düzey, en etkili üç özellik.
- **Toplu denetim** – 200 adrese kadar liste; düzeye göre sıralı sonuç.
- **Dayanıklılık denemesi** – girilen adrese kaçınma dönüşümlerini uygular ve her halini puanlar.
- **Model ve sonuçlar** – başarı ölçütleri, aday sistem karşılaştırması, test tabloları, grafikler.
- **Karşılaştırma** – iki adresi yan yana puanlar, farklı çıkan özellikleri listeler.
- **Derin analiz** – eşik gezgini, puan dağılımı, kalibrasyon, özellik grubu çıkarma, öğrenme eğrisi, dilim
  sonuçları, kaçırılan adresler ve yanlış alarmlar.
- **Kullanım** – servis açıldığından beri denetim sayısı, düzey dağılımı, gecikme (yalnızca sayaçlar).
- **Kontrol merkezi** (sağ üstte) – tema, renk, köşe yuvarlaklığı, boyut ve yoğunluk; kendi risk eşikleriniz;
  sonuçta hangi bölümlerin, kenar çubuğunda hangi sekmelerin görüneceği; geçmişin tarayıcıda saklanıp
  saklanmayacağı; ayarları dışa ve içe aktarma. Ayarlar yalnızca tarayıcıda durur, içlerinde adres bulunmaz.
- **Komut paleti** (`Ctrl K`) ve kısayollar: `/` adres kutusu, `,` kontrol merkezi, `1`–`7` sekmeler.

### REST API

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/health` | Servis durumu |
| GET | `/v1/model` | Model sürümü, sistem türü, eşikler |
| POST | `/v1/predict` | `{"url": "...", "aciklama": true, "ayrinti": true}` → risk puanı, düzey, en etkili özellikler; `ayrinti` ile bulgular, puanın oluşumu, tüm özellik katkıları, adres bölümleri ve öneriler |
| POST | `/v1/batch` | `{"urls": ["...", "..."]}` → toplu puanlama |
| POST | `/v1/transform` | `{"url": "..."}` → kaçınma dönüşümleri ve puanları |
| GET | `/v1/metrics` | Deney sonuçları |
| GET | `/v1/analysis` | Derin analiz çıktısı |
| GET | `/v1/stats` | Toplu kullanım sayaçları (URL veya IP içermez) |

Örnek:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/predict -ContentType "application/json" `
  -Body '{"url": "http://paypal.com.secure-login.example.xyz/verify/account?id=42"}'
```

Uyarı düzeyleri: `dusuk`, `orta`, `yuksek`, `belirsiz` (kısaltılmış bağlantılar için).

## 3. Tarayıcı eklentisi

1. Servisi başlatın (bölüm 2).
2. Chrome'da `chrome://extensions` (Edge'de `edge://extensions`) sayfasını açın.
3. **Geliştirici modu**nu açın, **Paketlenmemiş öğe yükle**'ye basıp `extension` klasörünü seçin.
4. Bir siteye gidip araç çubuğundaki kalkan simgesine tıklayın.

Eklenti yalnızca açık sekmenin **adres metnini** yerel servise (`127.0.0.1:8000`) gönderir. İçerik betiği yoktur;
sayfa içeriğine, parolalara veya form verilerine erişmez. Simge üzerindeki işaret: `!` yüksek risk, `?` orta/belirsiz.

## 4. Gizlilik

- Yerel kullanımda servis yalnızca `127.0.0.1` üzerinde dinler. Yerelde de canlıda da adresler diske yazılmaz
  ve günlüğe kaydedilmez; kullanım sekmesi yalnızca sayaç tutar.
- Dil modeli yerelde çalışır; adresler üçüncü taraf bir LLM hizmetine gönderilmez.
- Paneldeki "bu oturumdaki denetimler" listesi yalnızca tarayıcı sekmesinin belleğindedir.
- Oltalama sayfaları hiçbir aşamada ziyaret edilmez; kaçınma dönüşümleri yalnızca metin üzerinde yapılır.

## 5. Canlıya alma (ücretsiz, GPU'suz)

Depodaki `Dockerfile` servisi ve paneli tek imajda çalıştırır; dil modeli imaja gömülür. Hugging Face Spaces'in
ücretsiz CPU ortamı (Docker SDK) için hazırdır: bu deponun kökündeki README başlığı Space ayarlarını içerir.

1. <https://huggingface.co/new-space> adresinden **Docker** türünde boş bir Space açın.
2. Depoyu Space'e gönderin:

```powershell
git remote add space https://huggingface.co/spaces/<kullanıcı>/<space-adı>
git push space main
```

3. İmaj derlenince panel `https://<kullanıcı>-<space-adı>.hf.space` adresinde açılır.

Canlı ayarlar ortam değişkenleriyle verilir (Dockerfile'da tanımlı, Space ayarlarından değiştirilebilir):

| Değişken | Canlı değer | Açıklama |
|---|---|---|
| `PHISHDET_SYSTEM` | `cascade` | Çalışacak aday sistem. GPU olmadığı için kademeli yapı: LLM yalnızca kararsız adreslerde çağrılır |
| `PHISHDET_RATE_LIMIT` | `60` | İstemci başına dakikada en çok adres (0 = sınırsız) |
| `PHISHDET_BATCH_MAX` | `50` | Toplu denetimde istek başına en çok adres |
| `PHISHDET_PUBLIC` | `1` | Panel metinleri canlı ortama göre gösterilir |
| `PHISHDET_TRUST_PROXY` | `1` | İstemci adresi `X-Forwarded-For` başlığından okunur |
| `PHISHDET_DEVICE` | `cpu` | Dil modelinin çalışacağı aygıt |

Deneylerde seçilen sistem birleşik yapıdır ve GPU ile ölçülmüştür. GPU'suz sunucuda LLM'e giden isteklerin
gecikmesi 200 ms hedefinin üzerindedir (geliştirme makinesinde 2 çekirdekle 230–290 ms); güncel değer panelin
**Kullanım** sekmesinde görünür. Tarayıcı eklentisi yalnızca yerel servisle (`127.0.0.1:8000`) çalışır;
canlı servise bağlanması için `extension/manifest.json` içindeki `host_permissions` ve `background.js`
içindeki `DEFAULT_API` değerlerinin canlı adresle değiştirilmesi gerekir.

## 6. Deneyleri baştan üretme

```powershell
$py = ".venv\Scripts\python"
& $py -m phishdet.data.download                         # data/raw/<tarih>/ + manifest.json (SHA-256)
& $py -m phishdet.data.crawl_benign data\raw\<tarih>    # Tranco ana sayfalarından meşru tam URL'ler
& $py -m phishdet.data.prepare data\raw\<tarih>         # temizleme + bölmeler + stats.json
& $py -m phishdet.train <tarih>                         # modeller + puanlar (LLM'siz: --skip-llm)
& $py -m phishdet.evaluate "1.0.0+veri.<tarih>"         # ölçütler, gecikme, seçim, deney raporu
& $py -m phishdet.analysis "1.0.0+veri.<tarih>"         # derin analiz (ablation, kalibrasyon, hata analizi)
& $py -m phishdet.report "1.0.0+veri.<tarih>"           # raporu derin analiz bölümüyle yeniden üretir
& $py scripts\make_notebooks.py "1.0.0+veri.<tarih>"    # not defterlerini üretir ve çalıştırır
```

Çıktılar:

- `data/raw/<tarih>/manifest.json` – kaynak, indirme zamanı, SHA-256
- `data/processed/<tarih>/stats.json` – temizleme ve bölme istatistikleri
- `models/<sürüm>/` – modeller, `meta.json` (hiperparametreler, özellik şeması), `selected.json` (servisin kullandığı sistem)
- `results/<sürüm>/metrics.json` – tüm ölçütler
- `results/<sürüm>/analysis.json` – derin analiz
- `reports/deney_raporu.md`, `reports/figures/`

Sürümleme: veri sürümü indirme tarihidir; model sürümü `paket sürümü + veri sürümü` biçimindedir
(ör. `1.0.0+veri.2026-12-19`). Kod, özellik şeması ve deney ayarları Git ile sürümlenir; büyük veri ve model
dosyaları `.gitignore` ile dışarıda tutulur.

## 7. Testler

```powershell
.venv\Scripts\python -m pytest
```

Testler URL temizleme/ayrıştırma, özellik çıkarımı, kaçınma dönüşümleri, özellik seçimi, eşik/ölçüt hesapları ve
(eğitilmiş model varsa) REST servisini kapsar.

## 8. Yöntem özeti

- **Veri:** oltalama için PhishTank (doğrulanmış, çevrimiçi), meşru için Tranco sıralamasındaki sitelerin ana
  sayfalarından toplanan tam URL'ler. Tranco yalnızca alan adı verdiğinden, yol ve sorgu içeren meşru örnekler
  olmadan model "yolu olan URL oltalamadır" kısa yolunu öğrenir; toplama adımı bunu önler.
- **Bölme:** her kayıtlı alan adı tek bir bölmededir (sızıntı yok). Zamansal test, en son bildirilen oltalama
  kayıtlarından ve eğitimde görülmemiş alan adlarından oluşur.
- **Modeller:** Lojistik Regresyon (açıklanabilir temel model), Rastgele Orman, LightGBM; ayrıca yerelde çalışan
  açık kaynaklı dil modeli (gömme + Lojistik Regresyon, sıfır/az örnekli istem), kademeli yapı (özellik modeli
  kararsızsa LLM) ve birleşik yapı (iki puanın logit ortalaması).
- **Eşik:** yalnızca doğrulama kümesinde, alan adı kümeli bootstrap ile; yanlış pozitif oranının %95'lik üst
  sınırı %1'i aşmayacak biçimde (küçük doğrulama kümesine karşı güvenlik payı).
- **Seçim:** p95 gecikme sınırını sağlayan adaylar arasından doğrulama kümesinin normal ve saldırı uygulanmış
  hallerindeki ortalama PR-AUC'ye göre; fark çok küçükse daha basit olan. Test kümeleri seçimde kullanılmaz.
- **Açıklama:** her tahmin için SHAP tabanlı yerel özellik katkıları.
- **Başarı ölçütleri:** temel modelden yüksek PR-AUC, yanlış pozitif oranı ≤ %1, p95 gecikme ≤ 200 ms
  (`phishdet/config.py`).

Ayrıntılar ve sayılar için `reports/deney_raporu.md` dosyasına bakın.

## 9. Sınırlar

Sistem bir karar destek prototipidir; hiçbir bağlantı için mutlak güvenlik garantisi vermez ve bir güvenlik
ürününün yerini tutmaz. Kısaltılmış bağlantıların hedefi çözülmez, yalnızca işaretlenir. Alan adı kayıt
(WHOIS/RDAP) bilgileri kullanılmaz; model yalnızca URL'den türetilen özelliklerle çalışır.
