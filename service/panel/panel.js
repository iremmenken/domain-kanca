// Web paneli. Tüm metinler textContent ile yazılır; sunucudan gelen değerler HTML olarak yorumlanmaz.
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...children);
  return n;
};
const tr = (x, nd = 3) => Number(x).toFixed(nd).replace(".", ",");
const pct = (x, nd = 1) => "%" + tr(100 * x, nd);
const SYS = { features: "Özellik tabanlı model", llm: "LLM tabanlı model", cascade: "Kademeli yapı", ensemble: "Birleşik yapı" };
let modelInfo = null;
let metricsLoaded = false;
let batchMax = 200;
let usageTimer = null;
const checks = [];

async function api(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  if (!res.ok) {
    let detail = "İstek başarısız oldu (" + res.status + ").";
    try {
      const j = await res.json();
      if (typeof j.detail === "string") detail = j.detail;
    } catch {
      /* gövde JSON değil */
    }
    throw new Error(detail);
  }
  return res.json();
}
function setError(id, msg) {
  const e = $(id);
  e.hidden = !msg;
  e.textContent = msg || "";
}
function levelCell(level, text) {
  const td = el("td", {}, el("span", { className: "pill", textContent: text }));
  td.dataset.level = level;
  return td;
}
function busy(form, on) {
  const b = form.querySelector("button[type=submit]");
  b.disabled = on;
  if (on) {
    b.dataset.label = b.textContent;
    b.textContent = "Denetleniyor…";
  } else if (b.dataset.label) b.textContent = b.dataset.label;
}
function download(name, text, type) {
  const a = el("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// --- sekmeler (adres çubuğundaki #sekme ile doğrudan açılabilir) ---
const tabButtons = [...document.querySelectorAll(".tabs button")];
function showTab(name) {
  if (!tabButtons.some((b) => b.dataset.tab === name)) name = "denetim";
  tabButtons.forEach((x) => x.setAttribute("aria-selected", String(x.dataset.tab === name)));
  document.querySelectorAll(".tab").forEach((t) => (t.hidden = t.id !== "tab-" + name));
  if (name === "sonuclar" && !metricsLoaded) loadMetrics();
  if (name === "analiz") window.loadAnalysis();
  clearInterval(usageTimer);
  if (name === "kullanim") {
    loadUsage();
    usageTimer = setInterval(loadUsage, 10000);
  }
}
tabButtons.forEach((b) =>
  b.addEventListener("click", () => {
    history.replaceState(null, "", "#" + b.dataset.tab);
    showTab(b.dataset.tab);
  })
);
window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));

// --- model bilgisi ---
(async () => {
  try {
    modelInfo = await api("/v1/model");
    $("mi-system").textContent = SYS[modelInfo.sistem];
    $("mi-version").textContent = modelInfo.model_surumu;
    $("mi-features").textContent = modelInfo.ozellik_sayisi + " özellik";
    batchMax = modelInfo.toplu_sinir || 200;
    $("batch-label").textContent = "Her satıra bir adres (en fazla " + batchMax + ")";
    const where = modelInfo.ortam === "canli" ? "Adresler bu sunucuda işlenir; " : "Servis yalnızca bu bilgisayarda çalışır; adresler ";
    $("foot").textContent = "Karar destek prototipidir; hiçbir bağlantı için mutlak güvenlik garantisi vermez. " + where + "kaydedilmez ve üçüncü taraflara gönderilmez.";
    $("u-limits").textContent = modelInfo.istek_siniri_dakika
      ? "İstek sınırı: istemci başına dakikada " + modelInfo.istek_siniri_dakika + " adres; toplu denetimde istek başına en fazla " + batchMax + " adres."
      : "";
  } catch {
    $("mi-system").textContent = "Model bilgisi alınamadı";
  }
})();

