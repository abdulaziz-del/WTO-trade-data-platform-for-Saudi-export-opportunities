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
  await Promise.all([loadSources(), loadCatalog()]);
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
  loadExports();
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
    renderTariffs(tariffs);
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

function renderTariffs(data) {
  const rows = data.tariffs;
  const official = data.indicator === "HS_A_0010";
  const years = byId("mfn-year");
  byId("mfn-filter").hidden = !official;
  byId("mfn-source").hidden = !official;
  put("mfn-info", "");
  const ids = ["dash-tariff-body","tariff-full-body"];
  for (const id of ids) {
    const header = byId(id).closest("table").tHead.rows[0];
    const columns = official ? Object.values(data.markets) : ["الصين","الهند","EU","USA","اليابان"];
    if (!official && id === "tariff-full-body") columns.push("أدنى نسبة");
    header.replaceChildren(...["المنتج","HS",...columns].map(name => element("th",name)));
  }
  if (official) {
    const latest = data.years[data.years.length-1];
    years.replaceChildren(...data.years.slice().reverse().map(y => new Option(y,y)));
    const draw = (id, year) => {
      const table = byId(id);
      table.replaceChildren();
      const rates = rows.filter(r => String(r.Year) === year);
      const banner = table.insertRow().insertCell();
      banner.colSpan = Object.keys(data.markets).length + 2;
      banner.textContent = (data.last_update_failed ? "تعذّر آخر تحديث · " : "") +
        year + " · متوسط الرسم القيمي البسيط MFN · " +
        rates.filter(r => r.Value !== null).length + " نسبة متاحة · — لا يوجد سجل · غير متاح = سجل بلا نسبة";
      for (const [code, label] of Object.entries(data.products)) {
        const tr = table.insertRow();
        tr.insertCell().textContent = label;
        tr.insertCell().textContent = code;
        for (const market of Object.keys(data.markets)) {
          const r = rates.find(row => row.ReportingEconomyCode === market && row.ProductOrSectorCode === code);
          const td = tr.insertCell();
          if (!r) td.textContent = "—";
          else {
            td.textContent = (r.Value === null ? "غير متاح" : r.Value + "%") +
              (r.ValueFlag || r.ValueFlagCode ? " · " + (r.ValueFlag || r.ValueFlagCode) : "");
            td.title = r.ProductOrSector;
          }
        }
      }
    };
    years.onchange = () => draw("tariff-full-body",years.value);
    draw("dash-tariff-body",latest);
    draw("tariff-full-body",latest);
    byId("mfn-source").href = data.source;
    put("mfn-info", "WTO · HS_A_0010 · دفعة " + data.run + " · " + new Date(data.retrieved).toLocaleDateString("ar") +
      " · النسب عامة حسب السوق والسنة. يجب التحقق من البند الوطني والمنشأ والمعاملة التفضيلية قبل التسعير.");
    return;
  }
  if (data.source === "storage_error") put("mfn-info","تعذر الوصول إلى قاعدة البيانات.");
  renderExamples(rows);
}

function renderExamples(rows) {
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
  byId("archive-query").disabled = true;
  byId("source-runs").replaceChildren();
  byId("series-data").replaceChildren();
  try {
    const data = await api("sources");
    put("storage-status", data.storage === "memory" ? "تخزين مؤقت فقط" : "PostgreSQL · آخر ٣٠ محاولة");
    byId("archive-query").disabled = data.storage !== "postgresql";
    for (const run of data.runs) {
      addRow("source-runs", [run.id, run.source, labels[run.scope], new Date(run.started).toLocaleString("ar"),
        labels[run.state], run.count, run.new_versions]);
      if (run.source === "wto_lookup" && run.state === "limited") {
        const open = element("button", "عرض", "btn btn-secondary");
        open.onclick = () => requestLookup("wto/archive/" + run.id, {});
        byId("source-runs").lastElementChild.insertCell().append(open);
      }
    }
    byId("series-fetch").disabled = !data.series_enabled;
    const rows = data.series || [];
    put("series-info", rows.length ? "دفعة " + rows[0].id + " · " + rows[0].finished :
      data.series_enabled ? "لم تُستورد أي سلسلة بعد" : "الاستيراد غير مفعّل");
    for (const {payload:r} of rows) {
      addRow("series-data", [r.IndicatorCode, r.Year, r.PartnerEconomy || r.PartnerEconomyCode || r.Partner || r.PartnerCode,
        r.ProductOrSector || r.ProductOrSectorCode, r.Value, r.Unit]);
    }
  } catch (error) { put("storage-status", error.message); }
}

byId("series-fetch").onclick = async () => {
  byId("series-fetch").disabled = true;
  try {
    await api("wto/series", {indicator:value("indicator"),year:value("series-year")});
    await loadSources();
    await loadExports();
  } catch (error) {
    put("series-info", error.message);
    byId("series-fetch").disabled = false;
  }
};

