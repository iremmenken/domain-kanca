// Kontrol merkezi: görünüm, kişisel eşikler, sonuç bölümleri, sekmeler, geçmiş, komut paleti, kısayollar,
// karşılaştırma. Ayarlar yalnızca bu tarayıcıda (localStorage) durur; içlerinde adres yoktur.
// Geçmiş, kullanıcı açıkça isterse aynı yerde saklanır; sunucuya hiçbir durumda gönderilmez.
(() => {
  const KEY = "phishdet.ayarlar", HKEY = "phishdet.gecmis";
  const DEF = {
    tema: "acik", renk: "lavanta", kose: 16, olcek: 100, yogunluk: "rahat", hareket: true, dar: false,
    esikModu: "model", esikOrta: null, esikYuksek: null, gizli: [], gizliSekme: [],
    yapistir: true, kaydir: true, gecmisSakla: false, sunum: false,
  };
  const RENK = { lavanta: ["Lavanta", "#6b4fe0"], nane: ["Nane", "#0b8372"], gok: ["Gök", "#2468d8"], bogurtlen: ["Böğürtlen", "#a436b8"], mandalina: ["Mandalina", "#c2560c"] };
  const BLOK = { olcek: "Risk ölçeği", bulgular: "Adreste saptananlar", oneri: "Ne yapmalı", puan: "Puan nasıl oluştu", ozellik: "En etkili özellikler", adres: "Adresin bölümleri" };
  const SEKME = { denetim: "Adres denetimi", toplu: "Toplu denetim", karsilastir: "Karşılaştırma", dayaniklilik: "Dayanıklılık denemesi", sonuclar: "Model ve sonuçlar", analiz: "Derin analiz", kullanim: "Kullanım" };
  const LBL = { dusuk: "Düşük risk", orta: "Orta risk", yuksek: "Yüksek risk", belirsiz: "Belirsiz" };

  function clean(o) {
    // Yalnızca bilinen anahtarlar ve doğru türler kabul edilir (içe aktarılan dosya güvenilmezdir).
    const s = { ...DEF };
    if (!o || typeof o !== "object") return s;
    for (const k of Object.keys(DEF)) {
      const v = o[k], d = DEF[k];
      if (v === undefined) continue;
      if (Array.isArray(d)) { if (Array.isArray(v)) s[k] = v.filter((x) => typeof x === "string").slice(0, 20); }
      else if (d === null) { if (v === null || (typeof v === "number" && v >= 0 && v <= 100)) s[k] = v; }
      else if (typeof v === typeof d) s[k] = v;
    }
    if (!["acik", "koyu", "sistem"].includes(s.tema)) s.tema = DEF.tema;
    if (!RENK[s.renk]) s.renk = DEF.renk;
    s.kose = Math.min(28, Math.max(0, s.kose));
    s.olcek = Math.min(125, Math.max(85, s.olcek));
    return s;
  }
  let S;
  try { S = clean(JSON.parse(localStorage.getItem(KEY))); } catch { S = { ...DEF }; }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { /* depolama kapalı */ } };
  const darkMq = matchMedia("(prefers-color-scheme: dark)");
  const isDark = () => S.tema === "koyu" || (S.tema === "sistem" && darkMq.matches);
  function applyLook() {
    const d = document.documentElement;
    d.dataset.theme = isDark() ? "dark" : "light";
    d.dataset.renk = S.renk;
    d.dataset.yogunluk = S.yogunluk;
    d.dataset.hareket = S.hareket ? "var" : "yok";
    d.dataset.dar = S.dar ? "1" : "0";
    d.dataset.sunum = S.sunum ? "1" : "0";
    d.dataset.gizle = S.gizli.join(" ");
    d.style.setProperty("--r", S.kose + "px");
    d.style.setProperty("--olcek", String(S.olcek / 100));
  }
  applyLook();                       // sayfa çizilmeden önce: yanlış temayla parlama olmaz
  darkMq.addEventListener("change", applyLook);

  document.addEventListener("DOMContentLoaded", () => {
    // panel.js'in genel yardımcıları ($, el, tr, api, download, busy, levelCell, showTab, checks...) burada hazırdır.
    const toast = (msg) => {
      const t = el("div", { className: "toast", textContent: msg });
      $("k-toasts").append(t);
      setTimeout(() => t.remove(), 2600);
    };
    const go = (name) => {
      history.replaceState(null, "", "#" + name);
      showTab(name);
    };

    // ---------- eşikler: modelin kendi eşikleri veya kullanıcının seçtikleri ----------
    const thr = () => {
      const m = modelInfo && modelInfo.esikler;
      const mo = m ? 100 * m.orta : 50, mh = m ? 100 * m.yuksek : 85;
      return S.esikModu === "ozel" && S.esikOrta !== null && S.esikYuksek !== null ? { orta: S.esikOrta, yuksek: S.esikYuksek, ozel: true, mo, mh } : { orta: mo, yuksek: mh, ozel: false, mo, mh };
    };
    const view = (r) => {
      const t = thr();
      if (!t.ozel || r.gecerli === false || r.duzey === "belirsiz" || typeof r.risk_puani !== "number") return r;
      let d = r.risk_puani > t.yuksek ? "yuksek" : r.risk_puani > t.orta ? "orta" : "dusuk";
      const rank = ["dusuk", "orta", "yuksek"];                // resmi kurum taklidi: eşik ne olursa olsun kuralın düzeyinden aşağı inmez
      if (r.kural_duzeyi && rank.indexOf(d) < rank.indexOf(r.kural_duzeyi)) d = r.kural_duzeyi;
      return { ...r, duzey: d, duzey_etiketi: LBL[d], model_duzeyi: r.duzey_etiketi, kullanici_esikleri: { orta: t.orta, yuksek: t.yuksek } };
    };

    // ---------- tek sonuç ----------
    let lastRaw = null;
    window.renderScale = (score) => {
      const t = thr(), widths = [t.orta, t.yuksek - t.orta, 100 - t.yuksek];
      ["low", "mid", "high"].forEach((k, i) => {
        $("z-" + k).style.width = widths[i] + "%";
        $("l-" + k).style.width = widths[i] + "%";
      });
      $("l-mid").textContent = "Orta, " + tr(t.orta, 0) + " üstü";
      $("l-high").textContent = "Yüksek, " + tr(t.yuksek, 0) + " üstü";
      $("r-pin").style.left = Math.max(0.6, Math.min(99.4, score)) + "%";
    };
    const baseResult = renderResult;
    window.renderResult = (r, quiet) => {
      lastRaw = r;
      const v = view(r), t = thr();
      baseResult(v);
      $("k-intro").hidden = true;
      $("r-ring").style.strokeDashoffset = String(326.73 * (1 - Math.max(0, Math.min(100, v.risk_puani)) / 100));
      const own = $("k-own");
      own.hidden = !v.kullanici_esikleri;
      if (v.kullanici_esikleri) {
        own.textContent = "Düzey sizin eşiklerinize göre belirlendi (orta " + tr(t.orta, 1) + ", yüksek " + tr(t.yuksek, 1) + "). Modelin kendi kararı: " + r.duzey_etiketi + ". Aşağıdaki öneriler ve açıklamalar modelin kendi kararına göre yazılmıştır.";
        $("r-gap").textContent = "";
      }
      if (!quiet && S.kaydir) $("check-result").scrollIntoView({ behavior: S.hareket ? "smooth" : "auto", block: "nearest" });
    };
    const summaryText = (r) => {
      const v = view(r);
      return [r.url || $("url").value.trim(), v.duzey_etiketi + ", risk puanı " + tr(v.risk_puani, 1) + " / 100", r.ozet && r.ozet.neden ? "Başlıca neden: " + r.ozet.neden : "", r.parcalar ? "Gerçek alan adı: " + r.parcalar.kayitli_alan_adi : ""].filter(Boolean).join("\n");
    };
    $("k-copy").addEventListener("click", async () => {
      if (!lastRaw) return;
      try {
        await navigator.clipboard.writeText(summaryText(lastRaw));
        toast("Özet panoya kopyalandı");
      } catch {
        toast("Panoya yazılamadı; tarayıcı izin vermedi");
      }
    });
    $("k-to-robust").addEventListener("click", () => {
      $("tr-url").value = $("url").value.trim();
      go("dayaniklilik");
      $("tr-form").requestSubmit();
    });
    $("k-to-compare").addEventListener("click", () => {
      $("c-a").value = $("url").value.trim();
      $("c-b").value = "";
      go("karsilastir");
      $("c-b").focus();
    });
    $("k-paste").addEventListener("click", async () => {
      try {
        const t = (await navigator.clipboard.readText()).trim();
        if (!t) return toast("Pano boş");
        $("url").value = t;
        $("check-form").requestSubmit();
      } catch {
        toast("Pano okunamadı; adresi Ctrl+V ile yapıştırın");
        $("url").focus();
      }
    });
    $("url").addEventListener("paste", () => {
      if (S.yapistir) setTimeout(() => $("url").value.trim() && $("check-form").requestSubmit(), 0);
    });

    // ---------- geçmiş ----------
    const persist = () => {
      try {
        if (S.gecmisSakla) localStorage.setItem(HKEY, JSON.stringify(checks));
        else localStorage.removeItem(HKEY);
      } catch { /* depolama dolu veya kapalı */ }
    };
    window.renderChecks = () => {
      const q = $("h-search").value.trim().toLocaleLowerCase("tr-TR");
      const rows = checks.filter((h) => !q || h.url.toLocaleLowerCase("tr-TR").includes(q));
      $("history-wrap").hidden = checks.length === 0;
      $("h-empty").hidden = rows.length > 0;
      $("h-note").textContent = "Bir satıra tıklayınca o adresin sonucu yeniden açılır. " + (S.gecmisSakla ? "Liste bu tarayıcıda saklanıyor; sunucuda tutulmaz. Kontrol merkezinden kapatabilirsiniz." : "Liste yalnızca bu sekmenin belleğindedir; sekme kapanınca silinir, sunucuda tutulmaz.");
      $("history").tBodies[0].replaceChildren(
        ...rows.map((h) => {
          const v = view(h);
          const open = el("button", { type: "button", className: "rowlink", textContent: h.url });
          open.addEventListener("click", () => {
            $("url").value = h.url;
            renderResult(h);
          });
          const del = el("button", { type: "button", className: "icon-btn", textContent: "×", title: "Bu adresi listeden sil" });
          del.addEventListener("click", () => {
            checks.splice(checks.indexOf(h), 1);
            renderChecks();
          });
          return el("tr", {}, el("td", { className: "url" }, open), el("td", { className: "num", textContent: tr(h.risk_puani, 1) }), levelCell(v.duzey, v.duzey_etiketi), el("td", { className: "num" }, del));
        })
      );
      // oturum özeti: düzeylere göre dağılım
      const NAMES = { yuksek: "yüksek risk", orta: "orta risk", belirsiz: "belirsiz", dusuk: "düşük risk" };
      const counts = Object.keys(NAMES).map((k) => [k, checks.filter((h) => view(h).duzey === k).length]).filter(([, n]) => n);
      $("h-overview").replaceChildren(
        el("div", { className: "ov-bar" }, ...counts.map(([k, n]) => {
          const part = el("span", { title: n + " " + NAMES[k] });
          part.dataset.level = k;
          part.style.flexGrow = String(n);
          return part;
        })),
        el("p", { className: "ov-text", textContent: checks.length + " adres denetlendi: " + counts.map(([k, n]) => n + " " + NAMES[k]).join(", ") + "." })
      );
      persist();
    };
    $("h-search").addEventListener("input", renderChecks);
    const clearHistory = () => {
      if (!checks.length) return toast("Geçmiş zaten boş");
      checks.length = 0;
      renderChecks();
      toast("Geçmiş temizlendi");
    };
    $("h-clear").addEventListener("click", clearHistory);
    $("h-csv").addEventListener("click", () => {
      const q = (x) => '"' + String(x ?? "").replaceAll('"', '""') + '"';
      const lines = ["adres;gercek_alan_adi;risk_puani;duzey", ...checks.map((h) => [q(h.url), q(h.parcalar && h.parcalar.kayitli_alan_adi), String(h.risk_puani).replace(".", ","), q(view(h).duzey_etiketi)].join(";"))];
      download("denetim-gecmisi.csv", "\ufeff" + lines.join("\r\n"), "text/csv;charset=utf-8");
    });
    if (S.gecmisSakla) {
      try {
        const old = JSON.parse(localStorage.getItem(HKEY));
        if (Array.isArray(old)) checks.push(...old.filter((h) => h && typeof h.url === "string" && typeof h.risk_puani === "number").slice(0, 50));
      } catch { /* bozuk kayıt yok sayılır */ }
      if (checks.length) renderChecks();
    }

    // ---------- toplu denetim: düzeyler ve özet seçili eşiklere göre ----------
    // ---------- toplu denetim: ayrıntılı tablo ----------
    let bRaw = null, bView = null;
    const bOpen = new Set();
    const SORT_KEYS = [null, "url", "kayitli_alan_adi", null, "bulgu", "risk_puani", ""];      // "" : varsayılan sıra (düzeye göre)
    const bSort = { key: "", dir: 1 };
    const batchHeads = [...$("batch-table").tHead.rows[0].cells];
    batchHeads.forEach((th, i) => {
      if (SORT_KEYS[i] === null) return;
      const b = el("button", { type: "button", className: "sort", textContent: th.textContent, title: "Bu sütuna göre sırala" });
      th.replaceChildren(b);
      b.addEventListener("click", () => {
        bSort.dir = bSort.key === SORT_KEYS[i] ? -bSort.dir : SORT_KEYS[i] === "risk_puani" || SORT_KEYS[i] === "bulgu" ? -1 : 1;
        bSort.key = SORT_KEYS[i];
        if (bRaw) renderBatch();
      });
    });
    const meter = (name, value, t, note, final) => {
      const none = value === null || value === undefined;
      const fill = el("i"), a = el("span", { className: "m-tick" }), b = el("span", { className: "m-tick" });
      const track = el("div", { className: "m-track" + (none ? " off" : "") }, fill, a, b);
      if (!none) fill.style.width = Math.max(0.8, value) + "%";
      a.style.left = t.orta + "%";
      b.style.left = t.yuksek + "%";
      const r = el("div", { className: "m-row" + (final ? " final" : "") }, el("span", { className: "m-name", textContent: name }), track, el("span", { className: "m-val", textContent: none ? note : tr(value, 1) }));
      if (!none) r.dataset.level = value > t.yuksek ? "yuksek" : value > t.orta ? "orta" : "dusuk";
      return r;
    };
    const gapText = (v, t) =>
      v > t.yuksek ? "Yüksek risk eşiğinin " + tr(v - t.yuksek, 1) + " puan üstünde."
        : v > t.orta ? "Orta risk eşiğinin " + tr(v - t.orta, 1) + " puan üstünde, yüksek risk eşiğinin " + tr(t.yuksek - v, 1) + " puan altında."
          : "Orta risk eşiğinin " + tr(t.orta - v, 1) + " puan altında.";
    const chip = (text, sev) => {
      const c = el("span", { className: "b-chip", textContent: text });
      if (sev) c.dataset.sev = sev;
      return c;
    };
    const bReason = (s) =>
      s.neden || (s.duzey === "belirsiz" ? "Kısaltılmış bağlantı: hedef bilinmiyor"
        : s.duzey !== "dusuk" && s.model_nedeni ? "Bilinen bir işaret yok. Puanı en çok yükselten: " + s.model_nedeni
          : "Bilinen bir risk işareti yok");
    const bDetail = (s) => {
      const t = thr(), p = s.puan || {}, finds = s.bulgular || [], feats = s.ozellikler || [];
      const left = el("div", {}, el("h4", { textContent: "Adreste saptananlar" }),
        finds.length
          ? el("ul", { className: "findings" }, ...finds.map((b) => {
            const li = el("li", {}, el("span", { className: "sev", textContent: SEV[b.siddet] || b.siddet }), el("div", {}, el("strong", { textContent: b.baslik }), el("p", { textContent: b.aciklama })));
            li.dataset.sev = b.siddet;
            return li;
          }))
          : el("p", { className: "caption", textContent: "Adres metninde kayda değer bir şey saptanmadı." }));
      const notes = [gapText(s.risk_puani, t) + (t.ozel ? " (kendi eşiklerinize göre)" : "")];
      if (p.uyusmazlik) notes.push("İki model bu adreste birbirinden çok farklı puan verdi; sonucu temkinli yorumlayın.");
      if (!s.neden && s.duzey !== "dusuk" && s.duzey !== "belirsiz") notes.push("Bu adreste bilinen bir risk kalıbı yok; düzey yalnızca model puanından geliyor. Böyle sonuçlar yanlış alarm olabilir.");
      for (const n of s.notlar || []) notes.push(n);
      const right = el("div", {}, el("h4", { textContent: "Puan nasıl oluştu" }),
        el("div", { className: "b-meters" }, meter("Özellik modeli", p.ozellik_modeli, t), meter("Dil modeli", p.dil_modeli, t, "çağrılmadı"), meter("Sonuç", s.risk_puani, t, "", true)),
        ...notes.map((n) => el("p", { className: "caption", textContent: n })),
        ...(feats.length ? [el("h4", { textContent: "Özellik modelini en çok etkileyenler" }),
          el("table", { className: "b-feats" }, el("tbody", {}, ...feats.map((f) => {
            const row = el("tr", {}, el("td", { textContent: f.aciklama }), el("td", { className: "val", textContent: f.deger }),
              el("td", { className: "num", textContent: (f.katki > 0 ? "+" : f.katki < 0 ? "−" : "") + tr(Math.abs(f.katki), 3) }), el("td", { className: "dir", textContent: f.yon }));
            row.dataset.dir = f.katki > 0 ? "up" : f.katki < 0 ? "down" : "";
            return row;
          })))] : []));
      const act = (text, fn) => {
        const b = el("button", { type: "button", className: "plain", textContent: text });
        b.addEventListener("click", fn);
        return b;
      };
      const pr = s.parcalar || {};
      const facts = [["Gerçek alan adı", s.kayitli_alan_adi], ["Alt alan adı", pr.alt_alan_adi || "yok"], ["Şema", pr.sema], ["Yol", pr.yol && pr.yol !== "/" ? pr.yol : "yok"], ["Sorgu", pr.sorgu || "yok"], ["İşlem süresi", s.gecikme_ms != null ? tr(s.gecikme_ms, 0) + " ms" : "–"]];
      const actions = el("div", { className: "b-actions" },
        el("dl", { className: "b-parts" }, ...facts.map(([k, v]) => el("div", {}, el("dt", { textContent: k }), el("dd", { textContent: v == null || v === "" ? "–" : v })))),
        el("div", { className: "row wrap" },
          act("Tam incelemeyi aç", () => {
            $("url").value = s.url;
            go("denetim");
            $("check-form").requestSubmit();
          }),
          act("Dayanıklılığını dene", () => {
            $("tr-url").value = s.url;
            go("dayaniklilik");
          }),
          act("Adresi kopyala", () => navigator.clipboard.writeText(s.url).then(() => toast("Adres panoya kopyalandı"), () => toast("Panoya yazılamadı; tarayıcı izin vermedi")))));
      const td = el("td", {}, el("div", { className: "b-detail-in" }, left, right), actions);
      td.colSpan = 7;
      return el("tr", { className: "b-detail" }, td);
    };
    const bRow = (s) => {
      if (!s.gecerli)
        return [el("tr", { className: "b-invalid" }, el("td"), el("td", { className: "url", textContent: s.url }), el("td", { textContent: "–" }), el("td", { textContent: "Adres http veya https ile başlayan geçerli bir adres değil" }), el("td", { textContent: "–" }), el("td", { className: "num", textContent: "–" }), el("td", { textContent: "Geçersiz adres" }))];
      const open = bOpen.has(s.url);
      const btn = el("button", { type: "button", className: "b-exp", title: open ? "Ayrıntıyı kapat" : "Ayrıntıyı aç" });
      btn.setAttribute("aria-expanded", String(open));
      btn.setAttribute("aria-label", "Ayrıntı: " + s.url);
      const chips = [];
      if (s.uyari) chips.push(chip(s.uyari + " uyarı", "uyari"));
      if (s.dikkat) chips.push(chip(s.dikkat + " dikkat", "dikkat"));
      if (s.kural_korumasi) chips.push(chip("kural koruması", "kural"));
      if (s.puan && s.puan.uyusmazlik) chips.push(chip("modeller ayrışıyor", "ayri"));
      const fill = el("i");
      fill.style.width = Math.max(2, s.risk_puani) + "%";
      const row = el("tr", { className: "b-row" + (open ? " open" : "") }, el("td", { className: "b-expcell" }, btn), el("td", { className: "url", textContent: s.url }), el("td", { className: "url dom", textContent: s.kayitli_alan_adi || "" }),
        el("td", { className: "b-reason", textContent: bReason(s) }), el("td", { className: "b-chips" }, ...(chips.length ? chips : ["–"])),
        el("td", { className: "num b-score" }, el("span", { textContent: tr(s.risk_puani, 1) }), el("div", { className: "b-mini" }, fill)), levelCell(s.duzey, s.duzey_etiketi));
      row.dataset.level = s.duzey;
      row.dataset.url = s.url;
      row.addEventListener("click", (ev) => {
        if (ev.target.closest("button, a") && !ev.target.closest(".b-exp")) return;
        if (String(getSelection()) && !ev.target.closest(".b-exp")) return;         // metin seçerken açılıp kapanmasın
        bOpen.has(s.url) ? bOpen.delete(s.url) : bOpen.add(s.url);
        renderBatch();
      });
      return open ? [row, bDetail(s)] : [row];
    };
    const bInsight = (rows) => {
      const ok = rows.filter((s) => s.gecerli);
      const box = $("b-insight");
      box.hidden = !ok.length;
      if (!ok.length) return;
      const count = (lv) => ok.filter((s) => s.duzey === lv).length;
      const bar = el("div", { className: "ov-bar", role: "img" });
      const parts = [];
      for (const lv of ["yuksek", "orta", "belirsiz", "dusuk"]) {
        const n = count(lv);
        if (!n) continue;
        const seg = el("span", { title: LBL[lv] + ": " + n });
        seg.dataset.level = lv;
        seg.style.flex = n + " 1 0";
        bar.append(seg);
        parts.push(LBL[lv].toLocaleLowerCase("tr") + " " + n + " (" + pct(n / ok.length, 0) + ")");
      }
      bar.setAttribute("aria-label", "Düzey dağılımı: " + parts.join(", "));
      const top = ok.reduce((a, b) => (b.risk_puani > a.risk_puani ? b : a));
      const risky = count("yuksek") + count("orta");
      const doms = new Set(ok.map((s) => s.kayitli_alan_adi));
      const ms = ok.reduce((a, s) => a + (s.gecikme_ms || 0), 0);
      const fact = (k, v, sub) => el("div", {}, el("dt", { textContent: k }), el("dd", { textContent: v }), ...(sub ? [el("small", { textContent: sub })] : []));
      box.replaceChildren(
        bar,
        el("p", { className: "ov-text", textContent: ok.length + " geçerli adresin " + risky + " tanesi orta risk veya üstünde. Dağılım: " + parts.join(", ") + "." }),
        el("dl", { className: "b-facts" },
          fact("Ortalama puan", tr(ok.reduce((a, s) => a + s.risk_puani, 0) / ok.length, 1)),
          fact("En yüksek puan", tr(top.risk_puani, 1), top.kayitli_alan_adi),
          fact("Farklı alan adı", doms.size, doms.size < ok.length ? "bazı adresler aynı siteye gidiyor" : ""),
          fact("Uyarı taşıyan adres", ok.filter((s) => s.uyari).length),
          fact("Modellerin ayrıştığı adres", ok.filter((s) => s.puan && s.puan.uyusmazlik).length),
          fact("Kural korumasıyla yükselen", ok.filter((s) => s.kural_korumasi).length),
          fact("Toplam işlem süresi", ms >= 1000 ? tr(ms / 1000, 1) + " sn" : tr(ms, 0) + " ms", "adres başına " + tr(ms / ok.length, 0) + " ms")));
    };
    // ---------- toplu denetim: grafikler ----------
    const NS = "http://www.w3.org/2000/svg";
    const sv = (tag, attrs = {}, text) => {
      const n = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
      if (text !== undefined) n.textContent = text;
      return n;
    };
    const bTip = el("div", { className: "tip" });
    bTip.hidden = true;
    document.body.append(bTip);
    const tipOn = (ev, lines) => {
      bTip.replaceChildren(el("strong", { textContent: lines[0] }), ...lines.slice(1).map((l) => el("div", { textContent: l })));
      bTip.hidden = false;
      bTip.style.left = Math.max(8, Math.min(ev.clientX + 14, innerWidth - bTip.offsetWidth - 8)) + "px";
      bTip.style.top = Math.max(8, ev.clientY - bTip.offsetHeight - 12) + "px";
    };
    const tipOff = () => (bTip.hidden = true);
    const short = (u) => (u.length > 64 ? u.slice(0, 61) + "…" : u);
    const openRow = (s) => {
      bOpen.add(s.url);
      $("batch-filter").value = "";
      $("b-search").value = "";
      renderBatch();
      const row = [...document.querySelectorAll("#batch-table tr.b-row")].find((r) => r.dataset.url === s.url);
      if (row) row.scrollIntoView({ block: "center", behavior: S.hareket === "az" ? "auto" : "smooth" });
    };
    const dot = (svg, s, cx, cy, r, lines) => {
      const c = sv("circle", { cx, cy, r, class: "b-dot", "data-level": s.duzey });
      const hit = sv("circle", { cx, cy, r: Math.max(r + 5, 10), fill: "transparent", class: "b-hit", tabindex: 0, role: "button", "aria-label": s.url + ", " + lines[1] });
      hit.addEventListener("mousemove", (ev) => tipOn(ev, lines));
      hit.addEventListener("mouseleave", tipOff);
      hit.addEventListener("click", () => openRow(s));
      hit.addEventListener("keydown", (ev) => (ev.key === "Enter" || ev.key === " ") && (ev.preventDefault(), openRow(s)));
      svg.append(c, hit);
    };
    const stripChart = (ok, t) => {
      const W = 860, H = 210, m = { l: 20, r: 20, t: 38, b: 40 }, pw = W - m.l - m.r, ph = H - m.t - m.b, X = (v) => m.l + (v / 100) * pw;
      const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Adreslerin risk puanına göre dağılımı" });
      for (const [lv, a, b] of [["dusuk", 0, t.orta], ["orta", t.orta, t.yuksek], ["yuksek", t.yuksek, 100]])
        svg.append(sv("rect", { x: X(a), y: m.t, width: Math.max(0, X(b) - X(a)), height: ph, class: "b-band", "data-level": lv }));
      const close = t.yuksek - t.orta < 24;
      for (const [v, name, anchor] of [[t.orta, "Orta risk eşiği", close ? "end" : "middle"], [t.yuksek, "Yüksek risk eşiği", close ? "start" : t.yuksek > 88 ? "end" : "middle"]])
        svg.append(sv("line", { x1: X(v), x2: X(v), y1: m.t - 6, y2: m.t + ph, class: "ref" }), sv("text", { x: X(v), y: m.t - 13, class: "tick", "text-anchor": anchor }, name + " " + tr(v, 1)));
      const step = 13, bins = new Map(), placed = [];
      for (const s of [...ok].sort((a, b) => a.risk_puani - b.risk_puani)) {
        const i = Math.round((X(s.risk_puani) - m.l) / step), k = bins.get(i) || 0;
        bins.set(i, k + 1);
        placed.push([s, m.l + i * step, k]);
      }
      const maxStack = Math.max(...bins.values()), dy = Math.min(step, (ph - 8) / maxStack), r = Math.max(2.5, Math.min(5, dy / 2 - 0.4));
      for (const [s, cx, k] of placed)
        dot(svg, s, Math.max(m.l + r, Math.min(m.l + pw - r, cx)), m.t + ph - r - 3 - k * dy, r, [short(s.url), s.duzey_etiketi + ", puan " + tr(s.risk_puani, 1), "Ayrıntı için tıklayın"]);
      for (const v of [0, 25, 50, 75, 100]) svg.append(sv("text", { x: X(v), y: m.t + ph + 17, class: "tick", "text-anchor": v === 0 ? "start" : v === 100 ? "end" : "middle" }, String(v)));
      svg.append(sv("line", { x1: m.l, x2: m.l + pw, y1: m.t + ph, y2: m.t + ph, class: "axis" }), sv("text", { x: m.l + pw / 2, y: H - 3, class: "axis-title", "text-anchor": "middle" }, "Risk puanı"));
      return svg;
    };
    const scatterChart = (pts) => {
      const W = 420, H = 330, m = { l: 50, r: 18, t: 16, b: 46 }, pw = W - m.l - m.r, ph = H - m.t - m.b, X = (v) => m.l + (v / 100) * pw, Y = (v) => m.t + ph - (v / 100) * ph;
      const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Özellik modeli ile dil modelinin puanları" });
      for (const v of [0, 25, 50, 75, 100])
        svg.append(sv("line", { x1: X(v), x2: X(v), y1: m.t, y2: m.t + ph, class: "grid" }), sv("line", { x1: m.l, x2: m.l + pw, y1: Y(v), y2: Y(v), class: "grid" }),
          sv("text", { x: X(v), y: m.t + ph + 17, class: "tick", "text-anchor": "middle" }, String(v)), sv("text", { x: m.l - 8, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, String(v)));
      svg.append(sv("line", { x1: X(0), y1: Y(0), x2: X(100), y2: Y(100), class: "ref" }), sv("text", { x: X(58), y: Y(66), class: "tick", transform: `rotate(${-Math.atan2(ph, pw) * 180 / Math.PI} ${X(58)} ${Y(66)})`, "text-anchor": "middle" }, "iki model aynı puanı veriyor"));
      svg.append(sv("text", { x: m.l + pw / 2, y: H - 4, class: "axis-title", "text-anchor": "middle" }, "Özellik modeli puanı"), sv("text", { x: 13, y: m.t + ph / 2, class: "axis-title", "text-anchor": "middle", transform: `rotate(-90 13 ${m.t + ph / 2})` }, "Dil modeli puanı"));
      for (const s of pts) dot(svg, s, X(s.puan.ozellik_modeli), Y(s.puan.dil_modeli), 5, [short(s.url), "Özellik modeli " + tr(s.puan.ozellik_modeli, 1) + ", dil modeli " + tr(s.puan.dil_modeli, 1), "Sonuç " + tr(s.risk_puani, 1) + ", " + s.duzey_etiketi]);
      return svg;
    };
    const findingBars = (ok) => {
      const m = new Map();
      for (const s of ok) for (const b of s.bulgular || []) if (b.siddet === "uyari" || b.siddet === "dikkat") m.set(b.baslik, { n: (m.get(b.baslik) || { n: 0 }).n + 1, sev: b.siddet });
      const rows = [...m].sort((a, b) => b[1].n - a[1].n).slice(0, 8);
      if (!rows.length) return el("p", { className: "caption", textContent: "Listedeki adreslerde bilinen bir risk kalıbı saptanmadı." });
      const max = rows[0][1].n;
      return el("ul", { className: "b-bars" }, ...rows.map(([title, v]) => {
        const fill = el("i");
        fill.style.width = (100 * v.n) / max + "%";
        const li = el("li", { title: v.n + " adreste, " + pct(v.n / ok.length, 0) }, el("span", { className: "b-bar-name" }, el("b", { className: "b-chip", textContent: SEV[v.sev] }), title), el("div", { className: "b-bar-track" }, fill), el("span", { className: "b-bar-n", textContent: v.n }));
        li.dataset.sev = v.sev;
        li.querySelector(".b-chip").dataset.sev = v.sev;
        return li;
      }));
    };
    const bCharts = (rows) => {
      const ok = rows.filter((s) => s.gecerli), box = $("b-charts");
      box.hidden = !ok.length;
      if (!ok.length) return;
      const t = thr(), fig = (title, body, cap) => el("figure", { className: "viz b-viz" }, el("h4", { textContent: title }), body, el("figcaption", { textContent: cap }));
      const legend = el("div", { className: "b-legend" }, ...["yuksek", "orta", "belirsiz", "dusuk"].filter((lv) => ok.some((s) => s.duzey === lv)).map((lv) => {
        const k = el("span", { textContent: LBL[lv] });
        k.dataset.level = lv;
        return k;
      }));
      const pts = ok.filter((s) => s.puan && typeof s.puan.dil_modeli === "number");
      const pair = el("div", { className: "b-viz-pair" + (pts.length ? "" : " one") },
        ...(pts.length ? [fig("İki model aynı şeyi mi söylüyor", scatterChart(pts), "Her nokta bir adres. Kesikli çizgiden uzaklaştıkça iki model ayrışıyor: sağ altta özellik modeli, sol üstte dil modeli daha riskli buluyor.")] : []),
        fig("En sık görülen bulgular", findingBars(ok), "Kaç adreste görüldüğüne göre sıralı. Bir adreste birden çok bulgu olabilir."));
      box.replaceChildren(legend, fig("Adresler puan ekseninde nerede duruyor", stripChart(ok, t), "Her nokta bir adres; aynı puandakiler üst üste dizilir. Renkli bölgeler düşük, orta ve yüksek risk aralıklarıdır. Bir noktaya tıklayınca o adresin ayrıntısı açılır."), pair);
    };

    window.renderBatch = () => {
      if (batchRows !== bView) {                 // yeni liste geldi
        bRaw = batchRows;
        bOpen.clear();
        $("b-search").value = "";
      }
      const order = { yuksek: 0, orta: 1, belirsiz: 2, dusuk: 3 };
      const byLevel = (a, b) => (a.gecerli ? order[a.duzey] : 4) - (b.gecerli ? order[b.duzey] : 4) || (b.risk_puani || 0) - (a.risk_puani || 0);
      const val = (s, k) => (k === "bulgu" ? (s.gecerli ? 100 * (s.uyari || 0) + (s.dikkat || 0) : -1) : s[k]);
      const byKey = (a, b) => {
        const x = val(a, bSort.key), y = val(b, bSort.key);
        return (typeof x === "number" || typeof y === "number" ? (x ?? -1) - (y ?? -1) : String(x ?? "").localeCompare(String(y ?? ""), "tr")) * bSort.dir || byLevel(a, b);
      };
      bView = bRaw.map(view).sort(bSort.key ? byKey : byLevel);
      batchHeads.forEach((th, i) => th.setAttribute("aria-sort", SORT_KEYS[i] && SORT_KEYS[i] === bSort.key ? (bSort.dir > 0 ? "ascending" : "descending") : "none"));
      batchRows = bView;
      const stat = (k, n, lv) => {
        const d = el("div", { className: "stat" }, el("div", { className: "k", textContent: k }), el("div", { className: "v", textContent: n }));
        if (lv) d.dataset.level = lv;
        return d;
      };
      const count = (lv) => bView.filter((s) => s.gecerli && s.duzey === lv).length;
      $("batch-summary").replaceChildren(stat("Toplam", bView.length), stat("Yüksek risk", count("yuksek"), "yuksek"), stat("Orta risk", count("orta"), "orta"), stat("Belirsiz", count("belirsiz"), "belirsiz"), stat("Düşük risk", count("dusuk"), "dusuk"), stat("Geçersiz", bView.filter((s) => !s.gecerli).length));
      bInsight(bView);
      bCharts(bView);
      const want = $("batch-filter").value, q = $("b-search").value.trim().toLocaleLowerCase("tr");
      const rows = bView.filter((s) => (!want || (s.gecerli ? s.duzey === want : want === "gecersiz")) && (!q || s.url.toLocaleLowerCase("tr").includes(q) || (s.kayitli_alan_adi || "").includes(q)));
      $("batch-empty").hidden = rows.length > 0;
      $("batch-empty").textContent = q ? "Aramayla eşleşen adres yok." : "Bu düzeyde adres yok.";
      $("batch-wrap").hidden = rows.length === 0;
      $("b-count").hidden = rows.length === bView.length;
      $("b-count").textContent = bView.length + " adresten " + rows.length + " tanesi gösteriliyor.";
      const openable = rows.filter((s) => s.gecerli);
      $("b-toggle-all").textContent = openable.length && openable.every((s) => bOpen.has(s.url)) ? "Tüm ayrıntıları kapat" : "Tüm ayrıntıları aç";
      $("b-toggle-all").disabled = !openable.length;
      $("b-toggle-all").onclick = () => {
        const all = openable.every((s) => bOpen.has(s.url));
        for (const s of openable) all ? bOpen.delete(s.url) : bOpen.add(s.url);
        renderBatch();
      };
      $("batch-table").tBodies[0].replaceChildren(...rows.flatMap(bRow));
    };
    $("b-search").addEventListener("input", () => bRaw && renderBatch());

    const refresh = () => {
      applyLook();
      if (lastRaw && !$("check-result").hidden) renderResult(lastRaw, true);
      if (checks.length) renderChecks();
      if (bRaw) renderBatch();
      applyTabs();
      $("k-theme-label").textContent = isDark() ? "Açık tema" : "Koyu tema";
      $("k-sunum-exit").hidden = !S.sunum;
    };
    const applyTabs = () => {
      document.querySelectorAll(".tabs button").forEach((b) => (b.hidden = b.dataset.tab !== "denetim" && S.gizliSekme.includes(b.dataset.tab)));
      const cur = document.querySelector('.tabs button[aria-selected="true"]');
      if (cur && cur.hidden) go("denetim");
    };
    const set = (k, v) => {
      S[k] = v;
      save();
      refresh();
    };

    // ---------- kontrol merkezi ----------
    let analysis;                    // undefined: istenmedi, null: yok
    const body = $("k-settings-body");
    const row = (title, hint, control, tag = "div") => el(tag, { className: "k-row" }, el("span", {}, title, ...(hint ? [el("small", { textContent: hint })] : [])), control);
    const sw = (title, hint, on, change) => {
      const i = el("input", { type: "checkbox", className: "switch", checked: on });
      i.addEventListener("change", () => change(i.checked));
      return row(title, hint, i, "label");
    };
    const seg = (name, opts, cur, change) =>
      el("div", { className: "seg" }, ...Object.entries(opts).map(([v, text]) => {
        const i = el("input", { type: "radio", name, value: v, checked: v === cur });
        i.addEventListener("change", () => change(v));
        return el("label", {}, i, el("span", { textContent: text }));
      }));
    const range = (title, hint, min, max, step, val, fmt, change, disabled) => {
      const out = el("output", { textContent: fmt(val) });
      const i = el("input", { type: "range", min, max, step, value: val, disabled: !!disabled });
      i.addEventListener("input", () => {
        const shown = change(Number(i.value));
        if (shown !== undefined) i.value = shown;
        out.textContent = fmt(Number(i.value));
      });
      return row(title, hint, el("span", { className: "row" }, i, out), "label");
    };
    const group = (title, text, ...kids) => el("section", { className: "k-group" }, el("h3", { textContent: title }), ...(text ? [el("p", { textContent: text })] : []), ...kids);
    const listToggle = (key, id, name, hint) =>
      sw(name, hint, !S[key].includes(id), (on) => set(key, on ? S[key].filter((x) => x !== id) : [...S[key], id]));

    function thrInfo() {
      const t = thr();
      const box = el("p", { className: "k-info" });
      const base = t.ozel ? "Kendi eşikleriniz kullanılıyor. Modelin eşikleri: orta " + tr(t.mo, 1) + ", yüksek " + tr(t.mh, 1) + "." : "Modelin doğrulama verisinde belirlenen eşikleri kullanılıyor: orta " + tr(t.mo, 1) + ", yüksek " + tr(t.mh, 1) + ".";
      const A = analysis && modelInfo && analysis.puan_modeli === modelInfo.sistem ? analysis.esik_egrisi.test[Math.round(t.yuksek * 2)] : null;
      box.textContent = base + (A ? " Yüksek risk eşiği " + tr(t.yuksek, 1) + " iken test verisinde oltalama adreslerinin " + pct(A.duyarlilik) + " kadarı yakalanıyor, meşru adreslerin " + pct(A.yanlis_pozitif_orani, 2) + " kadarı yanlış işaretleniyor." : "");
      return box;
    }
    function build() {
      const t = thr(), ozel = S.esikModu === "ozel";
      const preset = (name, o, h) => {
        const b = el("button", { type: "button", className: "plain", textContent: name });
        b.addEventListener("click", () => {
          Object.assign(S, { esikModu: "ozel", esikOrta: Math.round(o * 2) / 2, esikYuksek: Math.round(h * 2) / 2 });
          save();
          refresh();
          build();
        });
        return b;
      };
      const btn = (text, fn, cls) => {
        const b = el("button", { type: "button", className: cls || "plain", textContent: text });
        b.addEventListener("click", fn);
        return b;
      };
      const file = el("input", { type: "file", accept: "application/json,.json", hidden: true });
      file.addEventListener("change", async () => {
        try {
          S = clean(JSON.parse(await file.files[0].text()));
          save();
          refresh();
          build();
          toast("Ayarlar içe aktarıldı");
        } catch {
          toast("Dosya okunamadı; geçerli bir ayar dosyası değil");
        }
      });
      const info = thrInfo();
      const reinfo = () => {
        info.textContent = thrInfo().textContent;
      };
      body.replaceChildren(
        group("Görünüm", "",
          row("Tema", "", seg("k-tema", { acik: "Açık", koyu: "Koyu", sistem: "Sistem" }, S.tema, (v) => set("tema", v))),
          row("Renk", "", el("div", { className: "swatches" }, ...Object.entries(RENK).map(([k, [name, c]]) => {
            const i = el("input", { type: "radio", name: "k-renk", value: k, checked: k === S.renk });
            i.addEventListener("change", () => set("renk", k));
            const sp = el("span", { title: name });
            sp.style.setProperty("--c", c);
            return el("label", {}, i, sp, el("span", { className: "sr", textContent: name }));
          }))),
          range("Köşeler", "keskin ile yuvarlak arası", 0, 28, 1, S.kose, (v) => v + " px", (v) => set("kose", v)),
          range("Boyut", "yazı ve içerik ölçeği", 85, 125, 5, S.olcek, (v) => "%" + v, (v) => set("olcek", v)),
          row("Yoğunluk", "", seg("k-yog", { rahat: "Rahat", siki: "Sıkı" }, S.yogunluk, (v) => set("yogunluk", v))),
          sw("Hareket", "geçişler ve canlandırmalar", S.hareket, (v) => set("hareket", v)),
          sw("Dar kenar çubuğu", "yalnızca simgeler", S.dar, (v) => set("dar", v)),
          sw("Sunum modu", "kenar çubuğu gizlenir, içerik büyür; çıkmak için Esc", S.sunum, (v) => sunum(v))
        ),
        group("Risk eşikleri", "Puanı model verir; hangi puandan sonra orta veya yüksek risk deneceğine siz karar verebilirsiniz. Kısaltılmış bağlantılar her durumda Belirsiz kalır.",
          row("Kullanılan eşikler", "", seg("k-esik", { model: "Modelin", ozel: "Benim" }, S.esikModu, (v) => {
            Object.assign(S, { esikModu: v, esikOrta: S.esikOrta ?? Math.round(t.mo * 2) / 2, esikYuksek: S.esikYuksek ?? Math.round(t.mh * 2) / 2 });
            save();
            refresh();
            build();
          })),
          el("div", { className: "k-buttons" }, preset("Temkinli", t.mo / 2, (t.mo + t.mh) / 2), preset("Modelle aynı", t.mo, t.mh), preset("Rahat", (t.mo + t.mh) / 2, (t.mh + 100) / 2)),
          range("Orta risk eşiği", "", 0, 99, 0.5, ozel ? t.orta : t.mo, (v) => tr(v, 1), (v) => {
            v = Math.min(v, S.esikYuksek - 0.5);
            set("esikOrta", v);
            reinfo();
            return v;
          }, !ozel),
          range("Yüksek risk eşiği", "", 1, 100, 0.5, ozel ? t.yuksek : t.mh, (v) => tr(v, 1), (v) => {
            v = Math.max(v, S.esikOrta + 0.5);
            set("esikYuksek", v);
            reinfo();
            return v;
          }, !ozel),
          info
        ),
        group("Sonuçta gösterilecek bölümler", "", ...Object.entries(BLOK).map(([k, n]) => listToggle("gizli", k, n))),
        group("Sekmeler", "Kullanmadığınız sekmeleri kenar çubuğundan kaldırın.", ...Object.entries(SEKME).filter(([k]) => k !== "denetim").map(([k, n]) => listToggle("gizliSekme", k, n))),
        group("Davranış", "",
          sw("Yapıştırınca hemen denetle", "adres kutusuna yapıştırılan adres beklemeden denetlenir", S.yapistir, (v) => set("yapistir", v)),
          sw("Sonuca kaydır", "denetim bitince sonuç görünür alana gelir", S.kaydir, (v) => set("kaydir", v)),
          sw("Geçmişi bu tarayıcıda sakla", "kapalıyken liste sekme kapanınca silinir; açıkken adresler yalnızca bu bilgisayarda durur", S.gecmisSakla, (v) => {
            set("gecmisSakla", v);
            persist();
          })
        ),
        group("Ayarları yönet", "Ayar dosyasında adres bulunmaz.",
          el("div", { className: "k-buttons" },
            btn("Dışa aktar", () => download("panel-ayarlari.json", JSON.stringify(S, null, 2), "application/json")),
            btn("İçe aktar", () => file.click()),
            btn("Varsayılanlara dön", () => {
              S = { ...DEF };
              save();
              persist();
              refresh();
              build();
              toast("Ayarlar varsayılana döndü");
            }, "ghost danger"),
            file
          )
        )
      );
    }
    const openSettings = async () => {
      build();
      if (!$("k-settings").open) $("k-settings").showModal();
      if (analysis === undefined) {
        try {
          analysis = (await api("/v1/analysis")).analiz;
        } catch {
          analysis = null;
        }
        build();
      }
    };
    $("k-open-settings").addEventListener("click", openSettings);
    document.querySelectorAll("dialog").forEach((d) => {
      d.addEventListener("click", (ev) => ev.target === d && d.close());       // dışına tıklayınca kapanır
      d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => d.close()));
    });
    $("k-theme").addEventListener("click", () => set("tema", isDark() ? "acik" : "koyu"));
    $("k-rail").addEventListener("click", () => set("dar", !S.dar));

    // ---------- komut paleti ----------
    const commands = () => [
      ...Object.entries(SEKME).filter(([k]) => !S.gizliSekme.includes(k) || k === "denetim").map(([k, n], i) => ({ ad: n, tur: "Sekme " + (i + 1), calis: () => go(k) })),
      { ad: "Kontrol merkezini aç", tur: "Ayar", calis: openSettings },
      { ad: isDark() ? "Açık temaya geç" : "Koyu temaya geç", tur: "Görünüm", calis: () => set("tema", isDark() ? "acik" : "koyu") },
      ...Object.entries(RENK).map(([k, [n]]) => ({ ad: "Renk: " + n, tur: "Görünüm", calis: () => set("renk", k) })),
      { ad: S.dar ? "Kenar çubuğunu genişlet" : "Kenar çubuğunu daralt", tur: "Görünüm", calis: () => set("dar", !S.dar) },
      { ad: S.yogunluk === "siki" ? "Rahat yoğunluğa geç" : "Sıkı yoğunluğa geç", tur: "Görünüm", calis: () => set("yogunluk", S.yogunluk === "siki" ? "rahat" : "siki") },
      { ad: S.esikModu === "ozel" ? "Modelin eşiklerine dön" : "Kendi eşiklerimi kullan", tur: "Eşik", calis: () => (S.esikModu === "ozel" ? set("esikModu", "model") : openSettings()) },
      { ad: S.sunum ? "Sunum modundan çık" : "Sunum modunu aç", tur: "Görünüm", calis: () => sunum(!S.sunum) },
      { ad: "Sonucu yazdır veya PDF olarak kaydet", tur: "Dışa aktarma", calis: () => printResult() },
      { ad: "Geçmişi temizle", tur: "Geçmiş", calis: clearHistory },
      { ad: "Son raporu indir (JSON)", tur: "Dışa aktarma", calis: () => (lastReport ? $("d-download").click() : toast("Önce bir adres denetleyin")) },
      { ad: "Örnek dene: taklit alan adı", tur: "Örnek", calis: () => check("http://paypal.com.secure-login.example.xyz/verify/account?id=42") },
    ];
    const check = (url) => {
      go("denetim");
      $("url").value = url;
      $("check-form").requestSubmit();
    };
    let items = [], sel = 0;
    const drawPalette = () => {
      const raw = $("k-q").value.trim(), q = raw.toLocaleLowerCase("tr-TR");
      items = commands().filter((c) => !q || (c.ad + " " + c.tur).toLocaleLowerCase("tr-TR").includes(q));
      if (/^(https?:\/\/\S+|[\w-]+(\.[\w-]+)+\S*)$/i.test(raw)) {
        const url = /^https?:\/\//i.test(raw) ? raw : "http://" + raw;
        items.unshift({ ad: "Denetle: " + raw, tur: "Adres", calis: () => check(url) }, { ad: "Dayanıklılığını dene: " + raw, tur: "Adres", calis: () => {
          $("tr-url").value = url;
          go("dayaniklilik");
          $("tr-form").requestSubmit();
        } });
      }
      sel = Math.min(sel, Math.max(0, items.length - 1));
      $("k-list").replaceChildren(
        ...(items.length ? items.map((c, i) => {
          const li = el("li", { role: "option" }, el("b", { textContent: c.ad }), el("small", { textContent: c.tur }));
          li.setAttribute("aria-selected", String(i === sel));
          li.addEventListener("click", () => run(i));
          return li;
        }) : [el("li", { className: "none", textContent: "Eşleşen komut yok. Bir adres yapıştırırsanız doğrudan denetleyebilirsiniz." })])
      );
      const cur = $("k-list").children[sel];
      if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
    };
    const run = (i) => {
      const c = items[i];
      if (!c) return;
      $("k-palette").close();
      c.calis();
    };
    const openPalette = () => {
      $("k-q").value = "";
      sel = 0;
      if (!$("k-palette").open) $("k-palette").showModal();
      drawPalette();
    };
    $("k-open-palette").addEventListener("click", openPalette);
    $("k-q").addEventListener("input", () => {
      sel = 0;
      drawPalette();
    });
    $("k-q").addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        sel = (sel + (ev.key === "ArrowDown" ? 1 : items.length - 1)) % Math.max(1, items.length);
        drawPalette();
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        run(sel);
      }
    });

    // ---------- kısayollar ----------
    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        return openPalette();
      }
      if (ev.key === "Escape" && S.sunum && !document.querySelector("dialog[open]")) return sunum(false);
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) || document.querySelector("dialog[open]");
      if (typing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.key === "/") {
        ev.preventDefault();
        go("denetim");
        $("url").focus();
        $("url").select();
      } else if (ev.key === ",") openSettings();
      else if (/^[1-7]$/.test(ev.key)) {
        const b = [...document.querySelectorAll(".tabs button:not([hidden])")][Number(ev.key) - 1];
        if (b) go(b.dataset.tab);
      }
    });

    // ---------- karşılaştırma ----------
    $("c-swap").addEventListener("click", () => {
      [$("c-a").value, $("c-b").value] = [$("c-b").value, $("c-a").value];
    });
    $("c-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const urls = [$("c-a").value.trim(), $("c-b").value.trim()];
      if (!urls[0] || !urls[1]) return;
      setError("c-error");
      busy(ev.target, true);
      try {
        const res = [];
        for (const url of urls) res.push({ url, ...(await api("/v1/predict", { url, aciklama: true, ayrinti: true })) });
        const [a, b] = res, names = ["Birinci adres", "İkinci adres"];
        const d = b.risk_puani - a.risk_puani;
        $("c-out").hidden = false;
        $("c-sum").textContent = Math.abs(d) < 0.05 ? "İki adres aynı risk puanını aldı." : names[d > 0 ? 1 : 0] + " " + tr(Math.abs(d), 1) + " puan daha riskli görünüyor." + (a.parcalar && b.parcalar ? (a.parcalar.kayitli_alan_adi === b.parcalar.kayitli_alan_adi ? " İkisi de aynı alan adına gidiyor: " + a.parcalar.kayitli_alan_adi + "." : " İki adres farklı alan adlarına gidiyor: " + a.parcalar.kayitli_alan_adi + " ve " + b.parcalar.kayitli_alan_adi + ".") : "");
        $("c-cards").replaceChildren(
          ...res.map((r, i) => {
            const v = view(r);
            const open = el("button", { type: "button", className: "plain", textContent: "Tam sonucu aç" });
            open.addEventListener("click", () => {
              go("denetim");
              $("url").value = r.url;
              renderResult(r);
            });
            const card = el("article", { className: "result c-card" },
              el("p", { className: "caption", textContent: names[i] }), el("p", { className: "c-url", textContent: r.url }),
              el("div", { className: "c-score", textContent: tr(r.risk_puani, 1) }), el("div", { className: "level", textContent: v.duzey_etiketi }),
              el("dl", {}, el("div", {}, el("dt", { textContent: "Gerçek alan adı" }), el("dd", { textContent: r.parcalar ? r.parcalar.kayitli_alan_adi : "–" })), el("div", {}, el("dt", { textContent: "Başlıca neden" }), el("dd", { textContent: (r.ozet && r.ozet.neden) || "–" }))),
              open);
            card.dataset.level = v.duzey;
            return card;
          })
        );
        const fa = a.ayrinti ? a.ayrinti.ozellikler : [], fb = new Map((b.ayrinti ? b.ayrinti.ozellikler : []).map((f) => [f.aciklama, f]));
        const sg = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + tr(Math.abs(x), 3);
        const diff = fa.filter((f) => fb.has(f.aciklama) && String(fb.get(f.aciklama).deger) !== String(f.deger)).sort((x, y) => Math.abs(fb.get(y.aciklama).katki - y.katki) - Math.abs(fb.get(x.aciklama).katki - x.katki));
        $("c-same").hidden = diff.length > 0;
        $("c-table").tBodies[0].replaceChildren(
          ...diff.map((f) => {
            const g = fb.get(f.aciklama);
            return el("tr", {}, el("td", { textContent: f.aciklama }), el("td", { className: "val", textContent: f.deger }), el("td", { className: "num", textContent: sg(f.katki) }), el("td", { className: "val", textContent: g.deger }), el("td", { className: "num", textContent: sg(g.katki) }));
          })
        );
      } catch (e) {
        $("c-out").hidden = true;
        setError("c-error", e.message);
      } finally {
        busy(ev.target, false);
      }
    });

    // ---------- sunum modu, yazdırma ----------
    function sunum(on) {
      if ($("k-settings").open) $("k-settings").close();
      set("sunum", on);
      if (on) toast("Sunum modu: sekmeler için 1–7, komutlar için Ctrl K, çıkmak için Esc");
    }
    $("k-sunum-exit").addEventListener("click", () => sunum(false));
    function printResult() {
      if (!lastRaw || $("check-result").hidden) return toast("Önce bir adres denetleyin");
      go("denetim");
      window.print();
    }
    $("k-print").addEventListener("click", printResult);
    let printState = null;
    window.addEventListener("beforeprint", () => {
      // kâğıtta açık tema ve açılmış ayrıntılar
      printState = { theme: document.documentElement.dataset.theme, open: $("d-all-wrap").open };
      document.documentElement.dataset.theme = "light";
      $("d-all-wrap").open = true;
    });
    window.addEventListener("afterprint", () => {
      if (!printState) return;
      document.documentElement.dataset.theme = printState.theme;
      $("d-all-wrap").open = printState.open;
      printState = null;
    });

    // ---------- toplu denetim: serbest metinden adres ayıklama, dosyadan yükleme ----------
    window.extractUrls = (text) => {
      const out = [], seen = new Set();
      for (const m of text.matchAll(/https?:\/\/[^\s<>"'`]+|(?:[a-z0-9çğıöşü-]+\.)+[a-z]{2,}(?:[\/?#][^\s<>"'`]*)?/gi)) {
        if (m.index > 0 && /[@\w.-]/.test(text[m.index - 1])) continue;      // e-posta adresinin alan adı veya bir kelimenin devamı
        let u = m[0].replace(/[.,;:!?)\]}>»”’]+$/, "");
        if (!/^https?:\/\//i.test(u)) u = "http://" + u;
        if (!seen.has(u)) {
          seen.add(u);
          out.push(u);
        }
      }
      return out;
    };
    const extractInto = (text) => {
      const urls = extractUrls(text);
      if (!urls.length) return toast("Metinde adres bulunamadı");
      $("batch-urls").value = urls.slice(0, batchMax).join("\n");
      toast(urls.length > batchMax ? urls.length + " adres bulundu; ilk " + batchMax + " tanesi alındı" : urls.length + " adres ayıklandı");
    };
    $("b-extract").addEventListener("click", () => extractInto($("batch-urls").value));
    $("b-file-btn").addEventListener("click", () => $("b-file").click());
    $("b-file").addEventListener("change", async () => {
      const f = $("b-file").files[0];
      if (!f) return;
      if (f.size > 2e6) return toast("Dosya çok büyük (en fazla 2 MB)");
      extractInto(await f.text());
      $("b-file").value = "";
    });

    refresh();
    if (location.hash === "#ayarlar") openSettings();
  });
})();