// --- tek URL denetimi ---
function fallbackParts(raw) {
  // Servis adres bölümlerini göndermediyse (eski sürüm çalışıyorsa) adres tarayıcıda ayrıştırılır;
  // bu durumda alt alan adı ile kayıtlı alan adı ayrılamaz, ana bilgisayar adının tamamı vurgulanır.
  try {
    const u = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : "http://" + raw);
    return { sema: u.protocol.replace(":", ""), alt_alan_adi: "", kayitli_alan_adi: u.hostname, kapi: u.port ? Number(u.port) : null,
             yol: u.pathname === "/" && !raw.replace(/[?#].*$/, "").endsWith("/") ? "" : u.pathname, sorgu: u.search.slice(1), ip: /^[\d.]+$|^\[/.test(u.hostname) };
  } catch {
    return { sema: "http", alt_alan_adi: "", kayitli_alan_adi: raw, kapi: null, yol: "", sorgu: "", ip: false };
  }
}
function renderAnatomy(p) {
  // Adres bölümlerine ayrılır; kime ait olduğunu belirleyen kayıtlı alan adı vurgulanır.
  const seg = (cls, text) => el("span", { className: cls, textContent: text });
  const parts = [seg("rest", p.sema + "://")];
  if (p.alt_alan_adi) parts.push(seg("sub", p.alt_alan_adi + "."));
  parts.push(seg("reg", p.kayitli_alan_adi));
  const tail = (p.kapi ? ":" + p.kapi : "") + (p.yol || "") + (p.sorgu ? "?" + p.sorgu : "");
  if (tail) parts.push(seg("rest", tail));
  $("r-url").replaceChildren(...parts);
  const strong = (t) => el("strong", { textContent: t });
  const note = $("r-owner");
  if (p.ip) note.replaceChildren("Bu adreste alan adı yok; doğrudan bir IP adresine gidiyor: ", strong(p.kayitli_alan_adi), ".");
  else if (p.alt_alan_adi && p.alt_alan_adi !== "www")
    note.replaceChildren("Bu bağlantı ", strong(p.kayitli_alan_adi), " alan adına gider. Solundaki ", strong(p.alt_alan_adi), " kısmını alan adının sahibi dilediği gibi yazabilir.");
  else note.replaceChildren("Bu bağlantı ", strong(p.kayitli_alan_adi), " alan adına gider.");
}
function renderScale(score) {
  // Bölgelerin genişliği modelin gerçek eşiklerinden gelir.
  const med = modelInfo ? 100 * modelInfo.esikler.orta : 50;
  const high = modelInfo ? 100 * modelInfo.esikler.yuksek : 85;
  const widths = [med, high - med, 100 - high];
  ["low", "mid", "high"].forEach((k, i) => {
    $("z-" + k).style.width = widths[i] + "%";
    $("l-" + k).style.width = widths[i] + "%";
  });
  $("l-mid").textContent = "Orta, " + tr(med, 0) + " üstü";
  $("l-high").textContent = "Yüksek, " + tr(high, 0) + " üstü";
  $("r-pin").style.left = Math.max(0.6, Math.min(99.4, score)) + "%";
}
// --- ayrıntılı inceleme ---
const SEV = { uyari: "Uyarı", dikkat: "Dikkat", bilgi: "Bilgi", olumlu: "Olumlu" };
let lastReport = null;
function contribBar(katki, max) {
  const up = katki > 0;
  const bar = el("i");
  bar.style.width = (100 * Math.abs(katki)) / max + "%";
  const neg = el("span", { className: "neg" });
  const pos = el("span", { className: "pos" });
  if (katki !== 0) (up ? pos : neg).append(bar);
  return el("span", { className: "contrib" }, neg, pos);
}
function renderDetail(r) {
  const a = r.ayrinti;
  ["d-findings-wrap", "d-advice-wrap", "d-score-wrap", "d-all-wrap", "d-address-wrap", "d-download"].forEach((id) => ($(id).hidden = !a));
  $("r-gap").textContent = a ? a.puan.esige_uzaklik : "";
  lastReport = a ? r : null;
  if (!a) return;

  $("d-findings").replaceChildren(
    ...a.bulgular.map((b) => {
      const li = el("li", {}, el("span", { className: "sev", textContent: SEV[b.siddet] }), el("div", {}, el("strong", { textContent: b.baslik }), el("p", { textContent: b.aciklama })));
      li.dataset.sev = b.siddet;
      return li;
    })
  );
  $("d-advice").replaceChildren(...a.oneriler.map((t) => el("li", { textContent: t })));

  const p = a.puan;
  const row = (name, value, note, final) => {
    const fill = el("i");
    const track = el("div", { className: "m-track" }, fill, el("span", { className: "m-tick" }), el("span", { className: "m-tick" }));
    if (value === null) track.classList.add("off");
    else fill.style.width = Math.max(0.8, value) + "%";
    track.children[1].style.left = p.esik_orta + "%";
    track.children[2].style.left = p.esik_yuksek + "%";
    const r2 = el("div", { className: "m-row" + (final ? " final" : "") }, el("span", { className: "m-name", textContent: name }), track, el("span", { className: "m-val", textContent: value === null ? note : tr(value, 1) }));
    if (value !== null) r2.dataset.level = value > p.esik_yuksek ? "yuksek" : value > p.esik_orta ? "orta" : "dusuk";
    return r2;
  };
  $("d-score").replaceChildren(
    row("Özellik modeli", p.ozellik_modeli),
    row("Dil modeli", p.dil_modeli, "çağrılmadı"),
    row("Sonuç", p.sonuc, "", true)
  );
  $("d-method").textContent =
    p.yontem + " Çizgiler orta (" + tr(p.esik_orta, 1) + ") ve yüksek (" + tr(p.esik_yuksek, 1) + ") risk eşikleridir." +
    (p.uyusmazlik ? " İki model bu adreste birbirinden çok farklı puan verdi; sonucu temkinli yorumlayın." : "");

  const max = Math.max(...a.ozellikler.map((f) => Math.abs(f.katki)), 1e-9);
  $("d-all-summary").textContent = "Tüm özellikleri göster (" + (a.ozellikler.length + a.kullanilmayan_ozellikler.length) + ")";
  $("d-all").tBodies[0].replaceChildren(
    ...a.ozellikler.map((f) =>
      el("tr", {}, el("td", { textContent: f.aciklama }), el("td", { className: "val", textContent: f.deger }), numTd((f.katki > 0 ? "+" : f.katki < 0 ? "−" : "") + tr(Math.abs(f.katki), 3)), el("td", { className: "barcol" }, contribBar(f.katki, max)))
    ),
    ...a.kullanilmayan_ozellikler.map((f) =>
      el("tr", { className: "unused" }, el("td", { textContent: f.aciklama }), el("td", { className: "val", textContent: f.deger }), numTd("–"), el("td", { className: "barcol", textContent: "model bu özelliği kullanmıyor" }))
    )
  );

  const d = a.adres;
  const item = (k, v, mono = true) => (v === null || v === undefined || v === "" ? [] : [el("div", {}, el("dt", { textContent: k }), el("dd", { className: mono ? "mono" : "", textContent: v }))]);
  $("d-address").replaceChildren(
    ...item("İncelenen adres", d.temizlenmis_adres),
    ...item("Uzunluk", d.uzunluk + " karakter", false),
    ...item("Şema", d.sema),
    ...item(d.ip ? "IP adresi" : "Kayıtlı alan adı", d.kayitli_alan_adi),
    ...item("Alt alan adı", d.alt_alan_adi),
    ...item("Üst düzey alan adı", d.ust_duzey_alan_adi ? "." + d.ust_duzey_alan_adi : null),
    ...item("Ana bilgisayarın çözülmüş hali", d.ana_bilgisayar_cozulmus),
    ...item("Kapı", d.kapi),
    ...item("Yol", d.yol === "/" ? null : d.yol),
    ...item("Yolun çözülmüş hali", d.yol_cozulmus),
    ...item("Sorgu parametreleri", d.sorgu_parametreleri.map((q) => q.ad + " = " + q.deger).join("\n"))
  );
}
$("d-download").addEventListener("click", () => {
  if (!lastReport) return;
  download("oltalama-raporu.json", JSON.stringify({ olusturma: new Date().toISOString(), ...lastReport }, null, 2), "application/json");
});

function renderResult(r) {
  const box = $("check-result");
  box.hidden = false;
  box.dataset.level = r.duzey;
  renderAnatomy(r.parcalar || fallbackParts($("url").value.trim()));
  $("r-score").textContent = tr(r.risk_puani, 1);
  $("r-level").textContent = r.duzey_etiketi;
  $("r-reason").textContent = r.ozet && r.ozet.neden ? "Başlıca neden: " + r.ozet.neden.charAt(0).toLocaleLowerCase("tr-TR") + r.ozet.neden.slice(1) + "." : "";
  renderScale(r.risk_puani);
  $("r-notes").replaceChildren(...r.notlar.map((n) => el("li", { textContent: n })));
  const max = Math.max(...r.en_etkili_ozellikler.map((f) => Math.abs(f.katki)), 1e-9);
  $("r-features").replaceChildren(
    ...r.en_etkili_ozellikler.map((f) => {
      const up = f.katki > 0;
      return el(
        "li",
        {},
        el("span", { className: "name" }, f.aciklama, el("span", { className: "value", textContent: f.deger })),
        contribBar(f.katki, max),
        el("span", { className: "amount", textContent: f.yon + ", katkı " + (up ? "+" : "−") + tr(Math.abs(f.katki), 2) })
      );
    })
  );
  renderDetail(r);
  $("r-meta").textContent =
    SYS[r.sistem] + " ile puanlandı" + (r.llm_kullanildi ? ", dil modeli kullanıldı" : ", dil modeline gerek kalmadı") + ". Süre " + tr(r.gecikme_ms, 1) + " ms.";
}
function renderChecks() {
  $("history-wrap").hidden = checks.length === 0;
  $("history").tBodies[0].replaceChildren(
    ...checks.map((h) => {
      const open = el("button", { type: "button", className: "rowlink", textContent: h.url });
      open.addEventListener("click", () => {
        $("url").value = h.url;
        renderResult(h);
        $("check-result").scrollIntoView({ behavior: "smooth", block: "start" });
      });
      return el("tr", {}, el("td", { className: "url" }, open), el("td", { className: "num", textContent: tr(h.risk_puani, 1) }), levelCell(h.duzey, h.duzey_etiketi));
    })
  );
}
$("check-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const url = $("url").value.trim();
  if (!url) return;
  setError("check-error");
  busy(ev.target, true);
  try {
    const r = await api("/v1/predict", { url, aciklama: true, ayrinti: true });
    renderResult(r);
    checks.unshift({ url, ...r });
    if (checks.length > 50) checks.pop();
    renderChecks();
  } catch (e) {
    $("check-result").hidden = true;
    setError("check-error", e.message);
  } finally {
    busy(ev.target, false);
  }
});
document.querySelectorAll("[data-example]").forEach((b) =>
  b.addEventListener("click", () => {
    $("url").value = b.dataset.example;
    $("check-form").requestSubmit();
  })
);

// --- toplu denetim ---
let batchRows = [];
function renderBatch() {
  const want = $("batch-filter").value;
  const rows = batchRows.filter((s) => !want || (s.gecerli ? s.duzey === want : want === "gecersiz"));
  $("batch-empty").hidden = rows.length > 0;
  $("batch-wrap").hidden = rows.length === 0;
  $("batch-table").tBodies[0].replaceChildren(
    ...rows.map((s) =>
      s.gecerli
        ? el("tr", {}, el("td"), el("td", { className: "url", textContent: s.url }), el("td", { className: "url dom", textContent: s.kayitli_alan_adi || "" }), el("td", { textContent: s.neden || (s.notlar[0] ? "Kısaltılmış bağlantı" : "–") }), el("td", { textContent: (s.uyari || 0) + " uyarı, " + (s.dikkat || 0) + " dikkat" }), el("td", { className: "num", textContent: tr(s.risk_puani, 1) }), levelCell(s.duzey, s.duzey_etiketi))
        : el("tr", {}, el("td"), el("td", { className: "url", textContent: s.url }), el("td", { textContent: "–" }), el("td", { textContent: "Adres http veya https ile başlayan geçerli bir adres değil" }), el("td", { textContent: "–" }), el("td", { className: "num", textContent: "–" }), el("td", { textContent: "Geçersiz adres" }))
    )
  );
}
$("batch-filter").addEventListener("change", () => renderBatch());
$("batch-csv").addEventListener("click", () => {
  const q = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const n = (v) => (typeof v === "number" ? String(v).replace(".", ",") : "");
  const lines = [["adres", "gercek_alan_adi", "duzey", "risk_puani", "ozellik_modeli_puani", "dil_modeli_puani", "baslica_neden", "uyari_sayisi", "dikkat_sayisi", "bulgular", "puani_en_cok_yukselten_ozellik", "kural_korumasi", "notlar"].join(";")];
  for (const s of batchRows)
    lines.push(
      s.gecerli
        ? [q(s.url), q(s.kayitli_alan_adi), q(s.duzey_etiketi), n(s.risk_puani), n(s.puan && s.puan.ozellik_modeli), n(s.puan && s.puan.dil_modeli), q(s.neden), s.uyari ?? "", s.dikkat ?? "",
            q((s.bulgular || []).filter((b) => b.siddet === "uyari" || b.siddet === "dikkat").map((b) => b.baslik).join(" | ")), q(s.model_nedeni), s.kural_korumasi ? "evet" : "hayır", q((s.notlar || []).join(" "))].join(";")
        : [q(s.url), "", q("Geçersiz adres"), "", "", "", "", "", "", "", "", "", ""].join(";")
    );
  download("toplu-denetim.csv", "\ufeff" + lines.join("\r\n"), "text/csv;charset=utf-8");
});
$("batch-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const urls = $("batch-urls").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  setError("batch-error");
  if (!urls.length) return setError("batch-error", "En az bir adres girin.");
  if (urls.length > batchMax) return setError("batch-error", "En fazla " + batchMax + " adres gönderilebilir (" + urls.length + " girildi).");
  busy(ev.target, true);
  try {
    const { sonuclar } = await api("/v1/batch", { urls });
    const order = { yuksek: 0, orta: 1, belirsiz: 2, dusuk: 3 };
    sonuclar.sort((a, b) => (a.gecerli ? order[a.duzey] : 4) - (b.gecerli ? order[b.duzey] : 4) || (b.risk_puani || 0) - (a.risk_puani || 0));
    batchRows = sonuclar;
    const count = (lv) => sonuclar.filter((s) => s.gecerli && s.duzey === lv).length;
    const stat = (k, v) => el("div", { className: "stat" }, el("div", { className: "k", textContent: k }), el("div", { className: "v", textContent: v }));
    $("batch-summary").hidden = false;
    $("batch-summary").replaceChildren(
      stat("Toplam", sonuclar.length),
      stat("Yüksek risk", count("yuksek")),
      stat("Orta risk", count("orta")),
      stat("Belirsiz", count("belirsiz")),
      stat("Düşük risk", count("dusuk")),
      stat("Geçersiz", sonuclar.filter((s) => !s.gecerli).length)
    );
    $("batch-tools").hidden = false;
    $("batch-filter").value = "";
    renderBatch();
  } catch (e) {
    setError("batch-error", e.message);
  } finally {
    busy(ev.target, false);
  }
});

