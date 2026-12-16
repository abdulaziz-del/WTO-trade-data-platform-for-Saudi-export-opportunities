"use strict";
const node = id => document.getElementById(id);

function annual(data) {
  const figures = data.rows.map(r => [r.year, (Number(r.amount)/1000).toFixed(3)]);
  if (data.growth !== null) figures.push(["التغير السنوي",data.growth.toFixed(2)+"%"]);
  for (const [label, value] of figures) {
    const box = document.createElement("div");
    box.className = "metric";
    const title = document.createElement("div");
    title.className = "metric-label";
    title.textContent = label;
    const amount = document.createElement("bdi");
    amount.className = "metric-value";
    amount.textContent = value;
    box.append(title, amount);
    node("annual").append(box);
  }
}

function duties(data) {
  const years = node("year");
  const header = node("columns").insertRow();
  for (const name of ["المنتج", "HS", ...Object.values(data.markets)]) {
    const th = document.createElement("th");
    th.textContent = name;
    header.append(th);
  }
  for (const y of data.years.slice().reverse()) years.add(new Option(y,y));
  years.onchange = () => {
    node("rates").replaceChildren();
    const rows = data.tariffs.filter(r => String(r.Year) === years.value);
    for (const [code, label] of Object.entries(data.products)) {
      const tr = node("rates").insertRow();
      tr.insertCell().textContent = label;
      tr.insertCell().textContent = code;
      for (const market of Object.keys(data.markets)) {
        const r = rows.find(row => row.ReportingEconomyCode === market && row.ProductOrSectorCode === code);
        const flag = r?.ValueFlag || r?.ValueFlagCode;
        tr.insertCell().textContent = !r ? "—" : (r.Value === null ? "غير متاح" : r.Value + "%") +
          (flag ? " · " + flag : "");
      }
    }
  };
  years.onchange();
}

async function loadPublic() {
  try {
    const response = await fetch("./static/public.json", {cache:"no-cache"});
    if (!response.ok) throw Error("Snapshot unavailable");
    const data = await response.json();
    annual(data["saudi-exports"]);
    showBilateral(data.bilateral);
    showMarkets(data.markets);
    duties(data.tariffs);
    node("loading").hidden = true;
    const target = node(location.hash.slice(1));
    if (target) target.scrollIntoView();
  } catch {
    node("loading").textContent = "تعذّر تحميل البيانات. يرجى إعادة تحميل الصفحة.";
  }
}
loadPublic();
