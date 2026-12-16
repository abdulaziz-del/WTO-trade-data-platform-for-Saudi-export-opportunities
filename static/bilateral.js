"use strict";
function showBilateral(data) {
  if (!data.rows.length) return;
  const id = name => document.getElementById(name);
  const amount = n => n == null ? "—" : (n / 1e6).toLocaleString("en-US", {maximumSignificantDigits: 6});
  const percent = n => n == null ? "—" : n.toFixed(2) + "%";
  const product = id("un-product"), country = id("un-country");
  id("bilateral").hidden = false;
  id("un-summary").textContent = "UN Comtrade · HS 2022 · " + data.year + " مقارنة بعام " +
    (data.year - 1) + " · " + data.count + " سجلًا · " + new Date(data.retrieved).toLocaleDateString("ar") +
    (data.latest_failed ? " · تعذّر آخر تحديث" : "");
  for (const [code,label] of Object.entries(data.products).sort()) product.add(new Option(code + " · " + label,code));
  country.add(new Option("كل الأسواق",""));
  for (const [code,label] of Object.entries(data.markets)) country.add(new Option(label,code));
  function detail(row) {
    const previous = row.prior;
    id("un-link").hidden = !row.source;
    if (row.source) id("un-link").href = row.source;
    const competitors = row.competitors.map(c => c.name + " · " + amount(c.value) + " · " + percent(c.share));
    id("un-detail").textContent = [
      row.country + " · " + row.product + " · " + row.hs,
      "الحصة = واردات السوق من السعودية ÷ وارداته من العالم × 100",
      (data.year-1) + " · " + percent(previous?.share) + " ← " + data.year + " · " + percent(row.share),
      row.balanced ? "أكبر الشركاء الآخرين حسب قيمة الواردات" : "تعذّرت مطابقة مجموع الشركاء مع الإجمالي",
      ...competitors
    ].join("\n");
  }
  function draw() {
    const rows = data.rows.filter(r => r.hs === product.value && (!country.value || String(r.market) === country.value));
    const table = id("un-rows");
    table.replaceChildren();
    id("un-link").hidden = true;
    id("un-detail").textContent = "لا توجد بيانات لهذا الاختيار في الدفعة الحالية.";
    for (const r of rows) {
      const tr = table.insertRow();
      const button = document.createElement("button");
      button.className = "btn btn-secondary";
      button.textContent = r.country;
      button.onclick = () => detail(r);
      tr.insertCell().append(button);
      for (const item of [amount(r.total),percent(r.growth),amount(r.saudi),percent(r.share),r.change?.toFixed(2) ?? "—"]) {
        const cell = tr.insertCell();
        cell.dir = "ltr";
        cell.textContent = item;
      }
    }
    if (rows.length) detail(rows[0]);
  }
  product.onchange = country.onchange = draw;
  draw();
}
