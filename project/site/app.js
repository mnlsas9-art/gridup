/* GridUp — static app. Reads data/*.json produced by the data agent. No build step. */
"use strict";

const DATA = "data/";
const state = { meta: null, nation: null, states: {}, tracts: {}, adoption: {} };
const $ = (id) => document.getElementById(id);

/* ---------- formatting ---------- */
const fmt = {
  usd(v, d = 0) {
    if (v == null || isNaN(v)) return "—";
    const a = Math.abs(v);
    if (a >= 1e9) return "$" + (v / 1e9).toFixed(a >= 1e10 ? 0 : 1) + "B";
    if (a >= 1e6) return "$" + (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
    if (a >= 1e4) return "$" + Math.round(v / 1e3) + "K";
    return "$" + v.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
  },
  num(v) { return v == null || isNaN(v) ? "—" : Math.round(v).toLocaleString("en-US"); },
  pct(v, d = 0) { return v == null || isNaN(v) ? "—" : (v * 100).toFixed(d) + "%"; },
  signedPct(v) { return v == null ? "—" : (v >= 0 ? "+" : "") + Math.round(v * 100) + "%"; },
  cents(v) { return v == null ? "—" : v.toFixed(1) + "¢"; },
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const latest = (series) => { if (!series) return null; const ys = Object.keys(series).map(Number); if (!ys.length) return null; const y = Math.max(...ys); return { year: y, value: series[y] }; };
const first = (series) => { if (!series) return null; const ys = Object.keys(series).map(Number); if (!ys.length) return null; const y = Math.min(...ys); return { year: y, value: series[y] }; };

/* ---------- data loading ---------- */
async function getJSON(path) { const r = await fetch(DATA + path); if (!r.ok) throw new Error(path + " " + r.status); return r.json(); }
async function stateBlocks(st) { if (!state.states[st]) state.states[st] = await getJSON(`state-${st}.json`); return state.states[st]; }
async function tractBlocks(cty) { if (!state.tracts[cty]) state.tracts[cty] = await getJSON(`tracts/${cty}.json`).catch(() => ({})); return state.tracts[cty]; }
const placeById = (id) => state.meta.places.find((p) => p.id === id);

/* ---------- routing: #37/37183/37183050100 ---------- */
function route() {
  const [st, cty, tr] = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  return { st: st || null, cty: cty || null, tr: tr || null };
}
function go(st, cty, tr) { location.hash = [st, cty, tr].filter(Boolean).join("/"); }

/* ---------- pickers ---------- */
function fillPickers({ st, cty, tr }) {
  const states = state.meta.places.filter((p) => p.level === "state").sort((a, b) => a.name.localeCompare(b.name));
  const ps = $("pick-state");
  ps.innerHTML = `<option value="">United States</option>` + states.map((s) => `<option value="${s.id}"${s.id === st ? " selected" : ""}>${esc(s.name)}</option>`).join("");
  const pc = $("pick-county");
  const stAbbr = st && placeById(st)?.abbr;
  const detail = stAbbr && state.meta.detail_states.includes(stAbbr);
  if (detail) {
    const counties = state.meta.places.filter((p) => p.level === "county" && p.parent === st).sort((a, b) => a.name.localeCompare(b.name));
    pc.innerHTML = `<option value="">Whole state</option>` + counties.map((c) => `<option value="${c.id}"${c.id === cty ? " selected" : ""}>${esc(c.name)}</option>`).join("");
    pc.disabled = false;
  } else {
    pc.innerHTML = `<option>${st ? "County detail coming" : "Choose a state"}</option>`;
    pc.disabled = true;
  }
  const pt = $("pick-tract");
  if (cty && state.tracts[cty] && Object.keys(state.tracts[cty]).length) {
    const ts = Object.entries(state.tracts[cty]).sort((a, b) => a[0].localeCompare(b[0]));
    pt.innerHTML = `<option value="">Whole county</option>` + ts.map(([id, b]) => `<option value="${id}"${id === tr ? " selected" : ""}>${esc(b.name)}</option>`).join("");
    pt.disabled = false;
  } else {
    pt.innerHTML = `<option>${cty ? "No areas" : "Choose a county"}</option>`;
    pt.disabled = true;
  }
}
$("pick-state").addEventListener("change", (e) => go(e.target.value));
$("pick-county").addEventListener("change", (e) => go(route().st, e.target.value));
$("pick-tract").addEventListener("change", (e) => { const r = route(); go(r.st, r.cty, e.target.value); });

/* ---------- main render ---------- */
async function render() {
  const r = route();
  let level = "nation", place = { id: "US", name: "the United States" }, block = state.nation.US, priceBlock = block, parentNames = [];
  try {
    if (r.st) {
      const sp = placeById(r.st); level = "state"; place = sp; block = state.nation[r.st]; priceBlock = block;
      if (r.cty) {
        const blocks = await stateBlocks(r.st);
        if (blocks[r.cty]) { level = "county"; place = placeById(r.cty); block = blocks[r.cty]; priceBlock = block; parentNames = [sp]; }
        if (block && level === "county") await tractBlocks(r.cty);
        if (r.tr && state.tracts[r.cty]?.[r.tr]) {
          level = "tract"; block = state.tracts[r.cty][r.tr]; place = { id: r.tr, name: block.name };
          parentNames = [sp, placeById(r.cty)];
        }
      }
    }
  } catch (e) { console.error(e); }
  fillPickers(r);
  renderHero(level, place, block, priceBlock, parentNames, r);
  renderProblem(priceBlock, block, level);
  renderPressures(r.st);
  renderHere(block, level);
  renderOptions(place, block, priceBlock, level);
  renderCompare(r.st);
  document.title = `GridUp — ${level === "nation" ? "United States" : place.name}`;
}

function inheritedNote(priceBlock, level) {
  if (level === "county" || level === "tract") {
    return priceBlock.origin?.res_price === "inherited" ? " (state average for now)" : "";
  }
  return "";
}

function renderHero(level, place, block, priceBlock, parents, r) {
  const s = priceBlock.series;
  const bill = latest(s.avg_monthly_bill), p0 = first(s.res_price), p1 = latest(s.res_price);
  const cpi = state.nation.US.series.cpi_u;
  const priceChg = p0 && p1 ? p1.value / p0.value - 1 : null;
  const cpiChg = cpi && p0 && p1 && cpi[p0.year] && cpi[p1.year] ? cpi[p1.year] / cpi[p0.year] - 1 : null;
  const where = level === "nation" ? "Across the United States" :
    level === "tract" ? `In ${place.name}, ${parents[1].name}` :
    level === "county" ? `In ${place.name}, ${parents[0].name}` : `In ${place.name}`;
  $("crumbs").innerHTML = [
    `<button data-go="">United States</button>`,
    ...(r.st ? [`<button data-go="${r.st}">${esc(placeById(r.st)?.name)}</button>`] : []),
    ...(r.cty && level !== "state" ? [`<button data-go="${r.st}/${r.cty}">${esc(placeById(r.cty)?.name)}</button>`] : []),
  ].join(" / ");
  $("crumbs").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { location.hash = b.dataset.go; }));
  $("headline").innerHTML = bill
    ? `${esc(where)}, the average home pays <span class="num">${fmt.usd(bill.value)} a month</span> for electricity${inheritedNote(priceBlock, level)}.`
    : `${esc(where)}: electricity data is not available yet.`;
  const proj = priceBlock.projection;
  $("lede").textContent = priceChg != null
    ? `The price per kWh is ${priceChg >= 0 ? "up" : "down"} ${Math.abs(Math.round(priceChg * 100))}% since ${p0.year}, against ${Math.round(cpiChg * 100)}% general inflation.` +
      (proj ? ` On past trends alone it reaches about ${fmt.cents(proj.central)} by ${proj.to_year} (range ${fmt.cents(proj.low)}–${fmt.cents(proj.high)}), from ${fmt.cents(p1.value)} today.` : "") +
      ` That trend does not yet include ${pressureSummary(r.st)}, which push prices further.`
    : "";
}