const fieldNames = {
  language:"اللغة", lang:"اللغة", domainIds:"معرّفات المجالات", documentSymbol:"رمز الوثيقة",
  distributionDateFrom:"من تاريخ", distributionDateTo:"إلى تاريخ", countryIds:"معرّفات الدول",
  hs:"رمز النظام المنسق", ics:"تصنيف المواصفات", freeText:"نص البحث", page:"الصفحة",
  pageSize:"حجم الصفحة", member_code:"رمز العضو", name:"الاسم", reporter_member_code:"العضو المبلّغ",
  notification_year:"سنة الإشعار", hs_version:"إصدار النظام المنسق", code:"الرمز", description:"الوصف",
  in_force_only:"السارية فقط", year_of_entry_into_force:"سنة النفاذ", product_codes:"رموز المنتجات",
  product_ids:"معرّفات المنتجات", qrId:"معرّف القيد", i:"رمز المؤشر", r:"الاقتصاد المبلّغ",
  p:"الشريك", ps:"الفترة", pc:"رموز المنتجات", spc:"خيار المنتجات (spc)", fmt:"صيغة البيانات",
  mode:"نمط العرض", dec:"المنازل العشرية", off:"الإزاحة", max:"عدد النتائج", head:"العناوين",
  meta:"البيانات الوصفية", t:"الموضوع", tp:"النوع", frq:"الدورية", ig:"فئة الدخل",
  reg:"المنطقة", gp:"المجموعة", "countries[]":"رموز الدول الرقمية مثل 682"
};

async function loadCatalog() {
  const select = byId("operation");
  if (select.options.length) return;
  try {
    const {operations, language} = await api("wto/catalog");
    const defaults = {language,lang:"1",page:"1",pageSize:"50",fmt:"json",max:"100",r:"682"};
    select.replaceChildren();
    for (const op of operations) select.add(new Option(op.title + " · " + op.path.split("/")[0], op.path));
    select.onchange = () => {
      const op = operations[select.selectedIndex];
      put("lookup-path", op.path);
      put("lookup-message", "");
      put("lookup-json", "");
      byId("lookup-table").replaceChildren();
      byId("lookup-fields").replaceChildren();
      for (const field of op.fields) {
        const label = element("label", fieldNames[field] + " (" + field + ")");
        const input = document.createElement("input");
        input.name = field;
        input.dir = "auto";
        input.maxLength = 250;
        input.value = defaults[field] || "";
        input.readOnly = field === "fmt";
        input.required = field === "qrId" || (field === "i" && op.path.includes("/data"));
        if (field.startsWith("distributionDate")) input.type = "date";
        label.append(input);
        byId("lookup-fields").append(label);
      }
    };
    select.disabled = false;
    byId("lookup-submit").disabled = false;
    select.onchange();
  } catch (error) { put("lookup-message", error.message); }
}

function previewLookup(result) {
  const data = result.payload;
  const rows = Array.isArray(data) ? data :
    [data.Dataset, data.results, data.items, data.notifications, data.data].find(Array.isArray);
  put("lookup-json", JSON.stringify(result, null, 2));
  const info = [result.id ? "دفعة " + result.id : "استعلام مؤقت", result.finished || result.retrieved,
    result.parameters.endpoint];
  if (rows) info.push("المعروض " + Math.min(50, rows.length) + " من " + rows.length + " في الاستجابة");
  put("lookup-message", info.join(" · "));
  const box = byId("lookup-table");
  if (!rows || !rows.length || !rows.every(row => row && typeof row === "object")) {
    box.append(element("pre", JSON.stringify(rows ?? data, null, 2)));
    return;
  }
  const table = element("table", "", "tbl");
  const columns = Object.keys(rows[0]).slice(0,12);
  const header = table.createTHead().insertRow();
  for (const key of columns) header.append(element("th", key));
  const body = table.createTBody();
  for (const row of rows.slice(0,50)) {
    const tr = body.insertRow();
    for (const key of columns) {
      const v = row[key] ?? "—";
      tr.insertCell().textContent = typeof v === "object" ? JSON.stringify(v) : v;
    }
  }
  box.append(table);
}

let loadingQuery = false;
async function requestLookup(path, body) {
  if (loadingQuery) return;
  loadingQuery = true;
  byId("lookup-submit").disabled = byId("operation").disabled = true;
  put("lookup-message", "جارٍ الجلب");
  put("lookup-json", "");
  byId("lookup-table").replaceChildren();
  try {
    previewLookup(await api(path, body));
    byId("lookup-message").scrollIntoView({block:"center"});
  } catch (error) { put("lookup-message", error.message); }
  finally {
    if (body.archive) await loadSources();
    loadingQuery = false;
    byId("lookup-submit").disabled = byId("operation").disabled = false;
  }
}

byId("lookup-form").onsubmit = event => {
  event.preventDefault();
  const params = Object.fromEntries(new FormData(event.target));
  requestLookup("wto/lookup", {path:value("operation"), params,
    archive:!byId("archive-query").disabled && byId("archive-query").checked});
};

async function loadExports() {
  const panel = byId("exports-panel");
  const values = byId("export-values");
  panel.hidden = true;
  try {
    const data = await api("saudi-exports");
    if (!data.rows.length) return;
    values.replaceChildren();
    function metric(label, amount) {
      const box = element("div", "", "metric");
      box.append(element("div", label, "metric-label"), element("bdi", amount, "metric-value"));
      values.append(box);
    }
    for (const row of data.rows) metric(row.year, (Number(row.amount)/1000).toFixed(3));
    if (data.growth !== null) metric("التغير السنوي", data.growth.toFixed(2) + "%");
    put("export-source", data.rows.map(r =>
      r.year + " · دفعة " + r.run + " · " + new Date(r.finished).toLocaleDateString("ar") +
      (r.flag ? " · " + r.flag : "")).join(" | "));
    panel.hidden = false;
  } catch { panel.hidden = true; }
}

byId("market-summary").onclick = () => showPage("opportunities");
api("markets").then(showMarkets).catch(() => put("market-status", "تعذّر تحميل بيانات الأسواق"));

api("bilateral").then(showBilateral).catch(() => {
  const panel = byId("bilateral");
  panel.hidden = false;
  panel.textContent = "تعذّر تحميل بيانات UN Comtrade.";
});
