// Arka plan hizmet çalışanı (Manifest V3).
// Yalnızca sekmenin URL metnini yerel servise gönderir; sayfa içeriğine, parolalara veya
// form verilerine erişmez (içerik betiği ve "scripting" izni yoktur).

const DEFAULT_API = "http://127.0.0.1:8000";
const BADGE = {
  yuksek: { text: "!", color: "#c62828" },
  orta: { text: "?", color: "#ef6c00" },
  belirsiz: { text: "?", color: "#6d6d6d" },
  dusuk: { text: "", color: "#2e7d32" },
};
const cache = new Map(); // url -> sonuç (yalnızca bellekte; tarayıcı kapanınca silinir)

async function apiBase() {
  const { apiBase } = await chrome.storage.local.get("apiBase");
  return apiBase || DEFAULT_API;
}

function isCheckable(url) {
  if (!url || !/^https?:\/\//i.test(url)) return false;
  try {
    const h = new URL(url).hostname;
    return h !== "127.0.0.1" && h !== "localhost";
  } catch {
    return false;
  }
}

async function analyze(url) {
  if (!isCheckable(url)) return { durum: "kapsam_disi" };
  if (cache.has(url)) return cache.get(url);
  try {
    const res = await fetch((await apiBase()) + "/v1/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, aciklama: true }),
    });
    if (res.status === 422) return { durum: "gecersiz" };
    if (!res.ok) return { durum: "hata", mesaj: "Servis " + res.status + " döndürdü." };
    const data = { durum: "tamam", ...(await res.json()) };
    if (cache.size > 300) cache.delete(cache.keys().next().value);
    cache.set(url, data);
    return data;
  } catch (e) {
    return { durum: "hata", mesaj: "Analiz servisine ulaşılamadı. Servisin çalıştığından emin olun." };
  }
}

async function updateBadge(tabId, url) {
  const r = await analyze(url);
  const b = r.durum === "tamam" ? BADGE[r.duzey] : { text: "", color: "#6d6d6d" };
  try {
    await chrome.action.setBadgeText({ tabId, text: b.text });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: b.color });
  } catch {
    /* sekme kapanmış olabilir */
  }
}

chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  if (info.url || info.status === "loading") updateBadge(tabId, info.url || tab.url);
});
chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await chrome.tabs.get(tabId);
    updateBadge(tabId, tab.url);
  } catch {
    /* yok say */
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg && msg.type === "analyze") {
    analyze(msg.url).then(sendResponse);
    return true; // eşzamansız yanıt
  }
});
