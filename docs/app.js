/* Amazon Depo Bot — Yönetim Paneli
 * Sunucu gerektirmez: GitHub REST API ile config.json'u (main) düzenler,
 * bot verilerini (data dalı) okur ve GitHub Actions iş akışını yönetir.
 */
(() => {
"use strict";

const WORKFLOW = "amazon-depo-bot.yml";
const LS = "amazonDepoBot";
const DURUM = { 0: "Hepsi", 1: "Kabul Edilebilir+", 2: "İyi+", 3: "Çok İyi+", 4: "Yeni Gibi" };
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const DEMO = new URLSearchParams(location.search).has("demo");

const S = {
  auth: null, cfg: null, cfgSha: null, status: {}, history: {}, notifs: [], runs: [],
  tab: "takip", filter: "all", q: "", range: 30, chartAsin: null, editId: null, editType: "asin",
};

/* ------------------------------------------------------------------ */
/* Yardımcılar                                                         */
/* ------------------------------------------------------------------ */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v; // yalnızca sabit SVG için kullanılır
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}
const fmtTL = v => v == null || isNaN(v) ? "—" :
  new Intl.NumberFormat("tr-TR", { maximumFractionDigits: v % 1 ? 2 : 0, minimumFractionDigits: v % 1 ? 2 : 0 }).format(v) + " TL";
const fmtShort = v => v >= 1000 ? new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 }).format(v / 1000) + "B" : String(Math.round(v));
function ago(ts) {
  if (!ts) return "hiç";
  const s = Math.round(Date.now() / 1000 - ts);
  if (s < 0) return `${Math.ceil(-s / 60)} dk sonra`;
  if (s < 60) return "az önce";
  if (s < 3600) return `${Math.floor(s / 60)} dk önce`;
  if (s < 86400) return `${Math.floor(s / 3600)} sa önce`;
  return `${Math.floor(s / 86400)} gün önce`;
}
const fmtDate = (ts, withYear) => new Date(ts * 1000).toLocaleString("tr-TR",
  { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", ...(withYear ? { year: "numeric" } : {}) });
function asinBul(t) {
  t = (t || "").trim();
  const m = t.match(/(?:\/dp\/|\/gp\/product\/|\/gp\/aw\/d\/|\/product\/|asin=)([A-Z0-9]{10})/i);
  if (m) return m[1].toUpperCase();
  return /^[A-Z0-9]{10}$/i.test(t) ? t.toUpperCase() : null;
}
const rid = () => Math.random().toString(16).slice(2, 8);
function toast(msg, err) {
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3200);
}
const ICON = {
  box: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4z"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg>',
  chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="m7 14 4-4 3 3 6-6"/></svg>',
  ext: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 3h7v7M21 3l-9 9M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/></svg>',
  bell: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0"/></svg>',
};

/* ------------------------------------------------------------------ */
/* GitHub API                                                          */
/* ------------------------------------------------------------------ */
async function gh(path, { method = "GET", body, raw } = {}) {
  const { owner, repo, token } = S.auth;
  const url = path.startsWith("http") ? path : `https://api.github.com/repos/${owner}/${repo}${path}`;
  const r = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: raw ? "application/vnd.github.raw+json" : "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).message || msg; } catch {}
    const e = new Error(`${r.status}: ${msg}`); e.status = r.status; throw e;
  }
  if (r.status === 204 || r.status === 202) return null;
  return raw ? r.text() : r.json();
}
const b64dec = s => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/\n/g, "")), c => c.charCodeAt(0)));
const b64enc = s => { const b = new TextEncoder().encode(s); let o = ""; for (let i = 0; i < b.length; i += 0x8000) o += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(o); };

async function loadConfig() {
  const j = await gh(`/contents/config.json?ref=main&t=${Date.now()}`);
  S.cfgSha = j.sha;
  S.cfg = JSON.parse(b64dec(j.content));
  S.cfg.ayarlar ||= {}; S.cfg.takip ||= [];
}
async function loadData(name, fallback) {
  try { return JSON.parse(await gh(`/contents/${name}.json?ref=data&t=${Date.now()}`, { raw: true })); }
  catch (e) { if (e.status === 404) return fallback; throw e; }
}
async function loadRuns() {
  try {
    const j = await gh(`/actions/workflows/${WORKFLOW}/runs?per_page=10`);
    S.runs = j.workflow_runs || [];
  } catch (e) { S.runs = []; if (e.status !== 404) throw e; }
}

/** En güncel config'i çekip fn ile değiştirir ve kaydeder (çakışmada bir kez yeniden dener). */
async function mutateConfig(fn, message) {
  if (DEMO) { fn(S.cfg); renderAll(); toast("Demo: değişiklik kaydedilmedi"); return; }
  for (let i = 0; i < 3; i++) {
    await loadConfig();
    fn(S.cfg);
    try {
      const res = await gh("/contents/config.json", {
        method: "PUT",
        body: { message: `${message} [panel]`, content: b64enc(JSON.stringify(S.cfg, null, 2) + "\n"), sha: S.cfgSha, branch: "main" },
      });
      S.cfgSha = res.content.sha;
      renderAll();
      toast("Kaydedildi ✓");
      return;
    } catch (e) {
      if (e.status !== 409 && e.status !== 422) throw e;
    }
  }
  throw new Error("Kaydedilemedi: dosya aynı anda değişti, tekrar deneyin.");
}

async function refresh(quiet) {
  const btn = $("#refreshBtn svg"); btn.classList.add("spin");
  try {
    if (DEMO) { demoData(); }
    else {
      const [, st, hi, no] = await Promise.all([loadConfig(), loadData("status", {}), loadData("history", {}), loadData("bildirimler", []), loadRuns()]);
      S.status = st; S.history = hi; S.notifs = no;
    }
    renderAll();
  } catch (e) {
    if (e.status === 401) { toast("Erişim anahtarı geçersiz. Lütfen yeniden bağlanın.", true); logout(); return; }
    if (e.status === 404) toast("Repo veya config.json bulunamadı. Kullanıcı/repo adını kontrol edin.", true);
    else if (!quiet) toast("Yenilenemedi: " + e.message, true);
  } finally { btn.classList.remove("spin"); }
}