const PTYPE = {
  data_center_demand: "Data-center demand", utility_spending: "Grid spending", grid_delay: "Grid delays",
  capacity_price: "Capacity prices", rate_case: "Approved rate changes",
};
function pressuresFor(st) {
  const abbr = st ? placeById(st)?.abbr : null;
  const all = state.meta.pressures || [];
  return [...all.filter((p) => abbr && p.scope.includes(abbr)), ...all.filter((p) => p.scope.includes("US"))];
}
function pressureSummary(st) {
  const abbr = st ? placeById(st)?.abbr : null;
  const local = (state.meta.pressures || []).some((p) => abbr && p.scope.includes(abbr) && p.type === "data_center_demand");
  return local ? `the surge in data-center demand here and the years-long delays in connecting new supply to the grid`
               : `rising data-center demand nationally and the years-long delays in connecting new supply to the grid`;
}
function renderPressures(st) {
  const abbr = st ? placeById(st)?.abbr : null;
  const name = st ? placeById(st)?.name : null;
  $("pressure-list").innerHTML = pressuresFor(st).map((p) => {
    const where = p.scope.includes("US") ? "United States" : (p.scope.length > 1 ? `PJM grid region (incl. ${esc(name)})` : esc(name));
    return `<li><div class="ptype">${PTYPE[p.type] || esc(p.type)}<span class="pwhere">${where}</span></div>
      <div><p>${esc(p.statement)}</p><span class="psrc">Source: <a href="${esc(p.url)}" rel="noopener" target="_blank">${esc(p.source_name)}</a>, ${esc(p.as_of)}</span></div></li>`;
  }).join("");
}

