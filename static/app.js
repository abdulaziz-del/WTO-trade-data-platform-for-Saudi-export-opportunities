"use strict";
const byId = id => document.getElementById(id);
const value = id => byId(id).value.trim();
const put = (id, text) => { byId(id).textContent = text; };
const sources = {
  current: "اكتملت المزامنة", limited: "تغطية جزئية", starting: "جارٍ التحميل",
  stale: "بيانات قديمة", failed: "تعذّر التحديث", unconfigured: "مصدر WTO غير مهيأ"
};
let notifications = [], opportunities = [], filtered = [], page = 1;
let health = {}, timer, generation = 0;
const pageSize = 20;

function element(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function showPage(id) {
  document.querySelectorAll(".page").forEach(panel => panel.classList.toggle("active", panel.id === "page-" + id));
  document.querySelectorAll(".nav-item").forEach(nav => {
    const active = nav.dataset.page === id;
    nav.classList.toggle("active", active);
    if (active) put("page-title", nav.childNodes[2].textContent.trim());
  });
  if (id === "settings") checkHealth();
  window.scrollTo(0, 0);
}

async function api(path, body) {
  const options = {};
  if (body) {
    const token = value("operator");
    if (!token) throw Error("يلزم إدخال رمز المشغّل في الإعدادات");
    if (!window.isSecureContext) throw Error("يتطلب الإجراء اتصالاً آمناً");
    options.method = "POST";
    options.headers = {"Content-Type":"application/json", Authorization:"Bearer " + token};
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw Error("تعذّر الاتصال بالخادم");
  }
  if (!response.ok) {
    const errors = {400:"تحقق من المدخلات",401:"رمز المشغّل غير صالح",403:"لا توجد صلاحية لهذا الإجراء",409:"التحديث قيد التنفيذ",
      429:"انتظر قليلاً قبل إعادة المحاولة",502:"تعذّر الاتصال بالمصدر",503:"الخدمة غير مهيأة أو غير متاحة"};
    throw Error(errors[response.status] || "تعذّر إتمام الطلب");
  }
  return response.json();
}

function status(info) {
  const label = info.refreshing ? "جارٍ التحديث" : sources[info.source] || "غير متاح";
  put("api-status", label);
  byId("api-status").className = "badge " + (info.source === "current" ? "badge-green" : "badge-amber");
  put("health-info", label + "\nآخر مزامنة ناجحة — " +
    (info.cached_at ? new Date(info.cached_at).toLocaleString("ar") : "لا توجد") +
    "\nالإشعارات — " + info.notifications + "\nالفرص الأولية — " + info.opportunities);
}

async function checkHealth() {
  await loadSources();
  try { status(await api("health")); }
  catch (error) { put("health-info", error.message); }
}

async function doRefresh() {
  try {
    await api("refresh", {});
    await loadAll();
  } catch (error) { put("notice", error.message); }
}

async function loadAll() {
  clearTimeout(timer);
  const request = ++generation;
  const examples = byId("examples").checked;
  const suffix = examples ? "?examples=1" : "";
  put("notice", examples ? "أمثلة غير موثقة — لا تعتمد على الدرجات أو النسب أو المراجع لاتخاذ قرار." : "");
  for (const id of ["opp-detail","notif-detail","dash-opps","opp-list","dash-tariff-body","tariff-full-body"]) {
    byId(id).replaceChildren();
  }
  opportunities = [];
  try {
    const [info, stats, opps, tariffs, first] = await Promise.all([
      api("health"), api("stats"), api("opportunities" + suffix),
      api("tariffs" + suffix), api("notifications?rows=100")
    ]);
    if (request !== generation) return;
    if (info.cached_at !== stats.cached_at || info.cached_at !== first.cached_at ||
        (!examples && info.cached_at !== opps.cached_at)) {
      timer = setTimeout(loadAll, 500);
      return;
    }
    const rows = first.notifications;
    for (let i = 2; i <= first.pages; i++) {
      const next = await api("notifications?rows=100&page=" + i);
      if (request !== generation) return;
      if (next.cached_at !== first.cached_at) return loadAll();
      rows.push(...next.notifications);
    }
    if (request !== generation) return;
    health = info;
    status(info);
    notifications = rows;
    opportunities = opps.opportunities;
    const available = Boolean(info.cached_at);
    put("m-notifs", available ? stats.total_notifications : "—");
    put("m-open", available ? stats.open : "—");
    put("m-opps", available ? stats.total_opportunities : "—");
    put("markets", available ? new Set(rows.map(n => n.member).filter(Boolean)).size : "—");
    put("opp-badge", byId("m-opps").textContent);
    put("notif-badge", byId("m-notifs").textContent);
    const country = byId("opp-country");
    const previous = country.value;
    country.replaceChildren(new Option("كل الدول", ""));
    for (const name of new Set(opportunities.map(o => o.country).filter(Boolean))) country.add(new Option(name, name));
    country.value = previous;
    byId("opp-priority").disabled = !examples;
    if (!examples) byId("opp-priority").value = "";
    cards("dash-opps", opportunities.slice(0,5), true);
    cards("dash-notifs", rows.slice(0,5), false);
    filterOpps();
    filterNotifs();
    renderTariffs(tariffs.tariffs);
    if (info.refreshing || info.source === "starting") timer = setTimeout(loadAll, 2000);
  } catch (error) {
    if (request !== generation) return;
    put("notice", error.message);
    notifications = [];
    filtered = [];
    for (const id of ["m-notifs","m-open","m-opps","markets","opp-badge","notif-badge"]) put(id, "—");
    for (const id of ["dash-notifs","notif-list","dash-opps","opp-list"]) put(id, "تعذّر تحميل البيانات");
    byId("notif-pager").style.display = "none";
    status({source:"failed", notifications:"—", opportunities:"—"});
  }
}

function cards(id, records, opp) {
  const list = byId(id);
  list.replaceChildren();
  if (!records.length) {
    list.append(element("div", health.cached_at ? "لا نتائج" : "لا تتوفر بيانات من المصدر", "empty-state"));
  }
  for (const item of records) {
    const card = element("button", item.title || item.symbol, "list-item");
    const meta = opp ? [item.country, item.hs, item.example ? "مثال غير موثق · " + item.priority + " · " + item.score : "إشارة أولية"]
                     : [item.type, item.member, item.status, item.date];
    card.append(element("span", meta.join(" · "), "item-meta"));
    if (item.example) {
      const bar = element("span", "", "score-bar");
      const fill = element("span", "", "score-fill");
      fill.style.width = item.score + "%";
      fill.style.background = "var(--amber)";
      bar.append(fill);
      card.append(bar);
    }
    card.onclick = () => detail(item, opp);
    list.append(card);
  }
}

function link(parent, label, href) {
  if (!href) return;
  try {
    const url = new URL(href);
    if (url.protocol !== "https:" || url.username || url.password) return;
    const anchor = element("a", label + " · " + url.hostname);
    anchor.href = url.href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    parent.append(anchor);
  } catch { /* Ignore invalid external links. */ }
}

function detail(item, opp) {
  showPage(opp ? "opportunities" : "notifications");
  const panel = byId(opp ? "opp-detail" : "notif-detail");
  panel.replaceChildren(element("h3", item.title));
  if (opp) {
    panel.append(element("p", [item.country, "HS " + item.hs, item.type, item.source].filter(Boolean).join(" · ")));
    panel.append(element("p", item.example ?
      "مثال غير موثق — " + item.score + "/100 · " + item.priority + " · " + item.agreement :
      "إشارة أولية تحتاج إلى تحقق. لا توجد درجة معتمدة."));
  } else {
    panel.append(element("p", [item.symbol, item.member, item.date, item.type, item.status].join(" · ")));
    if (item.commentDeadline) panel.append(element("p", "موعد التعليق — " + item.commentDeadline));
    panel.append(element("p", (item.products || []).join("، ")));
    for (const match of item.saudiMatch || []) panel.append(element("p", "تطابق محتمل — HS " + match.hs));
    for (const doc of item.docs || []) link(panel, doc.name, doc.url);
    link(panel, "ePing", item.epingLink);
  }
  if (item.runId) {
    panel.append(element("p", "ePing · دفعة " + item.runId + " · " + new Date(item.retrievedAt).toLocaleString("ar")));
    const history = element("button", "سجل الإصدارات والمصدر", "btn btn-secondary");
    const versions = element("div", "");
    history.onclick = async () => {
      try {
        const key = opp ? item.source : item.id;
        const data = await api("notifications/history?id=" + encodeURIComponent(key));
        versions.replaceChildren();
        for (const v of data.versions) {
          const details = element("details", "");
          details.append(element("summary", v.finished + " · " + v.record.title));
          details.append(element("p", [v.record.symbol, v.record.member, v.record.commentDeadline, v.endpoint, "SHA-256 " + v.checksum].join("\n")));
          versions.append(details);
        }
      } catch (error) { versions.textContent = error.message; }
    };
    panel.append(history, versions);
  }
  const output = element("div", "", "ai-output");
  const analyze = element("button", "تحليل خارجي بالذكاء الاصطناعي", "btn btn-ai");
  analyze.onclick = async () => {
    analyze.disabled = true;
    output.textContent = "جارٍ التحليل";
    try {
      const result = await api(opp ? "analyze-opportunity" : "analyze", item);
      output.textContent = "تحليل آلي غير موثق — يتطلب مراجعة متخصصة\n" + result.analysis;
    } catch (error) { output.textContent = error.message; }
    finally { analyze.disabled = false; }
  };
  panel.append(analyze, output);
  panel.scrollIntoView({block:"nearest"});
}

function filterOpps() {
  const query = value("opp-search").toLowerCase();
  const country = value("opp-country"), priority = value("opp-priority");
  cards("opp-list", opportunities.filter(o =>
    (!country || o.country === country) && (!priority || o.priority === priority) &&
    [o.title,o.titleEn,o.hs].some(field => (field || "").toLowerCase().includes(query))), true);
}

function filterNotifs() {
  const query = value("notif-search").toLowerCase(), member = value("notif-member").toLowerCase();
  const type = value("notif-type"), open = value("notif-status");
  filtered = notifications.filter(n => (!type || n.type === type) &&
    (!open || n.status === "مفتوح للتعليق") && n.member.toLowerCase().includes(member) &&
    (n.title + " " + n.symbol).toLowerCase().includes(query));
  page = 1;
  paginate(0);
}

function paginate(delta) {
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  page = Math.max(1, Math.min(pages, page + delta));
  cards("notif-list", filtered.slice((page-1)*pageSize, page*pageSize), false);
  byId("notif-pager").style.display = pages > 1 ? "flex" : "none";
  put("notif-page-info", page + "/" + pages + " (" + filtered.length + ")");
  byId("notif-prev").disabled = page === 1;
  byId("notif-next").disabled = page === pages;
}

function renderTariffs(rows) {
  const markets = ["الصين","الهند","EU","USA","اليابان"];
  for (const id of ["dash-tariff-body","tariff-full-body"]) {
    const table = byId(id);
    table.replaceChildren();
    const banner = table.insertRow().insertCell();
    banner.colSpan = id === "tariff-full-body" ? 8 : 7;
    banner.textContent = rows.length ? "أمثلة غير موثقة لعام 2023" : "لا تتوفر تعريفات موثقة";
    for (const t of rows) {
      const row = table.insertRow();
      row.insertCell().textContent = t.product;
      row.insertCell().textContent = t.hs;
      const rates = [t.china,t.india,t.eu,t.usa,t.japan];
      for (const rate of rates) {
        const cell = row.insertCell();
        cell.textContent = rate + "%";
        cell.className = rate < 5 ? "tbl-good" : rate < 10 ? "tbl-mid" : "tbl-bad";
      }
      if (id === "tariff-full-body") row.insertCell().textContent =
        markets.filter((_, i) => rates[i] === Math.min(...rates)).join("، ");
    }
  }
}

async function liveSearch() {
  const params = new URLSearchParams();
  for (const [id,key] of Object.entries({text:"freeText", hs:"hs", from:"distributionDateFrom", to:"distributionDateTo"})) {
    if (value("s-" + id)) params.set(key, value("s-" + id));
  }
  if (!params.size) return put("search-results", "أدخل مصطلح بحث");
  put("search-results", "جارٍ البحث");
  try {
    const data = await api("wto/live-search?" + params);
    if (!data.notifications.length) return put("search-results","لا نتائج");
    cards("search-results", data.notifications, false);
    byId("search-results").prepend(element("p", data.notifications.length + " من " + data.total));
  } catch (error) { put("search-results", error.message); }
}

for (const button of document.querySelectorAll("[data-page]")) button.onclick = () => showPage(button.dataset.page);
const actions = {doRefresh, checkHealth, liveSearch, filterNotifs, filterOpps};
for (const button of document.querySelectorAll("[data-action]")) button.onclick = actions[button.dataset.action];
for (const input of document.querySelectorAll("#page-opportunities .filters input,#page-opportunities .filters select,#page-notifications .filters input,#page-notifications .filters select")) {
  input.oninput = input.id.startsWith("opp-") ? filterOpps : filterNotifs;
}
byId("notif-prev").onclick = () => paginate(-1);
byId("notif-next").onclick = () => paginate(1);
byId("examples").onchange = loadAll;
loadAll();

function addRow(id, cells) {
  const row = byId(id).insertRow();
  for (const entry of cells) row.insertCell().textContent = entry ?? "—";
}

async function loadSources() {
  const labels = {...sources, running:"قيد التنفيذ", history:"تاريخي", live:"دوري", query:"استعلام"};
  byId("series-fetch").disabled = true;
  byId("source-runs").replaceChildren();
  byId("series-data").replaceChildren();
  try {
    const data = await api("sources");
    put("storage-status", data.storage === "memory" ? "تخزين مؤقت فقط" : "PostgreSQL · آخر ٣٠ محاولة");
    for (const run of data.runs) {
      addRow("source-runs", [run.id, run.source, labels[run.scope], new Date(run.started).toLocaleString("ar"),
        labels[run.state], run.count, run.new_versions]);
    }
    byId("series-fetch").disabled = !data.series_enabled;
    const rows = data.series || [];
    put("series-info", rows.length ? "دفعة " + rows[0].id + " · " + rows[0].finished :
      data.series_enabled ? "لم تُستورد أي سلسلة بعد" : "الاستيراد غير مفعّل");
    for (const {payload:r} of rows) {
      addRow("series-data", [r.IndicatorCode, r.Year, r.Partner || r.PartnerCode,
        r.ProductOrSector || r.ProductOrSectorCode, r.Value, r.Unit]);
    }
  } catch (error) { put("storage-status", error.message); }
}

byId("series-fetch").onclick = async () => {
  byId("series-fetch").disabled = true;
  try {
    await api("wto/series", {indicator:value("indicator"),year:value("series-year")});
    await loadSources();
  } catch (error) {
    put("series-info", error.message);
    byId("series-fetch").disabled = false;
  }
};