// --- dayanıklılık denemesi ---
$("tr-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  setError("tr-error");
  busy(ev.target, true);
  try {
    const { sonuclar } = await api("/v1/transform", { url: $("tr-url").value.trim() });
    const base = sonuclar[0];
    // Kısaltma bir kaçınma değil, bilgi kaybıdır; özet cümlesinde ayrı tutulur.
    const variants = sonuclar.slice(1).filter((s) => s.donusum !== "shortener");
    const kept = variants.filter((s) => s.duzey === base.duzey).length;
    const worst = variants.reduce((m, s) => (s.risk_puani < m.risk_puani ? s : m), variants[0]);
    const drop = base.risk_puani - worst.risk_puani;
    $("tr-summary").hidden = false;
    $("tr-summary").textContent =
      "Özgün adres " + tr(base.risk_puani, 1) + " puanla " + base.duzey_etiketi.toLocaleLowerCase("tr-TR") + " düzeyinde. " +
      variants.length + " gizleme yönteminin " + kept + " tanesinde düzey değişmedi. " +
      (drop > 0.05 ? "Puanı en çok düşüren yöntem " + worst.ad.toLocaleLowerCase("tr-TR") + " oldu (" + tr(drop, 1) + " puan)." : "Hiçbir yöntem puanı düşürmedi.");
    $("tr-wrap").hidden = false;
    $("tr-table").tBodies[0].replaceChildren(
      ...sonuclar.map((s, i) => {
        const name = el("td", { textContent: s.ad });
        if (s.egitimde_goruldu !== null) {
          const note = s.donusum === "shortener" ? "hedef gizlenir; Belirsiz gösterilir" : s.egitimde_goruldu ? "model eğitimde gördü" : "model eğitimde görmedi";
          name.append(el("span", { className: "sub", textContent: note }));
        }
        const d = s.risk_puani - base.risk_puani;
        const delta = el("td", { className: "num " + (i === 0 || Math.abs(d) < 0.05 ? "" : d < 0 ? "worse" : "better"), textContent: i === 0 ? "–" : Math.abs(d) < 0.05 ? "0" : (d > 0 ? "+" : "−") + tr(Math.abs(d), 1) });
        return el("tr", {}, name, el("td", { className: "url", textContent: s.url }), el("td", { className: "num", textContent: tr(s.risk_puani, 1) }), delta, levelCell(s.duzey, s.duzey_etiketi));
      })
    );
  } catch (e) {
    $("tr-wrap").hidden = true;
    $("tr-summary").hidden = true;
    setError("tr-error", e.message);
  } finally {
    busy(ev.target, false);
  }
});

