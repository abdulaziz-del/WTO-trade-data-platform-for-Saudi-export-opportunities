"use strict";
function showMarkets(data) {
  const el = id => document.getElementById(id);
  const fmt = n => Number(n).toLocaleString("en-US", {maximumFractionDigits: 2});
  const count = data.rows.filter(row => row.signal).length;
  const message = el("market-status");
  if (!data.rows.length) {
    message.textContent = "لا تتوفر دفعة مكتملة للمقارنة بعد.";
    return;
  }
  const year = data.year;
  message.textContent = (data.stale ? "تحتاج البيانات إلى تحديث. أُوقفت الترشيحات. " : "") +
    year + " مقابل " + (year-1) + " · " + count + " إشارة بحثية من " + data.rows.length +
    " مقارنة · مليون دولار أمريكي · دفعة " + data.run + " · " + new Date(data.retrieved).toLocaleDateString("ar");
  const summary = el("market-summary");
  if (summary) {
    summary.hidden = false;
    summary.textContent = "استكشاف الأسواق · " + count + " إشارة أولية في " + year;
  }
  const country = el("market-country"), product = el("market-product"), mode = el("market-mode");
  for (const [select, key, name] of [[country,"market","country"],[product,"product","label"]]) {
    const choices = new Map(data.rows.map(r => [r[key], r[name]]));
    for (const [code, label] of choices) select.add(new Option(label,code));
  }
  if (!count) mode.value = "all";
  data.source.forEach((url, i) => {
    const a = document.createElement("a");
    a.textContent = i ? "الصادرات · ITS_MTV_AX" : "الواردات · ITS_MTV_AM";
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    el("market-links").append(a, " ");
  });
  function selectRow(r) {
    const detail = el("market-detail");
    const peers = r.peers.map(x => x.name + " " + fmt(x.exports) + (x.flag ? " (" + x.flag + ")" : ""));
    detail.textContent = [
      r.country + " · " + r.label + " · " + r.product,
      "واردات السوق من العالم — " + fmt(r.previous) + " ← " + fmt(r.imports) + " مليون دولار",
      "صادرات السعودية من المجموعة ÷ إجمالي صادراتها — " + fmt(r.saudi) + " ÷ " + fmt(r.saudi_total),
      "صادرات العالم من المجموعة ÷ إجمالي صادراته — " + fmt(r.world) + " ÷ " + fmt(r.world_total),
      "الميزة النسبية الظاهرة للسعودية = حصة المجموعة محليًا ÷ حصتها عالميًا = " + r.rca,
      "أكبر المصدّرين إلى العالم ضمن عينة الأسواق للمقارنة فقط — " + peers.join("، "),
      "الخطوة التالية — تحقق من رمز HS ذي الست خانات، ومورّدي السوق، والتعريفة والمنشأ، والحظر والعقوبات والشهادات وتكلفة الشحن."
    ].join("\n");
  }
  function render() {
    const rows = data.rows.filter(r => (!country.value || r.market === country.value) &&
      (!product.value || r.product === product.value) && (mode.value === "all" || r.signal));
    rows.sort((a,b) => (b[el("market-sort").value] ?? -Infinity) - (a[el("market-sort").value] ?? -Infinity));
    el("market-count").textContent = "المقارنات المعروضة · " + rows.length;
    const body = el("market-results");
    body.replaceChildren();
    el("market-detail").textContent = rows.length ? "" : "لا توجد نتائج بهذه المرشحات. جرّب عرض جميع المقارنات.";
    for (const r of rows) {
      const tr = body.insertRow();
      const btn = document.createElement("button");
      btn.className = "btn btn-secondary";
      btn.textContent = r.country + " · " + r.label;
      btn.onclick = () => {
        selectRow(r);
        el("market-detail").scrollIntoView({block:"nearest"});
      };
      tr.insertCell().append(btn);
      const status = r.flags.length ? "علامة المصدر · " + r.flags.join(", ") :
        data.stale ? "قديمة" : r.signal ? "للبحث" : r.growth === null ? "نمو غير محسوب" : "خارج الترشيح";
      for (const value of [fmt(r.imports),r.growth === null ? "—" : r.growth + "%",r.rca,status]) {
        const td = tr.insertCell();
        td.textContent = value;
        td.dir = "auto";
      }
    }
    if (rows.length) selectRow(rows[0]);
  }
  for (const input of [country,product,mode,el("market-sort")]) input.onchange = render;
  el("market-controls").hidden = false;
  render();
}