/* ------------------------------------------------------------------ */
/* Bot kontrolü                                                        */
/* ------------------------------------------------------------------ */
const activeRuns = () => S.runs.filter(r => ["in_progress", "queued", "waiting", "pending", "requested"].includes(r.status));

function botState() {
  const st = S.status || {};
  const aralik = (S.cfg?.ayarlar?.kontrol_araligi_sn || 60);
  const running = S.runs.some(r => r.status === "in_progress");
  const queued = S.runs.some(r => ["queued", "waiting", "pending", "requested"].includes(r.status));
  const fresh = st.son_kontrol && (Date.now() / 1000 - st.son_kontrol) < Math.max(aralik * 4, 420);
  if (S.cfg?.ayarlar?.duraklatildi && (running || DEMO)) return ["warn", "Duraklatıldı"];
  if (running || (DEMO && fresh)) return fresh || !st.son_kontrol ? ["ok", "Çalışıyor"] : ["warn", "Başlıyor…"];
  if (queued) return ["warn", "Kuyrukta"];
  return ["bad", "Durdu"];
}

async function dispatch(mod) {
  if (DEMO) return toast("Demo: iş akışı tetiklenmedi");
  await gh(`/actions/workflows/${WORKFLOW}/dispatches`, { method: "POST", body: { ref: "main", inputs: { mod, sure: "345" } } });
}
async function cancelRuns() {
  if (DEMO) return 0;
  await loadRuns();
  const list = activeRuns();
  await Promise.all(list.map(r => gh(`/actions/runs/${r.id}/cancel`, { method: "POST" }).catch(() => {})));
  return list.length;
}
async function withBusy(btn, fn) {
  btn.disabled = true;
  try { await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}

/* ------------------------------------------------------------------ */
/* Render                                                              */
/* ------------------------------------------------------------------ */
function renderAll() {
  renderHeader(); renderTiles(); renderWatches(); renderNotifs(); renderChartSelect(); renderChart(); renderSettings();
}

function renderHeader() {
  const [cls, text] = botState();
  const pill = $("#statusPill");
  pill.className = "pill " + cls; pill.lastElementChild.textContent = text;
  const paused = !!S.cfg?.ayarlar?.duraklatildi;
  $("#startBtn").disabled = activeRuns().length > 0;
  $("#startBtn").title = activeRuns().length ? "Bot zaten çalışıyor" : "";
  $("#pauseBtn span").textContent = paused ? "Sürdür" : "Duraklat";
  const st = S.status || {};
  const meta = $("#controlMeta"); meta.replaceChildren();
  meta.append(
    h("div", {}, "Son kontrol: ", h("b", {}, ago(st.son_kontrol)), st.tur ? ` · ${st.tur} tur` : ""),
    h("div", {}, `Amazon isteği: ${st.istek || 0}`, st.engel ? ` · engel: ${st.engel}` : "",
      st.bitis_plan && cls === "ok" ? ` · yenilenme: ${ago(st.bitis_plan)}` : ""),
  );
  if (S.auth) $("#logsLink").href = `https://github.com/${S.auth.owner}/${S.auth.repo}/actions/workflows/${WORKFLOW}`;
  const yeni = S.notifs.filter(n => n.ts > Date.now() / 1000 - 86400 && n.tip !== "tukendi").length;
  const b = $("#notifBadge"); b.textContent = yeni; b.classList.toggle("hidden", !yeni);
}

function tile(k, v, s) { return h("div", { class: "card tile" }, h("div", { class: "k" }, k), h("div", { class: "v" }, v), h("div", { class: "s" }, s)); }
function renderTiles() {
  const tk = S.cfg?.takip || [], st = S.status?.takipler || {};
  const aktif = tk.filter(t => t.aktif !== false).length;
  const stok = tk.filter(t => (st[t.id] || {}).depo_sayisi > 0).length;
  const n24 = S.notifs.filter(n => n.ts > Date.now() / 1000 - 86400 && n.tip !== "tukendi").length;
  const aralik = S.cfg?.ayarlar?.kontrol_araligi_sn || 60;
  $("#tiles").replaceChildren(
    tile("Takip", String(tk.length), `${aktif} aktif · ${tk.length - aktif} pasif`),
    tile("Depo'da mevcut", String(stok), stok ? "takip ettiğiniz ürün" : "şu an yok"),
    tile("Son 24 saat", String(n24), "bildirim gönderildi"),
    tile("Kontrol sıklığı", `${aralik} sn`, "her tur arası"),
  );
}

function thumb(src, icon = "box") {
  const d = h("div", { class: "thumb" });
  if (src) { const i = h("img", { src, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }); i.onerror = () => { d.innerHTML = ICON[icon]; }; d.append(i); }
  else d.innerHTML = ICON[icon];
  return d;
}

function renderWatches() {
  const list = $("#watchList"); list.replaceChildren();
  const st = S.status?.takipler || {};
  let tk = (S.cfg?.takip || []).map((t, i) => ({ ...t, _i: i }));
  const q = S.q.trim().toLowerCase();
  if (q) tk = tk.filter(t => [t.ad, t.asin, t.arama].join(" ").toLowerCase().includes(q));
  if (S.filter === "stock") tk = tk.filter(t => (st[t.id] || {}).depo_sayisi > 0);
  if (S.filter === "paused") tk = tk.filter(t => t.aktif === false);

  if (!tk.length) {
    const e = h("div", { class: "card empty" }); e.innerHTML = ICON.box;
    e.append(h("h3", {}, S.cfg?.takip?.length ? "Eşleşen takip yok" : "Henüz takip yok"),
      h("div", {}, S.cfg?.takip?.length ? "Filtreyi değiştirmeyi deneyin." : "Amazon Depo'da beklediğiniz ilk ürünü ekleyin."));
    if (!S.cfg?.takip?.length) e.append(h("div", { style: "margin-top:14px" }, h("button", { class: "btn primary", onclick: () => openEdit() }, "Ürün ekle")));
    return list.append(e);
  }

  for (const t of tk) {
    const d = st[t.id] || {};
    const paused = t.aktif === false;
    const inStock = d.depo_sayisi > 0;
    const hist = S.history[t.asin] || {};
    const img = d.resim || hist.resim;
    const chips = [];
    if (t.tur === "arama") chips.push(h("span", { class: "chip" }, "🔎 ", t.arama));
    else chips.push(h("span", { class: "chip mono" }, t.asin));
    if (t.max_fiyat) chips.push(h("span", { class: "chip" }, "≤ " + fmtTL(t.max_fiyat)));
    if (t.min_indirim_yuzde) chips.push(h("span", { class: "chip" }, `≥ %${t.min_indirim_yuzde} indirim`));
    if (+t.min_durum) chips.push(h("span", { class: "chip" }, DURUM[t.min_durum]));
    (t.icermeli || []).forEach(k => k && chips.push(h("span", { class: "chip" }, "+" + k)));
    (t.icermemeli || []).forEach(k => k && chips.push(h("span", { class: "chip" }, "−" + k)));
    if (d.bildirildi && S.cfg?.ayarlar?.urun_basina_tek_bildirim) chips.push(h("span", { class: "chip acc", title: "Tek bildirim açık: bu ürün için tekrar bildirim gelmez (/sifirla ile açılır)" }, "🔕 Bildirildi " + ago(d.bildirildi)));
    if (d.hata) chips.push(h("span", { class: "chip bad", title: d.hata }, "⚠ hata"));

    let priceCol;
    if (t.tur === "asin") {
      const ind = d.depo_en_dusuk && d.yeni_en_dusuk ? Math.round((1 - d.depo_en_dusuk / d.yeni_en_dusuk) * 100) : null;
      priceCol = h("div", { class: "price-col" },
        h("div", {},
          inStock ? h("span", { class: "chip ok" }, `● Depo'da ${d.depo_sayisi} adet`) : h("span", { class: "chip" }, d.son_kontrol ? "Depo'da yok" : "Kontrol bekliyor"),
          h("div", { class: "big" }, inStock ? fmtTL(d.depo_en_dusuk) : ""),
          h("div", { class: "small" }, d.yeni_en_dusuk ? `Sıfırı ${fmtTL(d.yeni_en_dusuk)}` : "", ind > 0 ? h("b", { style: "color:var(--ok)" }, `  %${ind} ucuz`) : ""),
        ), actionsFor(t));
    } else {
      priceCol = h("div", { class: "price-col" },
        h("div", {},
          h("span", { class: "chip acc" }, "Kelime takibi"),
          h("div", { class: "small", style: "margin-top:6px" }, d.son_kontrol ? `${d.sonuc_sayisi ?? 0} sonuç · ${d.eslesen ?? 0} eşleşen` : "Kontrol bekliyor")),
        actionsFor(t));
    }
    list.append(h("div", { class: `card watch${inStock ? " instock" : ""}${paused ? " paused" : ""}${d.hata ? " err" : ""}` },
      thumb(img, t.tur === "arama" ? "search" : "box"),
      h("div", { style: "min-width:0" },
        h("h3", { title: t.ad }, t.ad || t.asin || t.arama),
        h("div", { class: "meta" }, chips),
        h("div", { class: "meta muted", style: "font-size:12.5px" },
          paused ? "⏸ Pasif" : `Son kontrol: ${ago(d.son_kontrol)}`,
          d.teklifler?.length ? " · " + d.teklifler.map(x => `${(x.durum || "").replace("İkinci El - ", "")} ${fmtTL(x.fiyat)}`).slice(0, 3).join(", ") : "")),
      priceCol));
  }
}

function actionsFor(t) {
  const sw = h("label", { class: "switch", title: t.aktif === false ? "Etkinleştir" : "Duraklat" },
    h("input", { type: "checkbox", checked: t.aktif !== false, "aria-label": "Aktif",
      onchange: e => mutateConfig(c => { const x = c.takip.find(x => x.id === t.id); if (x) x.aktif = e.target.checked; }, `Takip ${e.target.checked ? "açıldı" : "duraklatıldı"}: ${t.ad}`).catch(err => toast(err.message, true)) }),
    h("span"));
  const btn = (icon, title, fn) => { const b = h("button", { class: "iconbtn", title, "aria-label": title, onclick: fn }); b.innerHTML = ICON[icon]; return b; };
  const items = [sw];
  if (t.tur === "asin") {
    items.push(btn("chart", "Fiyat geçmişi", () => { S.chartAsin = t.asin; switchTab("grafik"); }));
    const a = h("a", { class: "iconbtn", href: `https://www.amazon.com.tr/dp/${t.asin}?aod=1`, target: "_blank", rel: "noopener", title: "Amazon'da aç" }); a.innerHTML = ICON.ext; items.push(a);
  } else {
    const a = h("a", { class: "iconbtn", href: `https://www.amazon.com.tr/s?k=${encodeURIComponent(t.arama)}&i=warehouse-deals`, target: "_blank", rel: "noopener", title: "Amazon'da ara" }); a.innerHTML = ICON.ext; items.push(a);
  }
  items.push(btn("edit", "Düzenle", () => openEdit(t)));
  items.push(btn("trash", "Sil", () => {
    if (confirm(`"${t.ad}" takipten silinsin mi?`)) mutateConfig(c => { c.takip = c.takip.filter(x => x.id !== t.id); }, `Takip silindi: ${t.ad}`).catch(e => toast(e.message, true));
  }));
  return h("div", { class: "actions", style: "align-items:center" }, items);
}

function renderNotifs() {
  const box = $("#notifList"); box.replaceChildren();
  if (!S.notifs.length) {
    const e = h("div", { class: "empty" }); e.innerHTML = ICON.bell;
    e.append(h("h3", {}, "Henüz bildirim yok"), h("div", {}, "Takip ettiğiniz bir ürün Amazon Depo'ya düştüğünde burada görünecek."));
    return box.append(e);
  }
  const TAG = { yeni: "Yeni", dusus: "Fiyat düştü", tukendi: "Satıldı" };
  for (const n of S.notifs.slice(0, 150)) {
    box.append(h("div", { class: "notif" },
      thumb(n.resim),
      h("div", { style: "min-width:0" },
        h("div", { style: "display:flex;gap:8px;align-items:center;margin-bottom:3px;flex-wrap:wrap" },
          h("span", { class: "tag " + n.tip }, TAG[n.tip] || n.tip),
          h("span", { class: "muted", style: "font-size:12.5px" }, n.takip, n.durum ? " · " + n.durum.replace("İkinci El - ", "") : ""),
          n.sessiz ? h("span", { class: "chip" }, "sessiz (ilk kurulum)") : ""),
        h("a", { class: "t", href: `https://www.amazon.com.tr/dp/${n.asin}?aod=1`, target: "_blank", rel: "noopener", style: "color:inherit;text-decoration:none" }, n.baslik)),
      h("div", { class: "when" },
        h("div", { style: "font-weight:800;font-size:16px;color:var(--ink)" }, n.eski_fiyat ? [h("s", { class: "muted", style: "font-weight:400;font-size:12px" }, fmtTL(n.eski_fiyat)), " ", fmtTL(n.fiyat)] : fmtTL(n.fiyat)),
        h("div", { title: fmtDate(n.ts, true) }, ago(n.ts)))));
  }
}

/* ------------------------------------------------------------------ */
/* Fiyat grafiği (basamaklı çizgi, artı imleç + ipucu)                  */
/* ------------------------------------------------------------------ */
function renderChartSelect() {
  const sel = $("#chartSelect");
  const asins = Object.keys(S.history).sort((a, b) => {
    const ta = (S.cfg?.takip || []).some(t => t.asin === a), tb = (S.cfg?.takip || []).some(t => t.asin === b);
    return tb - ta || (S.history[b].p?.at(-1)?.[0] || 0) - (S.history[a].p?.at(-1)?.[0] || 0);
  });
  if (!S.chartAsin || !S.history[S.chartAsin]) S.chartAsin = asins[0] || null;
  sel.replaceChildren(...asins.map(a => h("option", { value: a, selected: a === S.chartAsin }, `${(S.history[a].baslik || a).slice(0, 80)} (${a})`)));
  sel.disabled = !asins.length;
}

function niceTicks(min, max, n = 5) {
  const span = max - min || Math.abs(max) || 1;
  const step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= step0);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out = []; for (let v = lo; v <= hi + step / 2; v += step) out.push(v);
  return out;
}