// --- model ve sonuçlar ---
const COLS = [
  ["kesinlik", "Kesinlik"],
  ["duyarlilik", "Duyarlılık"],
  ["f1", "F1"],
  ["pr_auc", "PR-AUC"],
  ["roc_auc", "ROC-AUC"],
  ["yanlis_pozitif_orani", "Yanlış pozitif oranı"],
];
const ci = (v) => tr(v.ortalama) + " [" + tr(v.alt) + "–" + tr(v.ust) + "]";
const numTd = (text) => el("td", { className: "num", textContent: text });

async function loadMetrics() {
  let data;
  try {
    data = await api("/v1/metrics");
  } catch (e) {
    return setError("m-error", e.message);
  }
  metricsLoaded = true;
  const R = data.sonuclar;
  const M = R.olcutler;
  const L = data.etiketler;
  const chosen = R.secilen;
  const best = R.adaylar[data.calisan_sistem] ? data.calisan_sistem : chosen;   // tablolar çalışan sisteme göre vurgulanır
  const pm = R.adaylar[best].puan_modeli;
  if (best !== chosen) {
    $("m-running").hidden = false;
    $("m-running").textContent =
      "Deneylerde seçilen sistem " + SYS[chosen] + "; bu sunucu " + SYS[best] + " ile çalışıyor. Aşağıdaki özet bu sunucuda çalışan sisteme aittir. " +
      "Gecikme değerleri deney makinesinde (GPU) ölçülmüştür; bu sunucudaki güncel gecikme Kullanım sekmesindedir.";
  }
  const T = M.test[pm];
  const lat = R.gecikme[best];
  $("m-body").hidden = false;

  const stat = (k, v, s) =>
    el("div", { className: "stat" }, el("div", { className: "k", textContent: k }), el("div", { className: "v", textContent: v }), el("div", { className: "s", textContent: s || "" }));
  $("m-stats").replaceChildren(
    stat(best === chosen ? "Seçilen sistem" : "Çalışan sistem", SYS[best], L[pm]),
    stat("PR-AUC (normal test)", tr(T.pr_auc.deger), "zamansal " + tr(M.temporal_test[pm].pr_auc.deger)),
    stat("Duyarlılık", pct(T.duyarlilik.deger), "yüksek risk eşiğinde"),
    stat("Yanlış pozitif oranı", pct(T.yanlis_pozitif_orani.deger, 2), "hedef ≤ " + pct(R.hedefler.fpr, 0)),
    stat("p95 gecikme", lat ? tr(lat.p95_ms, 1) + " ms" : "–", lat ? "ortanca " + tr(lat.ortanca_ms, 1) + " ms" : "")
  );

  const goal = (name, target, actual, ok) =>
    el("tr", {}, el("td", { textContent: name }), el("td", { textContent: target }), el("td", { textContent: actual }), el("td", { className: ok ? "ok" : "bad", textContent: ok ? "Sağlandı" : "Sağlanmadı" }));
  const lr = M.test.lr.pr_auc.deger;
  const goals = [
    goal("Temel modele (Lojistik Regresyon) göre daha yüksek PR-AUC", "> " + tr(lr), tr(T.pr_auc.deger), T.pr_auc.deger > lr),
    goal("Yanlış pozitif oranı (normal test)", "≤ " + pct(R.hedefler.fpr, 0), pct(T.yanlis_pozitif_orani.deger, 2), T.yanlis_pozitif_orani.deger <= R.hedefler.fpr),
  ];
  if (lat) goals.push(goal("p95 gecikme (süreç içi, açıklama dahil)", "≤ " + R.hedefler.p95_ms + " ms", tr(lat.p95_ms, 1) + " ms", lat.p95_ms <= R.hedefler.p95_ms));
  if (R.api) goals.push(goal("p95 gecikme (HTTP uçtan uca)", "≤ " + R.hedefler.p95_ms + " ms", tr(R.api.p95_ms, 1) + " ms", R.api.p95_ms <= R.hedefler.p95_ms));
  $("m-goals").tBodies[0].replaceChildren(...goals);

  $("m-rule").textContent =
    "Seçim kuralı: " + R.secim_kurali;
  $("m-cands").tBodies[0].replaceChildren(
    ...Object.entries(R.adaylar).map(([n, c]) => {
      const s = R.aday_ozetleri[n];
      const l = R.gecikme[n];
      return el(
        "tr",
        { className: n === best ? "selected" : "" },
        el("td", { textContent: SYS[n] + (n === chosen ? " (seçilen)" : "") + (n === best && best !== chosen ? " (bu sunucuda)" : "") }),
        el("td", { textContent: L[c.puan_modeli] }),
        numTd(tr(s.pr_auc.test)),
        numTd(tr(s.pr_auc.temporal_test)),
        numTd(tr(s.pr_auc.adv_combined)),
        numTd(pct(s.test_fpr, 2)),
        numTd(l ? tr(l.ortanca_ms, 1) + " / " + tr(l.p95_ms, 1) : "–"),
        numTd(l ? pct(l.llm_cagri_orani) : "–")
      );
    })
  );

  const sets = [["test", "Normal test"], ["temporal_test", "Zamansal test"], ...Object.entries(data.donusumler).map(([k, v]) => ["adv_" + k, "Saldırı: " + v.ad])];
  const sel = $("m-set");
  sel.replaceChildren(...sets.map(([k, name]) => el("option", { value: k, textContent: name })));
  const drawSet = () => {
    const t = $("m-table");
    t.tHead.replaceChildren(el("tr", {}, el("th", { textContent: "Model" }), ...COLS.map(([, c]) => el("th", { className: "num", textContent: c }))));
    t.tBodies[0].replaceChildren(
      ...Object.entries(M[sel.value]).map(([m, d]) => el("tr", { className: m === pm ? "selected" : "" }, el("td", { textContent: L[m] }), ...COLS.map(([k]) => numTd(ci(d[k])))))
    );
  };
  sel.addEventListener("change", drawSet);
  drawSet();

  const names = Object.keys(data.donusumler);
  const rb = $("m-robust");
  rb.tHead.replaceChildren(
    el(
      "tr",
      {},
      el("th", { textContent: "Model" }),
      el("th", { className: "num", textContent: "Temiz" }),
      ...names.map((n) => el("th", { className: "num", textContent: data.donusumler[n].ad + (data.donusumler[n].yalniz_test ? " (yalnız test)" : "") }))
    )
  );
  rb.tBodies[0].replaceChildren(
    ...Object.keys(M.test)
      .filter((m) => m !== "llm_zero" && m !== "llm_few")
      .map((m) =>
        el(
          "tr",
          { className: m === pm ? "selected" : "" },
          el("td", { textContent: L[m] }),
          numTd(pct(M.adv_clean_reference[m].duyarlilik.deger)),
          ...names.map((n) => numTd(pct(M["adv_" + n][m].duyarlilik.deger)))
        )
      )
  );

  if (data.veri) {
    const TRN = { train: "Eğitim", val: "Doğrulama", test: "Normal test", temporal_test: "Zamansal test" };
    $("m-data").tBodies[0].replaceChildren(
      ...Object.entries(data.veri.bolmeler).map(([k, v]) =>
        el("tr", {}, el("td", { textContent: TRN[k] || k }), ...["toplam", "oltalama", "mesru", "alan_adi"].map((c) => numTd(v[c].toLocaleString("tr-TR"))))
      )
    );
  }
  const ALT = { "pr_egrileri.png": "Kesinlik-duyarlılık eğrileri", "shap_onem.png": "SHAP özellik önemi" };
  $("m-figs").replaceChildren(...data.sekiller.map((f) => el("img", { src: "/figures/" + f, alt: ALT[f] || f, loading: "lazy" })));
}