function renderProblem(priceBlock, block, level) {
  const s = priceBlock.series, cpi = state.nation.US.series.cpi_u;
  const price = s.res_price || {};
  const base = first(price);
  const series = [];
  if (base) {
    series.push({ name: "Electricity price", color: "var(--series-1)", pts: Object.entries(price).map(([y, v]) => [+y, (v / base.value) * 100]), raw: price, unit: "¢/kWh" });
    if (cpi?.[base.year]) series.push({ name: "General inflation (CPI)", color: "var(--series-2)", pts: Object.entries(cpi).filter(([y]) => +y >= base.year).map(([y, v]) => [+y, (v / cpi[base.year]) * 100]), raw: cpi, unit: "index" });
  }
  const proj = priceBlock.projection;
  let band = null;
  if (proj && base) {
    const k = 100 / base.value, by = proj.base_year, last = price[by];
    const pts = []; for (let y = by; y <= proj.to_year; y++) {
      const n = y - by;
      pts.push([y, last * Math.pow(1 + proj.low_rate, n) * k, last * Math.pow(1 + proj.cagr, n) * k, last * Math.pow(1 + proj.high_rate, n) * k]);
    }
    band = pts;
  }
  $("legend-price").innerHTML = series.map((sr) => `<span><i style="background:${sr.color}"></i>${sr.name}</span>`).join("") + (band ? `<span><i class="dash"></i>Past trend carried forward (with range)</span>` : "");
  lineChart($("chart-price"), series, band, base);
  $("chart-price").setAttribute("aria-label", `Electricity price indexed to ${base?.year ?? ""} compared with inflation`);
  $("price-note").textContent = (level === "county" || level === "tract") && priceBlock.origin?.res_price === "inherited"
    ? "County prices currently use the state average. The next release blends the utilities that serve each county (EIA-861)." : "";

  const bill = latest(s.avg_monthly_bill), p1 = latest(price);
  const share = latest(block.series.bill_income_share) || latest(s.bill_income_share);
  const inc = latest(block.series.median_hh_income);
  const shareCalc = share?.value ?? (bill && inc ? (bill.value * 12) / inc.value : null);
  $("problem-figures").innerHTML = [
    ["Average monthly bill", bill ? `${fmt.usd(bill.value)}<small>${bill.year}</small>` : "—"],
    ["Price per kWh", p1 ? `${fmt.cents(p1.value)}<small>${p1.year}</small>` : "—"],
    ["Bill as share of median income", shareCalc != null ? fmt.pct(shareCalc, 1) : "—"],
    ["2030 on past trend alone", proj ? `${fmt.cents(proj.central)}<small>${fmt.cents(proj.low)}–${fmt.cents(proj.high)}</small>` : "—"],
  ].map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
}

