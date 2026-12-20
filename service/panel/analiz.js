// "Derin analiz" sekmesi: phishdet.analysis çıktısını grafik ve tablolarla gösterir.
// Grafikler elle çizilen SVG'dir; dış kitaplık yüklenmez. Metinler textContent ile yazılır.
(() => {
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const h = (tag, props = {}, ...kids) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...kids);
    return n;
  };
  const s = (tag, attrs = {}, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const tr = (x, nd = 3) => Number(x).toFixed(nd).replace(".", ",");
  const pct = (x, nd = 1) => "%" + tr(100 * x, nd);
  const signed = (x, nd = 4) => (x > 0 ? "+" : x < 0 ? "−" : "") + tr(Math.abs(x), nd);
  const tip = $("a-tip");
  const showTip = (ev, lines) => {
    tip.replaceChildren(...lines.map((l, i) => h(i ? "div" : "strong", { textContent: l })));
    tip.hidden = false;
    const pad = 14;
    const x = Math.min(ev.clientX + pad, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + "px";
    tip.style.top = ev.clientY + pad + "px";
  };
  const hideTip = () => (tip.hidden = true);

  // --- çizgi grafik: ortak eksen, doğrudan etiket, fareyle değer okuma ---
  function lineChart(host, o) {
    const W = 760, H = o.height || 300, m = { l: 52, r: o.rightPad === undefined ? 120 : o.rightPad, t: 14, b: 42 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;
    const [x0, x1] = o.x, [y0, y1] = o.y;
    const X = (v) => m.l + ((v - x0) / (x1 - x0)) * pw;
    const Y = (v) => m.t + ph - ((v - y0) / (y1 - y0)) * ph;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": o.label });
    for (const v of o.yTicks) {
      svg.append(s("line", { x1: m.l, x2: m.l + pw, y1: Y(v), y2: Y(v), class: "grid" }), s("text", { x: m.l - 8, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, o.yFmt(v)));
    }
    for (const v of o.xTicks) svg.append(s("text", { x: X(v), y: m.t + ph + 18, class: "tick", "text-anchor": "middle" }, o.xFmt(v)));
    svg.append(s("line", { x1: m.l, x2: m.l + pw, y1: m.t + ph, y2: m.t + ph, class: "axis" }), s("text", { x: m.l + pw / 2, y: H - 6, class: "axis-title", "text-anchor": "middle" }, o.xTitle));
    if (o.diagonal) svg.append(s("line", { x1: X(x0), y1: Y(y0), x2: X(x1), y2: Y(y1), class: "ref" }), s("text", { x: X(x0 + 0.42 * (x1 - x0)), y: Y(y0 + 0.42 * (y1 - y0)) - 12, class: "tick", "text-anchor": "end" }, "kusursuz kalibrasyon"));
    const ends = [];
    o.series.forEach((se, i) => {
      const d = se.points.map((p, j) => (j ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join("");
      svg.append(s("path", { d, class: "line s" + (i + 1) }));
      if (o.dots) for (const p of se.points) svg.append(s("circle", { cx: X(p[0]), cy: Y(p[1]), r: 4.5, class: "dot s" + (i + 1) }));
      ends.push({ y: Y(se.points[se.points.length - 1][1]), name: se.name, i });
    });
    if (o.legendTop) {
      // çizgiler aynı noktada bitiyorsa uç etiketi okunmaz: gösterge grafiğin içinde, üstte durur
      let lx = m.l + pw * 0.3;
      const ly = m.t + ph * 0.45;
      o.series.forEach((se, i) => {
        svg.append(s("rect", { x: lx, y: ly - 9, width: 10, height: 10, rx: 2, class: "sw s" + (i + 1) }), s("text", { x: lx + 16, y: ly, class: "end" }, se.name));
        lx += 16 + se.name.length * 7.6 + 28;
      });
    } else if (o.series.length > 1) {
      // uç etiketleri: üst üste binmesin diye en az 16 px aralık
      ends.sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 16) ends[i].y = ends[i - 1].y + 16;
      for (const e of ends) {
        svg.append(s("rect", { x: m.l + pw + 8, y: e.y - 5, width: 10, height: 10, rx: 2, class: "sw s" + (e.i + 1) }), s("text", { x: m.l + pw + 23, y: e.y + 4, class: "end" }, e.name));
      }
    }
    const marks = s("g");
    const cross = s("line", { y1: m.t, y2: m.t + ph, class: "cross", visibility: "hidden" });
    svg.append(marks, cross);
    const api = {
      mark(v, text) {
        marks.replaceChildren(s("line", { x1: X(v), x2: X(v), y1: m.t, y2: m.t + ph, class: "mark" }), s("text", { x: X(v) + 6, y: m.t + 10, class: "tick" }, text || ""));
      },
    };
    const hit = s("rect", { x: m.l, y: m.t, width: pw, height: ph, fill: "transparent" });
    svg.append(hit);
    hit.addEventListener("mousemove", (ev) => {
      const r = svg.getBoundingClientRect();
      const v = x0 + (((ev.clientX - r.left) / r.width) * W - m.l) / pw * (x1 - x0);
      const pts = o.series[0].points;
      let k = 0;
      for (let i = 1; i < pts.length; i++) if (Math.abs(pts[i][0] - v) < Math.abs(pts[k][0] - v)) k = i;
      cross.setAttribute("x1", X(pts[k][0]));
      cross.setAttribute("x2", X(pts[k][0]));
      cross.setAttribute("visibility", "visible");
      showTip(ev, [o.xTitle + ": " + o.xFmt(pts[k][0], true), ...o.series.map((se) => se.name + ": " + o.yFmt(se.points[k][1], true)), ...(o.extra ? o.extra(k) : [])]);
      if (o.onHover) o.onHover(pts[k][0]);
    });
    hit.addEventListener("mouseleave", () => {
      cross.setAttribute("visibility", "hidden");
      hideTip();
    });
    host.replaceChildren(svg);
    return api;
  }

  // --- küçük çoklu histogram: her sınıf kendi içinde paya çevrilir, eksen ortaktır ---
  function histogram(host, D) {
    const classes = [["mesru", "Meşru adresler", 1], ["oltalama", "Oltalama adresleri", 2]];
    const share = Object.fromEntries(classes.map(([k]) => [k, D[k].map((c) => c / D[k].reduce((a, b) => a + b, 0))]));
    const max = Math.max(...classes.flatMap(([k]) => share[k]));
    host.replaceChildren(
      ...classes.map(([k, name, slot]) => {
        const W = 370, H = 210, m = { l: 44, r: 18, t: 26, b: 36 }, pw = W - m.l - m.r, ph = H - m.t - m.b, n = D[k].length, bw = pw / n;
        const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": name + " için puan dağılımı" });
        svg.append(s("text", { x: m.l, y: 14, class: "end" }, name));
        for (const v of [0, 0.25, 0.5, 0.75, 1].filter((t) => t <= max + 0.02)) svg.append(s("line", { x1: m.l, x2: m.l + pw, y1: m.t + ph - (v / max) * ph, y2: m.t + ph - (v / max) * ph, class: "grid" }), s("text", { x: m.l - 6, y: m.t + ph - (v / max) * ph + 4, class: "tick", "text-anchor": "end" }, pct(v, 0)));
        share[k].forEach((v, i) => {
          const bh = (v / max) * ph;
          const r = s("rect", { x: m.l + i * bw + 1, y: m.t + ph - bh, width: bw - 2, height: Math.max(bh, v ? 1 : 0), rx: 2, class: "bar s" + slot });
          const lines = ["Puan " + tr(100 * D.kenarlar[i], 0) + "–" + tr(100 * D.kenarlar[i + 1], 0), D[k][i].toLocaleString("tr-TR") + " adres", "Sınıfın " + pct(v) + " kadarı"];
          const hitr = s("rect", { x: m.l + i * bw, y: m.t, width: bw, height: ph, fill: "transparent" });
          hitr.addEventListener("mousemove", (ev) => showTip(ev, lines));
          hitr.addEventListener("mouseleave", hideTip);
          svg.append(r, hitr);
        });
        for (const v of [0, 50, 100]) svg.append(s("text", { x: m.l + (v / 100) * pw, y: m.t + ph + 16, class: "tick", "text-anchor": "middle" }, String(v)));
        svg.append(s("line", { x1: m.l, x2: m.l + pw, y1: m.t + ph, y2: m.t + ph, class: "axis" }), s("text", { x: m.l + pw / 2, y: H - 2, class: "axis-title", "text-anchor": "middle" }, "Risk puanı"));
        return svg;
      })
    );
  }

  const td = (text, cls) => h("td", { className: cls || "", textContent: text });
  const table = (head, rows) =>
    h("div", { className: "table-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ...head.map(([t, c]) => h("th", { className: c || "", textContent: t })))), h("tbody", {}, ...rows)));

  let loaded = false;
  window.loadAnalysis = async function () {
    if (loaded) return;
    let res;
    try {
      const r = await fetch("/v1/analysis");
      if (!r.ok) throw new Error((await r.json()).detail || "Derin analiz alınamadı (" + r.status + ").");
      res = await r.json();
    } catch (e) {
      $("a-error").hidden = false;
      $("a-error").textContent = e.message;
      return;
    }
    loaded = true;
    const A = res.analiz, L = res.etiketler;
    $("a-body").hidden = false;
    $("a-model").textContent = "Sayılar " + (L[A.puan_modeli] || A.puan_modeli) + " modeline ve, aksi yazmıyorsa, normal test kümesine aittir.";

    // 1) eşik gezgini
    const SETN = { test: "Normal test", temporal_test: "Zamansal test" };
    const setSel = $("a-set"), slider = $("a-thr");
    setSel.replaceChildren(...Object.keys(A.esik_egrisi).map((k) => h("option", { value: k, textContent: SETN[k] || k })));
    let chart;
    const readout = () => {
      const C = A.esik_egrisi[setSel.value], p = C[Math.round(Number(slider.value) * 2)];
      const stat = (k, v, sub) => h("div", { className: "stat" }, h("div", { className: "k", textContent: k }), h("div", { className: "v", textContent: v }), h("div", { className: "s", textContent: sub }));
      $("a-thr-val").textContent = tr(100 * p.esik, 1);
      $("a-thr-stats").replaceChildren(
        stat("Duyarlılık", pct(p.duyarlilik), "yakalanan oltalama adresi oranı"),
        stat("Yanlış pozitif oranı", pct(p.yanlis_pozitif_orani, 2), "yanlış işaretlenen meşru adres oranı"),
        stat("Kesinlik", pct(p.kesinlik), "uyarıların doğru çıkma oranı"),
        stat("F1", tr(p.f1), "kesinlik ve duyarlılığın dengesi")
      );
      if (chart) chart.mark(100 * p.esik, "");
    };
    const drawThr = () => {
      const C = A.esik_egrisi[setSel.value];
      chart = lineChart($("a-thr-chart"), {
        label: "Eşiğe göre duyarlılık ve yanlış pozitif oranı",
        x: [0, 100], y: [0, 1], xTicks: [0, 20, 40, 60, 80, 100], yTicks: [0, 0.25, 0.5, 0.75, 1],
        xTitle: "Yüksek risk eşiği", xFmt: (v) => tr(v, v % 1 ? 1 : 0), yFmt: (v, full) => pct(v, full ? 2 : 0), rightPad: 20, legendTop: true,
        series: [{ name: "Duyarlılık", points: C.map((p) => [100 * p.esik, p.duyarlilik]) }, { name: "Yanlış pozitif oranı", points: C.map((p) => [100 * p.esik, p.yanlis_pozitif_orani]) }],
        extra: (k) => ["Kesinlik: " + pct(C[k].kesinlik, 2)],
      });
      readout();
    };
    slider.value = String(Math.round(200 * A.esik_yuksek) / 2);
    $("a-thr-reset").textContent = "Seçilen eşiğe dön (" + tr(100 * A.esik_yuksek, 1) + ")";
    $("a-thr-reset").addEventListener("click", () => {
      slider.value = String(Math.round(200 * A.esik_yuksek) / 2);
      readout();
    });
    slider.addEventListener("input", readout);
    setSel.addEventListener("change", drawThr);
    drawThr();

    // 2) puan dağılımı
    histogram($("a-hist"), A.puan_dagilimi);

    // 3) kalibrasyon
    const K = A.kalibrasyon[A.puan_modeli];
    lineChart($("a-cal"), {
      label: "Kalibrasyon eğrisi: ortalama puana karşı gerçekleşen oltalama oranı", height: 320, dots: true, diagonal: true, rightPad: 20,
      x: [0, 1], y: [0, 1], xTicks: [0, 0.2, 0.4, 0.6, 0.8, 1], yTicks: [0, 0.25, 0.5, 0.75, 1],
      xTitle: "Ortalama puan", xFmt: (v) => tr(v, 2), yFmt: (v, full) => pct(v, full ? 1 : 0),
      series: [{ name: "Gerçekleşen oran", points: K.kutular.map((b) => [b.ortalama_puan, b.gozlenen_oran]) }],
      extra: (k) => [K.kutular[k].n.toLocaleString("tr-TR") + " adres"],
    });
    $("a-cal-table").replaceChildren(
      table([["Model"], ["Brier", "num"], ["ECE", "num"]], Object.entries(A.kalibrasyon).map(([m, c]) => h("tr", { className: m === A.puan_modeli ? "selected" : "" }, td(L[m] || m), td(tr(c.brier, 4), "num"), td(tr(c.ece, 4), "num"))))
    );

    // 4) özellik grubu çıkarma
    const G = A.ozellik_grubu_cikarma.gruplar.filter((g) => g.grup !== "Tüm özellikler").sort((a, b) => a.fark.test - b.fark.test);
    const maxLoss = Math.max(...G.map((g) => Math.max(0, -g.fark.test)), 1e-9);
    $("a-abl").replaceChildren(
      ...G.map((g) => {
        const fill = h("div", { className: "bar-fill" });
        fill.style.width = (100 * Math.max(0, -g.fark.test)) / maxLoss + "%";
        const row = h("div", { className: "bar-row abl" }, h("span", { className: "bar-name", textContent: g.grup }), h("div", { className: "bar-track" }, fill), h("span", { className: "bar-val", textContent: signed(g.fark.test) }));
        const lines = [g.grup + " (" + g.ozellik_sayisi + " özellik)", "Normal test: " + signed(g.fark.test), "Zamansal test: " + signed(g.fark.temporal_test), "Saldırı testi: " + signed(g.fark.adv_combined)];
        row.addEventListener("mousemove", (ev) => showTip(ev, lines));
        row.addEventListener("mouseleave", hideTip);
        return row;
      })
    );
    $("a-abl-table").replaceChildren(
      table([["Çıkarılan grup"], ["Özellik", "num"], ["Normal test", "num"], ["Zamansal test", "num"], ["Saldırı testi", "num"]],
        A.ozellik_grubu_cikarma.gruplar.map((g) => h("tr", {}, td(g.grup), td(String(g.ozellik_sayisi), "num"), ...["test", "temporal_test", "adv_combined"].map((k) => td(tr(g.pr_auc[k], 4) + (g.grup === "Tüm özellikler" ? "" : "  (" + signed(g.fark[k]) + ")"), "num")))))
    );

    // 5) öğrenme eğrisi
    const C5 = A.ogrenme_egrisi, maxN = C5[C5.length - 1].ornek;
    const ys = C5.flatMap((c) => [c.pr_auc.test, c.pr_auc.temporal_test]);
    const lo = Math.floor(Math.min(...ys) * 50) / 50, hi = Math.ceil(Math.max(...ys) * 50) / 50;
    lineChart($("a-learn"), {
      label: "Öğrenme eğrisi", dots: true, rightPad: 130, height: 280,
      x: [0, maxN], y: [lo, hi], xTicks: C5.filter((c) => c.oran >= 0.25).map((c) => c.ornek), yTicks: [lo, (lo + hi) / 2, hi],
      xTitle: "Eğitim örneği sayısı", xFmt: (v) => Math.round(v).toLocaleString("tr-TR"), yFmt: (v, full) => tr(v, full ? 4 : 2),
      series: [{ name: "Normal test", points: C5.map((c) => [c.ornek, c.pr_auc.test]) }, { name: "Zamansal test", points: C5.map((c) => [c.ornek, c.pr_auc.temporal_test]) }],
      extra: (k) => ["Verinin " + pct(C5[k].oran, 0) + " kadarı"],
    });

    // 6) dilimler
    $("a-slices").replaceChildren(
      ...Object.entries(A.dilimler).flatMap(([name, rows]) => [
        h("h4", { textContent: name }),
        table([["Dilim"], ["Örnek", "num"], ["Oltalama", "num"], ["Meşru", "num"], ["Duyarlılık", "num"], ["Yanlış pozitif oranı", "num"]],
          rows.map((r) => h("tr", {}, td(r.dilim), td(r.n.toLocaleString("tr-TR"), "num"), td(r.oltalama.toLocaleString("tr-TR"), "num"), td(r.mesru.toLocaleString("tr-TR"), "num"), td(r.duyarlilik === null ? "–" : pct(r.duyarlilik), "num"), td(r.yanlis_pozitif_orani === null ? "–" : pct(r.yanlis_pozitif_orani, 2), "num " + (r.mesru >= 50 && r.yanlis_pozitif_orani > 0.03 ? "worse" : ""))))),
      ])
    );

    // 7) hatalar
    const errs = (key, hostId, title) => {
      const e = A.hatalar[key];
      $(hostId).replaceChildren(
        h("p", { className: "caption", textContent: title.replace("{n}", e.toplam.toLocaleString("tr-TR")) }),
        table([["Başlıca bulgu"], ["Adet", "num"], ["Pay", "num"]], e.baslica_bulgu_dagilimi.slice(0, 8).map((b) => h("tr", {}, td(b.bulgu), td(String(b.adet), "num"), td(pct(b.adet / e.toplam), "num")))),
        h("details", { className: "more" }, h("summary", { textContent: "Örnek adresleri göster (" + e.ornekler.length + ")" }),
          table([["Adres"], ["Puan", "num"], ["Saptanan bulgular"]], e.ornekler.map((x) => h("tr", {}, td(x.adres, "url"), td(tr(x.puan, 1), "num"), td(x.bulgular.join("; ") || "–")))))
      );
    };
    errs("kacirilan_oltalama", "a-fn", "Test kümesinde yüksek risk eşiğinin altında kalan {n} oltalama adresi var. Adresler tıklanamaz biçimde yazılmıştır.");
    errs("yanlis_alarm", "a-fp", "Test kümesinde yüksek risk olarak işaretlenen {n} meşru adres var.");

    // 8) model uyumu
    const U = A.model_uyumu;
    $("a-agree-wrap").hidden = !U;
    if (U) {
      $("a-agree-text").textContent = "İki model, her biri kendi yüksek risk eşiğinde, test adreslerinin " + pct(U.uyum_orani) + " kadarında aynı kararı veriyor. Oltalama adreslerinin " + (U.oltalama.yalniz_ozellik_modeli + U.oltalama.yalniz_dil_modeli).toLocaleString("tr-TR") + " tanesini modellerden yalnızca biri yakalıyor; puanları birleştirmenin kazancı buradan geliyor.";
      $("a-agree").replaceChildren(
        table([["Gerçek sınıf"], ["İkisi de oltalama dedi", "num"], ["Yalnız özellik modeli", "num"], ["Yalnız dil modeli", "num"], ["İkisi de meşru dedi", "num"]],
          [["oltalama", "Oltalama"], ["mesru", "Meşru"]].map(([k, n]) => h("tr", {}, td(n), ...["ikisi_de_oltalama", "yalniz_ozellik_modeli", "yalniz_dil_modeli", "ikisi_de_mesru"].map((c) => td(U[k][c].toLocaleString("tr-TR"), "num")))))
      );
    }
  };
})();