// --- kullanım istatistikleri (yalnızca sayaçlar) ---
function duration(sec) {
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? d + " gün " + h + " sa" : h ? h + " sa " + m + " dk" : m ? m + " dk" : sec + " sn";
}
async function loadUsage() {
  let u;
  try {
    u = await api("/v1/stats");
  } catch (e) {
    return setError("u-error", e.message);
  }
  setError("u-error");
  const stat = (k, v, s) =>
    el("div", { className: "stat" }, el("div", { className: "k", textContent: k }), el("div", { className: "v", textContent: v }), el("div", { className: "s", textContent: s || "" }));
  const n = u.toplam_denetim;
  $("u-stats").replaceChildren(
    stat("Denetlenen adres", n.toLocaleString("tr-TR"), "geçersiz: " + u.gecersiz_adres.toLocaleString("tr-TR")),
    stat("Yüksek risk", n ? pct(u.duzeyler.yuksek / n) : "–", u.duzeyler.yuksek.toLocaleString("tr-TR") + " adres"),
    stat("Ortanca gecikme", u.gecikme ? tr(u.gecikme.ortanca_ms, 1) + " ms" : "–", u.gecikme ? "p95 " + tr(u.gecikme.p95_ms, 1) + " ms, son " + u.gecikme.ornek + " istekte" : ""),
    stat("LLM çağrı oranı", u.llm_cagri_orani === null ? "–" : pct(u.llm_cagri_orani), "puanlamada dil modeli kullanılan istekler"),
    stat("Sınıra takılan istek", u.sinira_takilan_istek.toLocaleString("tr-TR"), "istek sınırı nedeniyle reddedilen"),
    stat("Çalışma süresi", duration(u.calisma_suresi_sn), "son yeniden başlatmadan beri")
  );
  const NAMES = { yuksek: "Yüksek risk", orta: "Orta risk", belirsiz: "Belirsiz", dusuk: "Düşük risk" };
  $("u-levels").replaceChildren(
    ...Object.entries(NAMES).map(([k, name]) => {
      const c = u.duzeyler[k] || 0;
      const fill = el("div", { className: "bar-fill" });
      fill.style.width = (n ? (100 * c) / n : 0) + "%";
      const row = el("div", { className: "bar-row" }, el("span", { className: "bar-name", textContent: name }), el("div", { className: "bar-track" }, fill), el("span", { className: "bar-val", textContent: c.toLocaleString("tr-TR") + (n ? " adres, " + pct(c / n) : "") }));
      row.dataset.level = k;
      return row;
    })
  );
  $("u-updated").textContent = "Son güncelleme " + new Date().toLocaleTimeString("tr-TR") + ". Sayılar 10 saniyede bir yenilenir.";
}

// --- başlangıç: #sekme ve ?url= desteği ---
showTab(location.hash.slice(1));
const initialUrl = new URLSearchParams(location.search).get("url");
if (initialUrl) {
  $("url").value = initialUrl;
  $("tr-url").value = initialUrl;
  $("check-form").requestSubmit();
  if (location.hash === "#dayaniklilik") $("tr-form").requestSubmit();
}