function renderHere(block, level) {
  const s = block.series, L = (k) => latest(s[k]);
  $("here-figures").innerHTML = [
    ["Households", fmt.num(L("households")?.value)],
    ["Median household income", fmt.usd(L("median_hh_income")?.value)],
    ["Homes owner-occupied", fmt.pct(L("owner_share")?.value)],
    ["Homes heated mainly by electricity", fmt.pct(L("heat_electric_share")?.value)],
    ["Homes heated mainly by utility gas", fmt.pct(L("heat_gas_share")?.value)],
  ].map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
}

/* ---------- options ---------- */
const STATUS = {
  works_today: { label: "Works today", color: "var(--good)", icon: '<circle cx="7" cy="7" r="6"/><path d="M4 7.2l2 2 4-4.4" stroke="#fff" stroke-width="1.8" fill="none"/>', blurb: "Pays its way on current costs in most places." },
  works_some_places: { label: "Works in some places", color: "var(--warning)", icon: '<path d="M7 1a6 6 0 1 0 0 12z"/><circle cx="7" cy="7" r="5.2" fill="none" stroke-width="1.6"/>', blurb: "Depends on local prices, programs or utility needs." },
  not_yet_economic: { label: "Not economic today — could work locally", color: "var(--serious)", icon: '<path d="M7 1l6 11H1z"/>', blurb: "Does not pay back on average costs; a local condition can change that." },
  local_study: { label: "Needs local study", color: "var(--neutral)", icon: '<rect x="1.5" y="1.5" width="11" height="11" rx="2"/>', blurb: "Depends on data only the utility or plant owner has." },
  watch: { label: "Watch", color: "var(--neutral)", icon: '<circle cx="7" cy="7" r="5.2" fill="none" stroke-width="1.8"/>', blurb: "No real cost data yet." },
};
const statusTag = (k) => { const s = STATUS[k]; return `<span class="status" style="color:${s.color}"><svg viewBox="0 0 14 14" fill="currentColor" stroke="currentColor" aria-hidden="true">${s.icon}</svg><span style="color:var(--ink)">${s.label}</span></span>`; };
const TIER = { mature: "Mature", in_process: "In process", future: "Future" };
const channelName = (id) => state.meta.channels.find((c) => c.id === id)?.name || id;

function evaluate(o, households, annualBill, adoption) {
  if (!households) return null;
  const part = households * adoption;
  const projects = o.households_per_project ? part / o.households_per_project : null;
  let invest = null;
  if (o.capex_per_household_usd != null) invest = part * o.capex_per_household_usd;
  else if (o.capex_per_project_usd != null && projects != null) invest = projects * o.capex_per_project_usd;
  let perHH = null;
  if (o.savings_pct_of_bill != null && annualBill) perHH = o.savings_pct_of_bill * annualBill;
  else if (o.savings_per_household_usd_yr != null) perHH = o.savings_per_household_usd_yr;
  const savings = perHH != null ? part * perHH : null;
  const jobs = invest && o.jobs_build_per_musd ? (invest / 1e6) * o.jobs_build_per_musd : null;
  return { part, projects, invest, perHH, savings, jobs };
}