function renderChart() {
  const wrap = $("#chartWrap"), stats = $("#chartStats"), table = $("#chartTable");
  wrap.replaceChildren(); stats.replaceChildren(); table.replaceChildren();
  const hist = S.history[S.chartAsin];
  if (!hist || !hist.p?.length) {
    const e = h("div", { class: "empty" }); e.innerHTML = ICON.chart;
    e.append(h("h3", {}, "Henüz veri yok"), h("div", {}, "Bot ürünleri kontrol ettikçe fiyat geçmişi burada oluşur."));
    return wrap.append(e);
  }
  const now = Date.now() / 1000;
  const from = S.range ? now - S.range * 86400 : -Infinity;
  let pts = hist.p.filter(p => p[0] >= from);
  const prev = hist.p.filter(p => p[0] < from).at(-1);
  if (prev && isFinite(from)) pts = [[from, prev[1], prev[2]], ...pts];
  if (!pts.length) { wrap.append(h("div", { class: "empty" }, "Bu aralıkta veri yok.")); return; }
  pts = [...pts, [now, pts.at(-1)[1], pts.at(-1)[2]]]; // son değeri bugüne uzat

  const W = Math.max(wrap.clientWidth || 800, 320), H = 340, m = { t: 14, r: 16, b: 30, l: 62 };
  const t0 = pts[0][0], t1 = Math.max(pts.at(-1)[0], t0 + 3600);
  const vals = pts.flatMap(p => [p[1], p[2]]).filter(v => v != null);
  const ticks = niceTicks(Math.min(...vals) * 0.97, Math.max(...vals) * 1.02);
  const y0 = ticks[0], y1 = ticks.at(-1);
  const X = t => m.l + (t - t0) / (t1 - t0) * (W - m.l - m.r);
  const Y = v => m.t + (1 - (v - y0) / (y1 - y0 || 1)) * (H - m.t - m.b);
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, a = {}) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); return e; };

  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Fiyat geçmişi grafiği" });
  const grid = s("g", { class: "grid" }), axis = s("g", { class: "axis" });
  for (const v of ticks) {
    grid.append(s("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), "stroke-width": 1 }));
    const tx = s("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }); tx.textContent = fmtShort(v); axis.append(tx);
  }
  const nx = Math.max(2, Math.floor((W - m.l - m.r) / 110));
  for (let i = 0; i <= nx; i++) {
    const t = t0 + (t1 - t0) * i / nx;
    const tx = s("text", { x: X(t), y: H - 8, "text-anchor": i === 0 ? "start" : i === nx ? "end" : "middle" });
    tx.textContent = new Date(t * 1000).toLocaleString("tr-TR", (t1 - t0) < 2 * 86400 ? { hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "short" });
    axis.append(tx);
  }
  svg.append(grid, axis);

  const series = [{ i: 2, color: "var(--series-2)", name: "Sıfır ürün" }, { i: 1, color: "var(--series-1)", name: "Amazon Depo" }];
  for (const se of series) {
    let d = "", open = false;
    pts.forEach((p, k) => {
      const v = p[se.i];
      if (v == null) { open = false; return; }
      if (!open) { d += `M${X(p[0])},${Y(v)}`; open = true; }
      else d += `V${Y(v)}`;
      const nxt = pts[k + 1];
      if (nxt) d += `H${X(nxt[0])}`;
    });
    svg.append(s("path", { d, fill: "none", stroke: se.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    // değişim noktaları
    pts.slice(0, -1).forEach((p, k) => {
      if (p[se.i] == null || (k > 0 && pts[k - 1][se.i] === p[se.i])) return;
      svg.append(s("circle", { cx: X(p[0]), cy: Y(p[se.i]), r: 3.5, fill: se.color, stroke: "var(--surface)", "stroke-width": 2 }));
    });
  }
  // crosshair
  const cross = s("line", { y1: m.t, y2: H - m.b, stroke: "var(--muted)", "stroke-width": 1, "stroke-dasharray": "3 3", visibility: "hidden" });
  const dots = series.map(se => s("circle", { r: 5, fill: se.color, stroke: "var(--surface)", "stroke-width": 2, visibility: "hidden" }));
  const hit = s("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent", tabindex: 0 });
  svg.append(cross, ...dots, hit);
  wrap.append(svg);

  const tip = h("div", { class: "tooltip hidden" }); wrap.append(tip);
  const valAt = t => { let r = pts[0]; for (const p of pts) { if (p[0] <= t) r = p; else break; } return r; };
  const show = clientX => {
    const box = svg.getBoundingClientRect();
    const px = (clientX - box.left) * (W / box.width);
    const t = t0 + (Math.min(Math.max(px, m.l), W - m.r) - m.l) / (W - m.l - m.r) * (t1 - t0);
    const p = valAt(t), x = X(t);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    series.forEach((se, k) => {
      const v = p[se.i];
      dots[k].setAttribute("visibility", v == null ? "hidden" : "visible");
      if (v != null) { dots[k].setAttribute("cx", x); dots[k].setAttribute("cy", Y(v)); }
    });
    tip.replaceChildren(h("div", { class: "d" }, fmtDate(t, true)),
      ...[...series].reverse().map(se => h("div", { class: "r" }, h("i", { style: `background:${se.color}` }), h("b", {}, p[se.i] == null ? "yok" : fmtTL(p[se.i])), h("span", {}, se.name))));
    tip.classList.remove("hidden");
    const left = x * (box.width / W);
    tip.style.left = (left + 14 + 190 > box.width ? left - 14 - tip.offsetWidth : left + 14) + "px";
    tip.style.top = "10px";
  };
  hit.addEventListener("pointermove", e => show(e.clientX));
  hit.addEventListener("pointerleave", () => { tip.classList.add("hidden"); cross.setAttribute("visibility", "hidden"); dots.forEach(d => d.setAttribute("visibility", "hidden")); });

  const depo = hist.p.map(p => p[1]).filter(v => v != null), yeni = hist.p.map(p => p[2]).filter(v => v != null);
  const last = hist.p.at(-1);
  const st = (k, v) => h("div", {}, h("span", { class: "muted" }, k), h("b", {}, v));
  stats.append(
    st("Şu an Depo", last[1] != null ? fmtTL(last[1]) : "yok"),
    st("En düşük Depo", depo.length ? fmtTL(Math.min(...depo)) : "—"),
    st("Şu an sıfırı", fmtTL(last[2])),
    st("En iyi indirim", depo.length && yeni.length ? `%${Math.round((1 - Math.min(...depo) / Math.max(...yeni)) * 100)}` : "—"),
    h("div", { style: "margin-left:auto;align-self:end" }, h("a", { href: `https://www.amazon.com.tr/dp/${S.chartAsin}?aod=1`, target: "_blank", rel: "noopener" }, "Amazon'da aç ↗")));
  table.append(h("table", { class: "data" },
    h("thead", {}, h("tr", {}, h("th", {}, "Tarih"), h("th", {}, "Amazon Depo"), h("th", {}, "Sıfır"))),
    h("tbody", {}, [...hist.p].reverse().map(p => h("tr", {}, h("td", {}, fmtDate(p[0], true)), h("td", {}, p[1] == null ? "yok" : fmtTL(p[1])), h("td", {}, fmtTL(p[2])))))));
}

/* ------------------------------------------------------------------ */
/* Ayarlar                                                             */
/* ------------------------------------------------------------------ */
function renderSettings() {
  if (!S.cfg || S.settingsDirty) return;
  const a = S.cfg.ayarlar;
  const f = $("#settingsForm"); f.replaceChildren();
  const tog = (key, lbl, hint, obj = a, path = key) => h("div", { class: "row-check" },
    h("div", {}, h("div", { class: "lbl" }, lbl), h("div", { class: "h" }, hint)),
    h("label", { class: "switch" }, h("input", { type: "checkbox", "data-k": path, checked: !!obj[key] }), h("span")));
  const num = (key, lbl, hint, suf, min, max) => h("div", { class: "row-check" },
    h("div", {}, h("div", { class: "lbl" }, lbl), h("div", { class: "h" }, hint)),
    h("div", { class: "suffix", "data-s": suf }, h("input", { class: "inp", type: "number", "data-k": key, value: a[key] ?? "", min, max, style: "width:120px;padding-right:34px" })));
  const ss = a.sessiz_saatler || {}, oz = a.gunluk_ozet || {};
  const bek = a.istekler_arasi_bekleme_sn || [2, 5];
  f.append(
    h("div", { class: "card" }, h("h3", {}, "Kontrol"),
      num("kontrol_araligi_sn", "Kontrol aralığı", "Turlar arası bekleme. Çok düşük değer Amazon engeline yol açabilir.", "sn", 20, 3600),
      h("div", { class: "row-check" }, h("div", {}, h("div", { class: "lbl" }, "İstekler arası bekleme"), h("div", { class: "h" }, "Amazon'a art arda istekler arası rastgele süre")),
        h("div", { class: "inline-inputs" }, h("input", { class: "inp", type: "number", "data-k": "bek0", value: bek[0], min: 0, style: "width:70px" }), "–",
          h("input", { class: "inp", type: "number", "data-k": "bek1", value: bek[1], min: 0, style: "width:70px" }), h("span", { class: "muted" }, "sn"))),
      num("arama_detay_limiti", "Arama başına incelenen ürün", "Kelime takiplerinde her turda en fazla bu kadar ürünün teklifleri açılır.", "adet", 1, 30),
      num("arama_tekrar_kontrol_dk", "Arama sonucu yenileme", "Aynı arama sonucunun teklifleri en sık bu aralıkla yeniden kontrol edilir.", "dk", 1, 240)),
    h("div", { class: "card" }, h("h3", {}, "Bildirimler"),
      tog("urun_basina_tek_bildirim", "Aynı ürün için tek bildirim", "Bir ürün bir kez bildirildikten sonra yeni teklif, fiyat düşüşü veya satıldı bildirimi gelmez. Telegram'da /sifirla ile tekrar açılabilir."),
      num("tek_bildirim_sifirlama_gun", "Tekrar bildirim süresi", "Tek bildirim açıkken bu kadar gün sonra aynı ürün tekrar bildirilebilir. 0 = asla.", "gün", 0, 365),
      tog("fiyat_dususunde_bildir", "Fiyat düşüşünde bildir", "Bilinen bir Depo teklifinin fiyatı düşerse haber ver."),
      num("min_fiyat_dususu_yuzde", "En az düşüş oranı", "Bu orandan küçük düşüşleri bildirme.", "%", 0, 90),
      tog("tukendiginde_bildir", "Satıldığında bildir", "Bildirilen bir Depo teklifi kalkınca sessiz mesaj gönder."),
      tog("resimli_bildirim", "Ürün resmiyle gönder", "Bildirimlerde ürün fotoğrafı göster."),
      tog("ilk_calistirmada_mevcutlari_bildir", "İlk çalıştırmada mevcutları bildir", "Kapalıysa ilk turda Depo'da olanlar sessizce kaydedilir."),
      tog("hata_bildirimi", "Hata uyarısı", "Bir ürün uzun süre kontrol edilemezse haber ver.")),
    h("div", { class: "card" }, h("h3", {}, "Sessiz saatler"),
      tog("aktif", "Sessiz saatler", "Bu saatlerde bildirimler sessiz (titreşimsiz) gelir.", ss, "ss.aktif"),
      h("div", { class: "row-check" }, h("div", { class: "lbl" }, "Saat aralığı"),
        h("div", { class: "inline-inputs" }, h("input", { class: "inp", type: "time", "data-k": "ss.baslangic", value: ss.baslangic || "00:00" }), "–",
          h("input", { class: "inp", type: "time", "data-k": "ss.bitis", value: ss.bitis || "08:00" })))),
    h("div", { class: "card" }, h("h3", {}, "Günlük özet"),
      tog("aktif", "Günlük özet gönder", "Her gün takip listesinin durumunu özetler.", oz, "oz.aktif"),
      h("div", { class: "row-check" }, h("div", { class: "lbl" }, "Gönderim saati"),
        h("input", { class: "inp", type: "time", "data-k": "oz.saat", value: oz.saat || "09:00", style: "width:130px" }))),
  );
}

function collectSettings(c) {
  const a = c.ayarlar;
  a.sessiz_saatler ||= {}; a.gunluk_ozet ||= {};
  for (const el of $$("#settingsForm [data-k]")) {
    const k = el.dataset.k;
    const v = el.type === "checkbox" ? el.checked : el.type === "number" ? (el.value === "" ? null : +el.value) : el.value;
    if (k === "bek0" || k === "bek1") { a.istekler_arasi_bekleme_sn ||= [2, 5]; a.istekler_arasi_bekleme_sn[k === "bek0" ? 0 : 1] = v ?? 0; }
    else if (k.startsWith("ss.")) a.sessiz_saatler[k.slice(3)] = v;
    else if (k.startsWith("oz.")) a.gunluk_ozet[k.slice(3)] = v;
    else a[k] = v;
  }
  if (a.kontrol_araligi_sn < 20) a.kontrol_araligi_sn = 20;
}

/* ------------------------------------------------------------------ */
/* Ekle / düzenle                                                      */
/* ------------------------------------------------------------------ */
function setType(t) {
  S.editType = t;
  $$("#typeSeg button").forEach(b => b.setAttribute("aria-pressed", b.dataset.t === t));
  $$("#editForm [data-for]").forEach(el => el.classList.toggle("hidden", el.dataset.for !== t));
}
function openEdit(t) {
  const f = $("#editForm"); f.reset();
  S.editId = t?.id || null;
  $("#editTitle").textContent = t ? "Takibi düzenle" : "Ürün ekle";
  setType(t?.tur || "asin");
  $("#typeSeg").classList.toggle("hidden", !!t);
  if (t) {
    f.link.value = t.asin || ""; f.arama.value = t.arama || ""; f.ad.value = t.ad || "";
    f.max_fiyat.value = t.max_fiyat ?? ""; f.min_indirim_yuzde.value = t.min_indirim_yuzde ?? "";
    f.min_durum.value = t.min_durum || 0;
    f.icermeli.value = (t.icermeli || []).join(", "); f.icermemeli.value = (t.icermemeli || []).join(", ");
  }
  updateAsinHint();
  $("#editDlg").showModal();
  (S.editType === "asin" ? f.link : f.arama).focus();
}
function updateAsinHint() {
  const v = $("#editForm").link.value, a = asinBul(v), hint = $("#asinHint");
  if (!v) { hint.textContent = "Ürün sayfasının linkini yapıştırın."; hint.style.color = ""; return; }
  if (a) {
    const known = S.history[a]?.baslik;
    hint.textContent = `✓ ASIN: ${a}${known ? " — " + known.slice(0, 70) : ""}`; hint.style.color = "var(--ok)";
    const f = $("#editForm"); if (known && !f.ad.value) f.ad.placeholder = known.slice(0, 60);
  } else { hint.textContent = "Linkte ASIN bulunamadı (…/dp/B0XXXXXXXX biçiminde olmalı)."; hint.style.color = "var(--bad)"; }
}
async function saveEdit(e) {
  e.preventDefault();
  const f = $("#editForm"), t = S.editType;
  const list = s => s.split(",").map(x => x.trim()).filter(Boolean);
  const asin = asinBul(f.link.value);
  if (t === "asin" && !asin) { toast("Geçerli bir Amazon linki veya ASIN girin.", true); return; }
  if (t === "arama" && !f.arama.value.trim()) { toast("Arama kelimesi girin.", true); return; }
  const num = v => v === "" ? null : +v;
  const item = {
    ad: f.ad.value.trim() || (t === "asin" ? (S.history[asin]?.baslik || asin).slice(0, 60) : f.arama.value.trim()),
    tur: t, asin: t === "asin" ? asin : "", arama: t === "arama" ? f.arama.value.trim() : "",
    max_fiyat: num(f.max_fiyat.value), min_indirim_yuzde: num(f.min_indirim_yuzde.value), min_durum: +f.min_durum.value,
    icermeli: t === "arama" ? list(f.icermeli.value) : [], icermemeli: t === "arama" ? list(f.icermemeli.value) : [],
  };
  const btn = $("#editSave");
  await withBusy(btn, async () => {
    const id = S.editId;
    await mutateConfig(c => {
      if (id) { const x = c.takip.find(x => x.id === id); if (x) Object.assign(x, item); }
      else {
        if (t === "asin" && c.takip.some(x => x.asin === asin)) throw new Error("Bu ürün zaten takip listesinde.");
        if (t === "arama" && c.takip.some(x => x.tur === "arama" && (x.arama || "").toLowerCase() === item.arama.toLowerCase())) throw new Error("Bu arama zaten takip listesinde.");
        c.takip.push({ id: rid(), aktif: true, eklenme: Math.floor(Date.now() / 1000), ...item });
      }
    }, id ? `Takip düzenlendi: ${item.ad}` : `Takip eklendi: ${item.ad}`);
    $("#editDlg").close();
  });
}

/* ------------------------------------------------------------------ */
/* Sekmeler, olaylar, oturum                                           */
/* ------------------------------------------------------------------ */
function switchTab(tab) {
  S.tab = tab;
  $$("nav.tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === tab));
  $$("[data-panel]").forEach(p => p.classList.toggle("hidden", p.dataset.panel !== tab));
  if (tab === "grafik") { renderChartSelect(); renderChart(); }
}

function bind() {
  $$("nav.tabs button").forEach(b => b.onclick = () => switchTab(b.dataset.tab));
  $("#refreshBtn").onclick = () => refresh();
  $("#logoutBtn").onclick = () => { if (DEMO || confirm("Bu tarayıcıdaki erişim anahtarı silinsin mi?")) logout(); };
  $("#themeBtn").onclick = () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next; localStorage.setItem(LS + ".theme", next);
    if (S.tab === "grafik") renderChart();
  };
  $("#filterInput").oninput = e => { S.q = e.target.value; renderWatches(); };
  $$("#filterSeg button").forEach(b => b.onclick = () => { S.filter = b.dataset.f; $$("#filterSeg button").forEach(x => x.setAttribute("aria-pressed", x === b)); renderWatches(); });
  $$("#rangeSeg button").forEach(b => b.onclick = () => { S.range = +b.dataset.r; $$("#rangeSeg button").forEach(x => x.setAttribute("aria-pressed", x === b)); renderChart(); });
  $("#chartSelect").onchange = e => { S.chartAsin = e.target.value; renderChart(); };
  $("#addBtn").onclick = () => openEdit();
  $$("#typeSeg button").forEach(b => b.onclick = () => setType(b.dataset.t));
  $("#editForm").link.addEventListener("input", updateAsinHint);
  $("#editForm").addEventListener("submit", saveEdit);
  $$("#editDlg [data-close]").forEach(b => b.onclick = () => $("#editDlg").close());
  $("#settingsForm").addEventListener("input", () => { S.settingsDirty = true; });
  $("#settingsForm").addEventListener("change", () => { S.settingsDirty = true; });
  $("#saveSettings").onclick = e => withBusy(e.currentTarget, async () => { S.settingsDirty = false; await mutateConfig(collectSettings, "Ayarlar güncellendi"); });

  $("#startBtn").onclick = e => withBusy(e.currentTarget, async () => {
    if (activeRuns().length) { toast("Bot zaten çalışıyor veya kuyrukta."); return; }
    if (S.cfg?.ayarlar?.duraklatildi) await mutateConfig(c => { c.ayarlar.duraklatildi = false; }, "Bot sürdürüldü");
    await dispatch("izle"); toast("Bot başlatılıyor… (~30 sn)"); setTimeout(() => refresh(true), 6000);
  });
  $("#restartBtn").onclick = e => withBusy(e.currentTarget, async () => {
    const n = await cancelRuns(); await dispatch("izle");
    toast(n ? "Bot yeniden başlatılıyor…" : "Bot başlatılıyor…"); setTimeout(() => refresh(true), 6000);
  });
  $("#stopBtn").onclick = e => withBusy(e.currentTarget, async () => {
    if (!confirm("Çalışan bot durdurulsun mu?\n\nNot: Saatlik zamanlayıcı botu en geç 1 saat içinde yeniden başlatır. Kalıcı olarak susturmak için 'Duraklat'ı kullanın.")) return;
    const n = await cancelRuns(); toast(n ? `${n} çalışma durduruluyor…` : "Çalışan bot yok."); setTimeout(() => refresh(true), 5000);
  });
  $("#pauseBtn").onclick = e => withBusy(e.currentTarget, async () => {
    const p = !S.cfg.ayarlar.duraklatildi;
    await mutateConfig(c => { c.ayarlar.duraklatildi = p; }, p ? "Bot duraklatıldı" : "Bot sürdürüldü");
    toast(p ? "Kontroller duraklatıldı (Telegram komutları çalışmaya devam eder)" : "Kontroller sürüyor");
  });
  $("#testBtn").onclick = e => withBusy(e.currentTarget, async () => { await dispatch("test"); toast("Test mesajı ~30 sn içinde Telegram'a gelecek."); });

  $("#setupForm").onsubmit = async e => {
    e.preventDefault();
    const f = e.target;
    S.auth = { owner: f.owner.value.trim(), repo: f.repo.value.trim(), token: f.token.value.trim() };
    try { await gh(""); } catch (err) {
      toast(err.status === 404 ? "Repo bulunamadı veya anahtarın bu repoya erişimi yok." : "Bağlanılamadı: " + err.message, true); return;
    }
    localStorage.setItem(LS, JSON.stringify(S.auth));
    start();
  };
  let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => S.tab === "grafik" && renderChart(), 150); });
}

function logout() { localStorage.removeItem(LS); if (DEMO) location.search = ""; else location.reload(); }

function start() {
  $("#setup").classList.add("hidden"); $("#app").classList.remove("hidden");
  $("#repoName").textContent = DEMO ? "· demo" : `· ${S.auth.owner}/${S.auth.repo}`;
  refresh();
  setInterval(() => document.visibilityState === "visible" && refresh(true), 30000);
}

function init() {
  const th = localStorage.getItem(LS + ".theme"); if (th) document.documentElement.dataset.theme = th;
  bind();
  if (DEMO) { $("#demoBanner").classList.remove("hidden"); S.auth = { owner: "demo", repo: "Amazon-depo-bot" }; return start(); }
  try { S.auth = JSON.parse(localStorage.getItem(LS)); } catch {}
  if (S.auth?.token) return start();
  // GitHub Pages adresinden kullanıcı/repo tahmini: kullanici.github.io/repo
  const m = location.hostname.match(/^([^.]+)\.github\.io$/);
  const f = $("#setupForm");
  if (m) { f.owner.value = m[1]; const r = location.pathname.split("/").filter(Boolean)[0]; if (r) f.repo.value = r; }
  $("#setup").classList.remove("hidden");
}

/* ------------------------------------------------------------------ */
/* Demo verisi                                                         */
/* ------------------------------------------------------------------ */
function demoData() {
  if (S.cfg) return;
  const now = Math.floor(Date.now() / 1000), D = 86400;
  S.cfg = {
    ayarlar: { kontrol_araligi_sn: 60, istekler_arasi_bekleme_sn: [2, 5], duraklatildi: false, fiyat_dususunde_bildir: true, min_fiyat_dususu_yuzde: 1,
      tukendiginde_bildir: false, ilk_calistirmada_mevcutlari_bildir: true, resimli_bildirim: true, arama_detay_limiti: 8, arama_tekrar_kontrol_dk: 15,
      sessiz_saatler: { aktif: true, baslangic: "00:30", bitis: "08:00" }, gunluk_ozet: { aktif: true, saat: "09:00" }, hata_bildirimi: true },
    takip: [
      { id: "a1", ad: "iPhone 18 Pro Max 512 GB", tur: "asin", asin: "B0HJ9ZP2TT", max_fiyat: 150000, min_durum: 0, aktif: true },
      { id: "a2", ad: "Sony WH-1000XM6 Kulaklık", tur: "asin", asin: "B0DEMO0002", max_fiyat: 9000, min_indirim_yuzde: 20, min_durum: 3, aktif: true },
      { id: "a3", ad: "PlayStation 5", tur: "arama", arama: "playstation 5 konsol", icermeli: ["playstation 5"], icermemeli: ["kılıf", "stand"], max_fiyat: 25000, min_durum: 3, aktif: true },
      { id: "a4", ad: "Dyson V15 Detect", tur: "asin", asin: "B0DEMO0004", max_fiyat: 20000, min_durum: 0, aktif: false },
    ],
  };
  const series = (base, n, depoFn) => { const p = []; let t = now - 32 * D; for (let i = 0; i < n; i++) { p.push([t, depoFn(i), Math.round(base * (1 + Math.sin(i / 5) * .02))]); t += Math.round(32 * D / n); } return p; };
  S.history = {
    B0HJ9ZP2TT: { baslik: "Apple iPhone 18 Pro Max, 512 GB, A20 Pro Çip", resim: "https://m.media-amazon.com/images/I/317hxGxf26L.jpg",
      p: series(156649, 40, i => i < 8 ? null : i < 20 ? 141200 - i * 300 : i < 26 ? null : i < 34 ? 136990 : 132450.5) },
    B0DEMO0002: { baslik: "Sony WH-1000XM6 Kablosuz Gürültü Önleyici Kulaklık", resim: "", p: series(12999, 30, i => i % 9 < 3 ? null : 9800 - (i % 9) * 120) },
  };
  S.status = { son_kontrol: now - 34, tur: 212, istek: 1480, engel: 3, baslangic: now - 3.5 * 3600, bitis_plan: now + 2.2 * 3600, durum: "calisiyor",
    takipler: {
      a1: { son_kontrol: now - 34, depo_sayisi: 2, depo_en_dusuk: 132450.5, yeni_en_dusuk: 156649, resim: S.history.B0HJ9ZP2TT.resim,
        teklifler: [{ durum: "İkinci El - Yeni Gibi", fiyat: 132450.5 }, { durum: "İkinci El - Çok İyi", fiyat: 134900 }] },
      a2: { son_kontrol: now - 30, depo_sayisi: 0, yeni_en_dusuk: 12999 },
      a3: { son_kontrol: now - 25, sonuc_sayisi: 18, eslesen: 6, incelenen: 2 },
      a4: { son_kontrol: now - 5 * D },
    } };
  S.notifs = [
    { ts: now - 1200, tip: "dusus", asin: "B0HJ9ZP2TT", baslik: S.history.B0HJ9ZP2TT.baslik, fiyat: 132450.5, eski_fiyat: 136990, durum: "İkinci El - Yeni Gibi", takip: "iPhone 18 Pro Max 512 GB", resim: S.history.B0HJ9ZP2TT.resim },
    { ts: now - 7 * 3600, tip: "yeni", asin: "B0HJ9ZP2TT", baslik: S.history.B0HJ9ZP2TT.baslik, fiyat: 134900, durum: "İkinci El - Çok İyi", takip: "iPhone 18 Pro Max 512 GB", resim: S.history.B0HJ9ZP2TT.resim },
    { ts: now - 2 * D, tip: "tukendi", asin: "B0DEMO0002", baslik: S.history.B0DEMO0002.baslik, fiyat: 8960, durum: "", takip: "Sony WH-1000XM6 Kulaklık" },
    { ts: now - 3 * D, tip: "yeni", asin: "B0DEMO0002", baslik: S.history.B0DEMO0002.baslik, fiyat: 8960, durum: "İkinci El - Yeni Gibi", takip: "Sony WH-1000XM6 Kulaklık" },
  ];
  S.runs = [{ id: 1, status: "in_progress" }];
  S.chartAsin = "B0HJ9ZP2TT";
}

init();
})();
