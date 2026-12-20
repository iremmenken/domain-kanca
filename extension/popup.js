// Açılır pencere: etkin sekmenin URL'sini arka plan çalışanına iletir ve sonucu gösterir.
const $ = (id) => document.getElementById(id);

function show(message) {
  $("result").hidden = true;
  $("message").hidden = false;
  $("message").textContent = message;
}

function render(r) {
  if (r.durum === "kapsam_disi") return show("Bu sayfa türü denetlenmiyor (yalnızca http/https adresleri).");
  if (r.durum === "gecersiz") return show("Adres geçersiz veya desteklenmiyor.");
  if (r.durum !== "tamam") return show(r.mesaj || "Bir hata oluştu.");

  $("message").hidden = true;
  const box = $("result");
  box.hidden = false;
  box.dataset.level = r.duzey;
  $("score").textContent = Math.round(r.risk_puani);
  $("level").textContent = r.duzey_etiketi;
  $("bar-fill").style.width = Math.max(2, Math.min(100, r.risk_puani)) + "%";

  const notes = $("notes");
  notes.replaceChildren(...r.notlar.map((n) => Object.assign(document.createElement("li"), { textContent: n })));

  const list = $("features");
  list.replaceChildren(
    ...r.en_etkili_ozellikler.map((f) => {
      const li = document.createElement("li");
      const name = Object.assign(document.createElement("span"), { className: "name", textContent: f.aciklama });
      const value = Object.assign(document.createElement("span"), { className: "value", textContent: f.deger });
      const up = f.katki > 0;
      const dir = Object.assign(document.createElement("span"), {
        className: "dir " + (up ? "up" : "down"),
        textContent: (up ? "▲ " : "▼ ") + f.yon,
      });
      li.append(name, value, dir);
      return li;
    })
  );
  $("meta").textContent = "Model " + r.model_surumu + " · " + r.gecikme_ms.toFixed(1) + " ms";
}

(async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) return show("Etkin sekme bulunamadı.");
  try {
    $("host").textContent = new URL(tab.url).hostname;
  } catch {
    $("host").textContent = "";
  }
  chrome.runtime.sendMessage({ type: "analyze", url: tab.url }, (r) => {
    if (chrome.runtime.lastError || !r) return show("Analiz servisine ulaşılamadı.");
    render(r);
  });
})();