function renderOptions(place, block, priceBlock, level) {
  const opts = state.meta.options;
  const households = latest(block.series.households)?.value;
  const bill = latest(priceBlock.series.avg_monthly_bill)?.value;
  const annualBill = bill ? bill * 12 : null;
  const computed = opts.filter((o) => ["validated", "published"].includes(o.validation));
  const box = $("options-computed");
  box.innerHTML = computed.map((o) => {
    const a = state.adoption[o.id] ?? o.default_adoption ?? 0.05;
    return `<article class="opt-main" data-id="${o.id}">
      <header><h3>${esc(o.name)}</h3>${statusTag(o.economic_status)}</header>
      <dl class="opt-nums" data-nums></dl>
      <div class="slider"><label for="ad-${o.id}">Share of households taking part</label>
        <input type="range" id="ad-${o.id}" min="1" max="50" step="1" value="${Math.round(a * 100)}">
        <output for="ad-${o.id}">${Math.round(a * 100)}%</output></div>
      <p class="formula" data-formula></p>
      <p><strong>Works best where</strong> ${esc(o.works_locally_if)}.</p>
      <div class="chips">${o.channels.map((c) => `<span class="chip">${esc(channelName(c))}</span>`).join("")}</div>
      <details><summary>Precedent and sources</summary><p>${esc(o.precedent)}. ${esc(o.reference_figures)}.</p><p>${esc(o.sources)}</p></details>
    </article>`;
  }).join("") || `<p class="note">No option has county figures yet.</p>`;

  const update = (el, o) => {
    const a = (state.adoption[o.id] ?? o.default_adoption ?? 0.05);
    const r = evaluate(o, households, annualBill, a);
    const nums = el.querySelector("[data-nums]");
    if (!r) { nums.innerHTML = `<div><dt>Figures</dt><dd class="muted">Household data not available here</dd></div>`; return; }
    nums.innerHTML = [
      ["Households taking part", fmt.num(r.part)],
      [o.households_per_project ? `Projects (${o.households_per_project} homes each)` : "Investment per household", o.households_per_project ? fmt.num(r.projects) : fmt.usd(o.capex_per_household_usd)],
      ["Investment", fmt.usd(r.invest)],
      ["Household savings a year", r.savings != null ? fmt.usd(r.savings) : `<span class="muted">Not yet sourced</span>`],
      ["Build job-years", fmt.num(r.jobs)],
    ].map(([k, v]) => `<div><dt>${k}</dt><dd${String(v).includes("muted") ? ' class="muted"' : ""}>${v}</dd></div>`).join("");
    const perHH = r.perHH != null ? `Saving ${fmt.usd(r.perHH)} per household a year` : "The household saving is not yet sourced for this option";
    el.querySelector("[data-formula]").textContent =
      `${fmt.num(households)} households × ${Math.round(a * 100)}% = ${fmt.num(r.part)} taking part. ${perHH}` +
      (o.savings_pct_of_bill != null ? ` (${fmt.pct(o.savings_pct_of_bill)} of the average bill; investors are repaid from the project's full revenue, so payback is not shown here).` : ".");
  };
  box.querySelectorAll(".opt-main").forEach((el) => {
    const o = computed.find((x) => x.id === el.dataset.id);
    update(el, o);
    const input = el.querySelector("input"), out = el.querySelector("output");
    input.addEventListener("input", () => { state.adoption[o.id] = input.value / 100; out.textContent = input.value + "%"; update(el, o); });
  });

  const others = opts.filter((o) => !computed.includes(o));
  $("options-other").innerHTML = Object.keys(STATUS).map((k) => {
    const list = others.filter((o) => o.economic_status === k);
    if (!list.length) return "";
    return `<section class="status-group"><h3>${statusTag(k)}</h3><p>${STATUS[k].blurb}</p>${list.map((o) => `
      <div class="opt-row">
        <div><h4>${esc(o.name)}</h4><span class="tier">${TIER[o.tier]} · validation: ${esc(o.validation)}</span></div>
        <div>
          <p><strong>Where it works:</strong> ${esc(o.precedent)}.</p>
          <p>${esc(o.reference_figures)}.</p>
          <p class="if"><strong>Works here if</strong> ${esc(o.works_locally_if)}.</p>
          <div class="chips">${o.channels.map((c) => `<span class="chip">${esc(channelName(c))}</span>`).join("")}</div>
          <details><summary>Sources</summary><p>${esc(o.sources)}</p></details>
        </div>
      </div>`).join("")}</section>`;
  }).join("");
}

function renderChannels() {
  const rows = state.meta.channels;
  $("channel-table").innerHTML = `<thead><tr><th scope="col">Route</th><th scope="col">Who puts in the money</th><th scope="col">How it is repaid</th><th scope="col">Utility's role</th><th scope="col">Government needed</th><th scope="col">Watch out for</th></tr></thead><tbody>` +
    rows.map((c) => `<tr><th scope="row">${esc(c.name)}</th><td>${esc(c.who_funds)}</td><td>${esc(c.how_repaid)}</td><td>${esc(c.utility_role)}</td><td>${esc(c.needs_government)}</td><td>${esc(c.caution)}</td></tr>`).join("") + `</tbody>`;
}

/* ---------- charts (plain SVG) ---------- */
const NS = "http://www.w3.org/2000/svg";
const tip = $("tooltip");
function showTip(html, x, y) { tip.innerHTML = html; tip.hidden = false; const w = tip.offsetWidth; tip.style.left = Math.min(x + 14, innerWidth - w - 8) + "px"; tip.style.top = y + 14 + "px"; }
function hideTip() { tip.hidden = true; }

function lineChart(el, series, band, base) {
  el.innerHTML = "";
  if (!series.length) { el.innerHTML = `<p class="note">No price data for this place.</p>`; return; }
  const W = Math.max(320, Math.min(1040, el.clientWidth || 960)), H = W < 600 ? 260 : 340, m = { l: 40, r: 16, t: 12, b: 30 };
  const xs = series.flatMap((s) => s.pts.map((p) => p[0])).concat(band ? band.map((b) => b[0]) : []);
  const ys = series.flatMap((s) => s.pts.map((p) => p[1])).concat(band ? band.flatMap((b) => [b[1], b[3]]) : []);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const y0 = Math.min(80, Math.floor(Math.min(...ys) / 20) * 20), y1 = Math.ceil(Math.max(...ys) / 20) * 20;
  const X = (x) => m.l + ((x - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = (y) => H - m.b - ((y - y0) / (y1 - y0)) * (H - m.t - m.b);
  let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="${NS}">`;
  for (let y = y0; y <= y1; y += 20) svg += `<line class="gridline" x1="${m.l}" x2="${W - m.r}" y1="${Y(y)}" y2="${Y(y)}"/><text class="label" x="${m.l - 8}" y="${Y(y) + 4}" text-anchor="end">${y}</text>`;
  for (let x = Math.ceil(x0 / 5) * 5; x <= x1; x += (W < 600 ? 10 : 5)) svg += `<text class="label" x="${X(x)}" y="${H - 8}" text-anchor="middle">${x}</text>`;
  svg += `<line class="baseline" x1="${m.l}" x2="${W - m.r}" y1="${Y(100)}" y2="${Y(100)}"/>`;
  if (band) {
    const top = band.map((b) => `${X(b[0])},${Y(b[3])}`).join(" "), bot = band.slice().reverse().map((b) => `${X(b[0])},${Y(b[1])}`).join(" ");
    svg += `<polygon points="${top} ${bot}" fill="var(--series-1)" opacity="0.12"/>`;
    svg += `<polyline points="${band.map((b) => `${X(b[0])},${Y(b[2])}`).join(" ")}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-dasharray="6 5"/>`;
  }
  for (const s of series) {
    svg += `<polyline points="${s.pts.map((p) => `${X(p[0])},${Y(p[1])}`).join(" ")}" fill="none" stroke="${s.color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>`;
    const lp = s.pts[s.pts.length - 1];
    svg += `<circle cx="${X(lp[0])}" cy="${Y(lp[1])}" r="4" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`;
  }
  svg += `<line id="xhair" x1="0" x2="0" y1="${m.t}" y2="${H - m.b}" stroke="var(--ink-2)" stroke-width="1" visibility="hidden"/>`;
  svg += `<rect x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent" id="hit"/></svg>`;
  el.innerHTML = svg;
  const svgEl = el.querySelector("svg"), hit = el.querySelector("#hit"), xh = el.querySelector("#xhair");
  hit.addEventListener("mousemove", (e) => {
    const pt = svgEl.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svgEl.getScreenCTM().inverse());
    const yr = Math.round(x0 + ((p.x - m.l) / (W - m.l - m.r)) * (x1 - x0));
    xh.setAttribute("x1", X(yr)); xh.setAttribute("x2", X(yr)); xh.setAttribute("visibility", "visible");
    let html = `<strong>${yr}</strong>`;
    for (const s of series) { const v = s.raw[yr]; if (v != null) html += `<br>${s.name}: ${s.unit === "¢/kWh" ? fmt.cents(v) : v.toFixed(1)} (index ${s.pts.find((q) => q[0] === yr)?.[1].toFixed(0)})`; }
    const b = band?.find((q) => q[0] === yr);
    if (b && yr > band[0][0]) html += `<br>Past trend carried forward: ${fmt.cents((b[2] * base.value) / 100)} (range ${fmt.cents((b[1] * base.value) / 100)}–${fmt.cents((b[3] * base.value) / 100)})`;
    showTip(html, e.clientX, e.clientY);
  });
  hit.addEventListener("mouseleave", () => { xh.setAttribute("visibility", "hidden"); hideTip(); });
}

function renderCompare(selected) {
  const el = $("chart-states");
  const rows = state.meta.places.filter((p) => p.level === "state").map((p) => {
    const s = state.nation[p.id]?.series.res_price; const a = first(s), b = latest(s);
    return a && b ? { id: p.id, name: p.name, abbr: p.abbr, chg: b.value / a.value - 1, from: a, to: b } : null;
  }).filter(Boolean).sort((a, b) => b.chg - a.chg);
  const us = state.nation.US.series.res_price, usChg = latest(us).value / first(us).value - 1;
  const rowH = 18, W = Math.max(320, Math.min(1040, el.clientWidth || 960)), m = { l: W < 600 ? 112 : 130, r: 48, t: 8, b: 24 }, H = m.t + m.b + rows.length * rowH;
  const max = Math.max(...rows.map((r) => r.chg)), min = Math.min(0, ...rows.map((r) => r.chg));
  const X = (v) => m.l + ((v - min) / (max - min)) * (W - m.l - m.r);
  let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="${NS}">`;
  for (let t = 0; t <= max; t += 0.25) svg += `<line class="gridline" x1="${X(t)}" x2="${X(t)}" y1="${m.t}" y2="${H - m.b}"/><text class="label" x="${X(t)}" y="${H - 6}" text-anchor="middle">${Math.round(t * 100)}%</text>`;
  svg += `<line x1="${X(usChg)}" x2="${X(usChg)}" y1="${m.t}" y2="${H - m.b}" stroke="var(--ink)" stroke-dasharray="3 3"/><text class="label" x="${X(usChg) + 4}" y="${m.t + 10}">US ${Math.round(usChg * 100)}%</text>`;
  rows.forEach((r, i) => {
    const y = m.t + i * rowH, on = r.id === selected;
    svg += `<text class="label" x="${m.l - 8}" y="${y + 13}" text-anchor="end"${on ? ' style="fill:var(--ink);font-weight:700"' : ""}>${esc(r.name)}</text>`;
    svg += `<rect class="bar${on ? " on" : ""}" x="${X(Math.min(0, r.chg))}" y="${y + 3}" width="${Math.max(2, Math.abs(X(r.chg) - X(0)))}" height="${rowH - 6}" rx="2"/>`;
    if (on) svg += `<text class="label" x="${X(r.chg) + 6}" y="${y + 13}" style="fill:var(--ink);font-weight:700">${fmt.signedPct(r.chg)}</text>`;
    svg += `<rect class="bar-hit" data-i="${i}" x="0" y="${y}" width="${W}" height="${rowH}"/>`;
  });
  svg += `</svg>`;
  el.innerHTML = svg;
  el.setAttribute("aria-label", "States ranked by change in residential electricity price since 2010");
  el.querySelectorAll(".bar-hit").forEach((h) => {
    const r = rows[h.dataset.i];
    h.addEventListener("mousemove", (e) => showTip(`<strong>${esc(r.name)}</strong><br>${fmt.cents(r.from.value)} (${r.from.year}) → ${fmt.cents(r.to.value)} (${r.to.year})<br>${fmt.signedPct(r.chg)}`, e.clientX, e.clientY));
    h.addEventListener("mouseleave", hideTip);
    h.addEventListener("click", () => go(r.id));
  });
}

/* ---------- start ---------- */
(async function init() {
  try {
    [state.meta, state.nation] = await Promise.all([getJSON("meta.json"), getJSON("nation.json")]);
  } catch (e) {
    $("headline").textContent = "The data files could not be loaded. Check that the site's data folder is published.";
    return;
  }
  $("about").textContent = state.meta.about;
  $("version").textContent = `Version ${state.meta.version}. Data refreshed monthly from public sources.`;
  renderChannels();
  window.addEventListener("hashchange", render);
  let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(render, 200); });
  render();
})();
