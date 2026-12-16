/* FinSight AI dashboard — vanilla JS single-page app talking to the FastAPI backend. */
(() => {
  "use strict";

  // ------------------------------------------------------------------ helpers
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const LEVEL_COLOR = { Low: "#16A34A", Medium: "#EAB308", High: "#DC2626" };
  const LEVEL_TEXT = { Low: "Low risk", Medium: "Medium risk", High: "High risk" };
  const NAVY = "#123A63";
  const RAW = ["annual_revenue", "operating_expenses", "total_debt", "total_assets", "cash_flow", "net_profit"];
  const RAW_LABEL = {
    annual_revenue: "Annual revenue", operating_expenses: "Operating expenses", total_debt: "Total debt",
    total_assets: "Total assets", cash_flow: "Cash flow", net_profit: "Net profit / loss",
  };
  const state = { currency: localStorage.getItem("fs-currency") || "RWF", model: null, lastInputs: null, lastResult: null, history: [] };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = (v, d = 1) => (v == null || isNaN(v) ? "–" : `${(v * 100).toFixed(d)}%`);
  const num = (v, d = 2) => (v == null || isNaN(v) ? "–" : Number(v).toFixed(d));
  function money(v, compact = true) {
    if (v == null || isNaN(v)) return "–";
    const opts = { maximumFractionDigits: compact ? 1 : 0 };
    if (compact && Math.abs(v) >= 10000) opts.notation = "compact";
    return `${state.currency} ${new Intl.NumberFormat("en-US", opts).format(v)}`;
  }
  const fmtDate = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  };
  const initials = (name) => (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  const ICON = {
    Low: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>',
    Medium: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="7" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    High: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="7" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="12" y1="7" x2="12" y2="7"/></svg>',
  };
  const badge = (level, extra = "") => `<span class="badge ${level} ${extra}">${ICON[level]}${LEVEL_TEXT[level]}</span>`;

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    let body = null;
    try { body = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) {
      let msg = body?.detail ?? `Request failed (${res.status})`;
      if (Array.isArray(msg)) msg = msg.map((d) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ");
      throw new Error(msg);
    }
    return body;
  }

  function toast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.innerHTML = `${type === "error" ? ICON.alert : ICON.check}<span>${esc(msg)}</span>`;
    el.querySelector("svg").setAttribute("width", "18");
    $("#toasts").appendChild(el);
    setTimeout(() => { el.classList.add("hide"); setTimeout(() => el.remove(), 320); }, 3600);
  }

  const tip = $("#tooltip");
  function showTip(e, html) {
    tip.innerHTML = html;
    tip.classList.add("show");
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY - h - pad;
    if (x + w > window.innerWidth - 8) x = e.clientX - w - pad;
    if (y < 8) y = e.clientY + pad;
    tip.style.left = `${x}px`; tip.style.top = `${y}px`;
  }
  const hideTip = () => tip.classList.remove("show");
  function bindTips(root) {
    $$("[data-tip]", root).forEach((el) => {
      el.addEventListener("mousemove", (e) => showTip(e, el.dataset.tip));
      el.addEventListener("mouseleave", hideTip);
    });
  }

  function countUp(el, to, { decimals = 0, suffix = "", duration = 1100 } = {}) {
    if (to == null || isNaN(to)) { el.textContent = "–"; return; }
    const start = performance.now();
    const from = 0;
    const step = (now) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = (from + (to - from) * eased).toFixed(decimals) + suffix;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  const animateBars = (root) => requestAnimationFrame(() => requestAnimationFrame(() => {
    $$("[data-w]", root).forEach((el) => { el.style.width = el.dataset.w; });
  }));

  // ------------------------------------------------------------------ router
  const PAGES = {
    dashboard: ["Dashboard", "Overview of all business assessments", loadDashboard],
    assess: ["Risk Assessment", "Predict a business's financial distress risk", null],
    simulator: ["What-If Simulator", "Test scenarios before you act", initSimulator],
    batch: ["Batch Analysis", "Screen many businesses from a CSV file", null],
    history: ["Assessment History", "All saved assessments", loadHistory],
    model: ["Model Insights", "Performance and explainability of the AI model", loadModelPage],
  };
  function route() {
    const key = (location.hash || "#dashboard").slice(1);
    const page = PAGES[key] ? key : "dashboard";
    $$(".page").forEach((p) => p.classList.toggle("active", p.id === `page-${page}`));
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
    const [title, crumb, loader] = PAGES[page];
    $("#pageTitle").textContent = title;
    $("#pageCrumb").textContent = crumb;
    document.body.classList.remove("nav-open");
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (loader) loader();
  }
  window.addEventListener("hashchange", route);
  $("#menuBtn").addEventListener("click", () => document.body.classList.add("nav-open"));
  $("#overlay").addEventListener("click", () => document.body.classList.remove("nav-open"));

  // currency
  const curSel = $("#currency");
  curSel.value = state.currency;
  const paintCurrency = () => $$("[data-cur]").forEach((el) => { el.textContent = state.currency; });
  curSel.addEventListener("change", () => {
    state.currency = curSel.value;
    localStorage.setItem("fs-currency", state.currency);
    paintCurrency();
    route();
    if (state.lastResult && $("#resultArea .result-hero")) renderResult($("#resultArea"), state.lastResult, state.lastInputs, state.lastMeta);
  });
  paintCurrency();

  // ------------------------------------------------------------------ status
  async function checkHealth() {
    try {
      const h = await api("/api/health");
      $("#statusDot").className = `status-dot ${h.model_ready ? "ok" : "err"}`;
      $("#statusTxt").textContent = h.model_ready ? "AI model online" : "Model not trained";
      if (h.model_ready && !state.model) state.model = await api("/api/model");
    } catch {
      $("#statusDot").className = "status-dot err";
      $("#statusTxt").textContent = "Backend offline";
    }
  }

  // ================================================================== CHARTS
  function gaugeSVG(prob, level) {
    // Semicircle 0..100 % distress probability with Low/Medium/High zones.
    const t = state.model?.thresholds || { medium: 0.35, high: 0.65 };
    const cx = 120, cy = 120, r = 92, len = Math.PI * r;
    const arc = `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`;
    const seg = (from, to, color) =>
      `<path d="${arc}" fill="none" stroke="${color}" stroke-width="18" stroke-dasharray="${len * (to - from) - 2} ${len}" stroke-dashoffset="${-len * from}" opacity=".22"/>`;
    const angle = -90 + 180 * prob;
    return `
      <svg viewBox="0 0 240 150" role="img" aria-label="Distress probability ${pct(prob)} – ${LEVEL_TEXT[level]}">
        ${seg(0, t.medium, LEVEL_COLOR.Low)}${seg(t.medium, t.high, LEVEL_COLOR.Medium)}${seg(t.high, 1, LEVEL_COLOR.High)}
        <path class="gauge-arc" d="${arc}" fill="none" stroke="${LEVEL_COLOR[level]}" stroke-width="18" stroke-linecap="round"
              stroke-dasharray="${len}" stroke-dashoffset="${len}" data-offset="${len * (1 - prob)}"/>
        <g class="gauge-needle" style="transform: rotate(-90deg)" data-rot="${angle}">
          <line x1="${cx}" y1="${cy}" x2="${cx}" y2="${cy - r + 26}" stroke="${NAVY}" stroke-width="3.5" stroke-linecap="round"/>
        </g>
        <circle cx="${cx}" cy="${cy}" r="9" fill="${NAVY}" stroke="#fff" stroke-width="3"/>
        <text x="${cx - r}" y="${cy + 22}" text-anchor="middle" class="axis-text">0%</text>
        <text x="${cx + r}" y="${cy + 22}" text-anchor="middle" class="axis-text">100%</text>
        <text x="${cx}" y="${cy - 30}" text-anchor="middle" class="gauge-value" data-count="${prob * 100}">0%</text>
        <text x="${cx}" y="${cy + 26}" text-anchor="middle" class="gauge-caption">Distress probability</text>
      </svg>`;
  }
  function animateGauge(root) {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      $$(".gauge-arc", root).forEach((a) => { a.style.strokeDashoffset = a.dataset.offset; });
      $$(".gauge-needle", root).forEach((n) => { n.style.transform = `rotate(${n.dataset.rot}deg)`; });
      $$("[data-count]", root).forEach((t) => {
        const to = +t.dataset.count, start = performance.now();
        const step = (now) => {
          const p = Math.min(1, (now - start) / 1300), e = 1 - Math.pow(1 - p, 3);
          t.textContent = `${(to * e).toFixed(1)}%`;
          if (p < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      });
    }));
  }

  function donut(el, dist) {
    const total = dist.Low + dist.Medium + dist.High;
    const r = 70, c = 2 * Math.PI * r;
    let offset = 0;
    const segs = total ? ["Low", "Medium", "High"].filter((l) => dist[l] > 0).map((l) => {
      const frac = dist[l] / total;
      const gap = frac < 1 ? 3 : 0;   // 2px+ surface gap between segments
      const s = `<circle class="donut-seg" cx="90" cy="90" r="${r}" fill="none" stroke="${LEVEL_COLOR[l]}" stroke-width="24"
        stroke-dasharray="0 ${c}" data-dash="${Math.max(0, frac * c - gap)} ${c}" stroke-dashoffset="${-offset}"
        transform="rotate(-90 90 90)" data-tip="<b>${LEVEL_TEXT[l]}</b>${dist[l]} businesses · ${pct(frac, 0)}"/>`;
      offset += frac * c;
      return s;
    }).join("") : `<circle cx="90" cy="90" r="${r}" fill="none" stroke="rgba(18,58,99,.08)" stroke-width="24"/>`;
    el.innerHTML = `
      <svg viewBox="0 0 180 180" role="img" aria-label="Risk distribution">
        ${segs}
        <text x="90" y="88" text-anchor="middle" style="font-size:30px;font-weight:800;fill:${NAVY}">${total}</text>
        <text x="90" y="108" text-anchor="middle" class="axis-text">assessed</text>
      </svg>
      <div class="legend">
        ${["Low", "Medium", "High"].map((l) => `
          <div class="legend-item"><span class="sw" style="background:${LEVEL_COLOR[l]}"></span>${badge(l)}
            <span class="lv tabular">${dist[l]} <span class="muted" style="font-weight:500">(${total ? pct(dist[l] / total, 0) : "0%"})</span></span></div>`).join("")}
      </div>`;
    requestAnimationFrame(() => requestAnimationFrame(() => $$(".donut-seg", el).forEach((s) => s.setAttribute("stroke-dasharray", s.dataset.dash))));
    bindTips(el);
  }

  function lineChart(el, points, { yMin = 0, yMax = 100, label = "Avg health score" } = {}) {
    if (!points.length) {
      el.innerHTML = `<div class="empty-state" style="padding:36px"><p>No data yet. Run an assessment to start tracking trends.</p></div>`;
      return;
    }
    const W = 640, H = 240, m = { t: 14, r: 16, b: 30, l: 38 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const x = (i) => m.l + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
    const y = (v) => m.t + ih - ((v - yMin) / (yMax - yMin)) * ih;
    const line = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
    const area = `${line} L${x(points.length - 1)},${m.t + ih} L${x(0)},${m.t + ih} Z`;
    const ticks = [0, 25, 50, 75, 100];
    const labelEvery = Math.ceil(points.length / 7);
    el.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} over time">
        <defs><linearGradient id="areaG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${NAVY}" stop-opacity=".18"/><stop offset="1" stop-color="${NAVY}" stop-opacity="0"/></linearGradient>
        <clipPath id="reveal"><rect x="0" y="0" width="0" height="${H}"><animate attributeName="width" from="0" to="${W}" dur="1.2s" fill="freeze" calcMode="spline" keySplines=".22 .9 .32 1" keyTimes="0;1"/></rect></clipPath></defs>
        ${ticks.map((t) => `<line class="grid-line" x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/><text class="axis-text" x="${m.l - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join("")}
        ${points.map((p, i) => (i % labelEvery === 0 || i === points.length - 1) ? `<text class="axis-text" x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(p.label)}</text>` : "").join("")}
        <g clip-path="url(#reveal)">
          <path d="${area}" fill="url(#areaG)"/>
          <path d="${line}" fill="none" stroke="${NAVY}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
          ${points.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.value)}" r="4" fill="${NAVY}" stroke="#fff" stroke-width="2"/>`).join("")}
        </g>
        <line class="xhair" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" stroke="${NAVY}" stroke-opacity=".35" stroke-dasharray="3 3" style="display:none"/>
        <rect class="hit" x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent"/>
      </svg>`;
    const svg = $("svg", el), hit = $(".hit", el), xh = $(".xhair", el);
    hit.addEventListener("mousemove", (e) => {
      const r = svg.getBoundingClientRect();
      const sx = ((e.clientX - r.left) / r.width) * W;
      let best = 0;
      points.forEach((_, i) => { if (Math.abs(x(i) - sx) < Math.abs(x(best) - sx)) best = i; });
      xh.setAttribute("x1", x(best)); xh.setAttribute("x2", x(best)); xh.style.display = "";
      const p = points[best];
      showTip(e, `<b>${esc(p.label)}</b>${esc(label)}: ${p.value.toFixed(1)}${p.extra ? `<br>${esc(p.extra)}` : ""}`);
    });
    hit.addEventListener("mouseleave", () => { xh.style.display = "none"; hideTip(); });
  }

  function hbars(el, rows, { max, fmt = (v) => v, color = () => NAVY, getValue = (r) => r.value } = {}) {
    if (!rows.length) { el.innerHTML = `<p class="muted">No data yet.</p>`; return; }
    const mx = max ?? Math.max(...rows.map(getValue), 1e-9);
    el.innerHTML = rows.map((r) => `
      <div class="hbar-row" data-tip="${esc(r.tip || `<b>${esc(r.label)}</b>${fmt(getValue(r))}`)}">
        <span class="hb-label" title="${esc(r.label)}">${esc(r.label)}</span>
        <div class="bar-track" style="height:12px;background:transparent"><div class="hbar-fill" style="background:${color(r)}" data-w="${Math.max(1, (Math.max(0, getValue(r)) / mx) * 100)}%"></div></div>
        <span class="hb-val tabular">${r.display ?? fmt(getValue(r))}</span>
      </div>`).join("");
    animateBars(el);
    bindTips(el);
  }

  // ================================================================== DASHBOARD
  async function loadDashboard() {
    try {
      const [s] = await Promise.all([api("/api/stats"), checkHealth()]);
      countUp($("#kpiTotal"), s.total);
      countUp($("#kpiScore"), s.average_health_score, { decimals: 1 });
      countUp($("#kpiHigh"), s.distribution.High);
      $("#kpiHighSub").textContent = s.total ? `${pct(s.distribution.High / s.total, 0)} of all assessed` : "Need immediate action";
      if (state.model) {
        countUp($("#kpiAcc"), state.model.metrics.accuracy * 100, { decimals: 1, suffix: "%" });
        $("#kpiAccSub").textContent = `ROC AUC ${num(state.model.metrics.roc_auc, 3)} · ${state.model.model_name}`;
      }
      donut($("#donut"), s.distribution);
      $("#distHint").textContent = `${s.total} total`;
      lineChart($("#trendChart"), s.trend.map((t) => ({
        label: new Date(t.date).toLocaleDateString(undefined, { month: "short", day: "numeric" }),
        value: t.avg_score, extra: `${t.count} assessment${t.count > 1 ? "s" : ""}`,
      })));
      $("#recentList").innerHTML = s.recent.length ? s.recent.map((r) => `
        <div class="recent-item" data-id="${r.id}">
          <div class="avatar">${esc(initials(r.business_name))}</div>
          <div class="ri-main"><div class="ri-name">${esc(r.business_name)}</div>
            <div class="ri-sub">${esc(r.sector || "No sector")} · ${fmtDate(r.created_at)}</div></div>
          <span class="tabular muted" style="font-size:13px">${num(r.health_score, 1)}</span>
          ${badge(r.risk_level)}
        </div>`).join("") : `<div class="empty-state" style="padding:30px"><p>No assessments yet. <a href="#assess">Assess your first business →</a></p></div>`;
      $$("#recentList .recent-item").forEach((it) => it.addEventListener("click", () => openDetail(+it.dataset.id)));
      hbars($("#sectorBars"), s.sectors.map((x) => ({
        label: x.sector, value: x.avg_score, display: `${x.count}`,
        tip: `<b>${esc(x.sector)}</b>${x.count} assessed · avg health ${x.avg_score}`,
      })), { max: 100 });
    } catch (e) { toast(e.message, "error"); }
  }

  // ================================================================== ASSESS
  const form = $("#assessForm");
  const PRESETS = {
    healthy: { business_name: "Kigali Fresh Foods Ltd", sector: "Retail", period: "FY2025", annual_revenue: 850000000, operating_expenses: 680000000, total_debt: 190000000, total_assets: 620000000, cash_flow: 140000000, net_profit: 120000000 },
    warning: { business_name: "Umoja Textiles", sector: "Manufacturing", period: "FY2025", annual_revenue: 1200000000, operating_expenses: 1110000000, total_debt: 610000000, total_assets: 950000000, cash_flow: 30000000, net_profit: 18000000 },
    distressed: { business_name: "Sunrise Lodge", sector: "Hospitality", period: "FY2025", annual_revenue: 300000000, operating_expenses: 352000000, total_debt: 540000000, total_assets: 560000000, cash_flow: -45000000, net_profit: -88000000 },
  };
  const readForm = () => {
    const fd = new FormData(form), out = {};
    for (const [k, v] of fd.entries()) out[k] = RAW.includes(k) ? (v === "" ? null : Number(v)) : v.trim() || null;
    return out;
  };
  function fillForm(data) {
    Object.entries(data).forEach(([k, v]) => { if (form.elements[k]) form.elements[k].value = v ?? ""; });
    updateLiveRatios();
  }
  function classify(key, v) {
    const rules = {
      debt_to_asset_ratio: v <= 0.6 ? "Low" : v <= 0.8 ? "Medium" : "High",
      roa: v >= 0.02 ? "Low" : v >= 0 ? "Medium" : "High",
      expense_ratio: v <= 0.9 ? "Low" : v <= 1 ? "Medium" : "High",
      profit_margin: v >= 0.03 ? "Low" : v >= 0 ? "Medium" : "High",
      cash_flow_to_debt: v >= 0.2 ? "Low" : v >= 0 ? "Medium" : "High",
      asset_turnover: v >= 0.5 ? "Low" : v >= 0.25 ? "Medium" : "High",
    };
    return rules[key];
  }
  function localRatios(d) {
    const ok = (x) => x != null && !isNaN(x);
    return {
      debt_to_asset_ratio: ok(d.total_debt) && d.total_assets > 0 ? d.total_debt / d.total_assets : null,
      roa: ok(d.net_profit) && d.total_assets > 0 ? d.net_profit / d.total_assets : null,
      expense_ratio: ok(d.operating_expenses) && d.annual_revenue > 0 ? d.operating_expenses / d.annual_revenue : null,
      profit_margin: ok(d.net_profit) && d.annual_revenue > 0 ? d.net_profit / d.annual_revenue : null,
    };
  }
  function updateLiveRatios() {
    const r = localRatios(readForm());
    const set = (id, key, v) => {
      const el = $(id);
      el.textContent = v == null ? "–" : key === "debt_to_asset_ratio" || key === "expense_ratio" ? num(v, 2) : pct(v);
      el.style.color = v == null ? "" : { Low: "var(--low-text)", Medium: "var(--medium-text)", High: "var(--high-text)" }[classify(key, v)];
    };
    set("#lr-dar", "debt_to_asset_ratio", r.debt_to_asset_ratio);
    set("#lr-roa", "roa", r.roa);
    set("#lr-er", "expense_ratio", r.expense_ratio);
    set("#lr-pm", "profit_margin", r.profit_margin);
  }
  form.addEventListener("input", (e) => { e.target.classList.remove("invalid"); updateLiveRatios(); });
  form.addEventListener("reset", () => setTimeout(updateLiveRatios));
  $$("[data-preset]").forEach((b) => b.addEventListener("click", () => fillForm(PRESETS[b.dataset.preset])));
  $("#estProfit").addEventListener("click", () => {
    const d = readForm();
    if (d.annual_revenue == null || d.operating_expenses == null) return toast("Enter revenue and operating expenses first.", "error");
    form.elements.net_profit.value = d.annual_revenue - d.operating_expenses;
    updateLiveRatios();
  });

  function validate(d) {
    const errs = [];
    RAW.forEach((k) => {
      const bad = d[k] == null || isNaN(d[k]) || (["annual_revenue", "operating_expenses", "total_debt"].includes(k) && d[k] < 0) || (k === "total_assets" && d[k] <= 0);
      form.elements[k].classList.toggle("invalid", bad);
      if (bad) errs.push(k);
    });
    return errs;
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const d = readForm();
    if (validate(d).length) return toast("Please complete the highlighted fields (assets must be > 0, revenue, expenses and debt cannot be negative).", "error");
    const btn = $("#assessBtn"), html = btn.innerHTML;
    btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>Analysing…';
    $("#resultArea").innerHTML = `<div class="card"><div class="skeleton" style="height:180px"></div><div class="skeleton mt-20" style="height:24px;width:60%"></div><div class="skeleton mt-20" style="height:120px"></div></div>`;
    try {
      const res = await api("/api/predict", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
      state.lastInputs = Object.fromEntries(RAW.map((k) => [k, d[k]]));
      state.lastMeta = { business_name: d.business_name, sector: d.sector, period: d.period };
      state.lastResult = res;
      localStorage.setItem("fs-last", JSON.stringify({ inputs: state.lastInputs, meta: state.lastMeta, result: res }));
      renderResult($("#resultArea"), res, state.lastInputs, state.lastMeta);
      toast(`Assessment saved – ${LEVEL_TEXT[res.risk_level]}`);
      if (window.innerWidth < 1200) $("#resultArea").scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      $("#resultArea").innerHTML = "";
      toast(err.message, "error");
    } finally { btn.disabled = false; btn.innerHTML = html; }
  });

  const IND_DEF = [
    { key: "debt_to_asset_ratio", label: "Debt-to-asset ratio", fmt: (v) => num(v, 2), min: 0, max: 1.2, better: "lower" },
    { key: "roa", label: "Return on assets (ROA)", fmt: (v) => pct(v), min: -0.3, max: 0.3, better: "higher" },
    { key: "expense_ratio", label: "Expense-to-revenue ratio", fmt: (v) => num(v, 2), min: 0, max: 1.5, better: "lower" },
    { key: "profit_margin", label: "Profit margin", fmt: (v) => pct(v), min: -0.5, max: 0.5, better: "higher" },
    { key: "cash_flow_to_debt", label: "Cash flow to debt", fmt: (v) => num(v, 2), min: -1, max: 2, better: "higher" },
    { key: "asset_turnover", label: "Asset turnover", fmt: (v) => num(v, 2), min: 0, max: 3, better: "higher" },
  ];
  const STATUS_WORD = { Low: "Good", Medium: "Watch", High: "Critical" };

  function renderResult(container, res, inputs, meta = {}) {
    const rec = res.recommendations, lvl = res.risk_level;
    const bm = res.benchmarks || state.model?.benchmarks || {};
    const scale = (d, v) => Math.max(0, Math.min(100, ((v - d.min) / (d.max - d.min)) * 100));
    const maxImpact = Math.max(...(res.contributions || []).map((c) => Math.abs(c.impact)), 0.01);

    container.innerHTML = `
      <div class="grid stagger" style="gap:20px">
        <div class="card result-hero ${lvl}">
          <div class="gauge-wrap">${gaugeSVG(res.probability, lvl)}</div>
          <div class="result-meta">
            ${badge(lvl, "lg pulse")}
            <h3>${esc(rec.headline)}</h3>
            <p>${esc(meta.business_name || "This business")}${meta.sector ? ` · ${esc(meta.sector)}` : ""}${meta.period ? ` · ${esc(meta.period)}` : ""}</p>
            <div class="meta-stats">
              <div><div class="ms-label">Health score</div><div class="ms-value tabular" data-up="${res.health_score}">0</div></div>
              <div><div class="ms-label">Distress probability</div><div class="ms-value tabular">${pct(res.probability)}</div></div>
              <div><div class="ms-label">Revenue</div><div class="ms-value tabular">${money(inputs.annual_revenue)}</div></div>
              <div><div class="ms-label">Net profit</div><div class="ms-value tabular" style="color:${inputs.net_profit < 0 ? "var(--high-text)" : ""}">${money(inputs.net_profit)}</div></div>
            </div>
            <div class="no-print" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:18px">
              <button class="btn btn-outline btn-sm" data-act="print">Print / save report</button>
              <button class="btn btn-outline btn-sm" data-act="sim">Try what-if scenarios</button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><h3>Recommendations: what you should do</h3></div>
          <div class="rec-banner ${lvl}">
            <div class="rb-icon">${ICON[lvl].replace("<svg", '<svg width="20" height="20"')}</div>
            <div><h4>${esc(rec.headline)}</h4><p>${esc(rec.summary)}</p></div>
          </div>
          ${rec.alerts.length ? `<h4 style="font-size:14px;color:var(--navy);margin:4px 0 10px">Warning signs found in your figures</h4>
            ${rec.alerts.map((a) => `<div class="alert-item ${a.severity}">${ICON.alert}<div><strong>${esc(a.indicator)}</strong>${esc(a.message)}</div></div>`).join("")}` : ""}
          <h4 style="font-size:14px;color:var(--navy);margin:16px 0 10px">Action plan</h4>
          <div class="actions">
            ${rec.actions.map((a, i) => `<div class="action"><div class="num">${i + 1}</div><div><h5>${esc(a.title)} <span class="prio ${a.priority}">${esc(a.priority)}</span></h5><p>${esc(a.detail)}</p></div></div>`).join("")}
          </div>
          ${rec.strengths.length ? `<h4 style="font-size:14px;color:var(--navy);margin:18px 0 10px">Strengths to keep</h4>
            ${rec.strengths.map((s) => `<div class="alert-item strength">${ICON.check}<div><strong>${esc(s.indicator)}</strong>${esc(s.message)}</div></div>`).join("")}` : ""}
        </div>

        <div class="grid grid-auto" style="gap:20px">
          <div class="card">
            <div class="card-title"><h3>Key financial indicators</h3><span class="hint">● = typical healthy business</span></div>
            <div class="indicator-list">
              ${IND_DEF.map((d) => {
                const v = res.indicators[d.key], st = classify(d.key, v);
                return `<div class="ind-row" data-tip="<b>${d.label}</b>This business: ${d.fmt(v)}<br>Healthy benchmark: ${bm[d.key] != null ? d.fmt(bm[d.key]) : "–"}<br>${d.better} is better">
                  <div class="ind-head"><span>${d.label}</span><span class="tabular">${d.fmt(v)} · <span style="color:var(--${st.toLowerCase()}-text);font-weight:650">${STATUS_WORD[st]}</span></span></div>
                  <div class="bar-track"><div class="bar-fill" style="background:${LEVEL_COLOR[st]}" data-w="${Math.max(2, scale(d, v))}%"></div>
                  ${bm[d.key] != null ? `<span class="bench-mark" style="left:${scale(d, bm[d.key])}%"></span>` : ""}</div>
                </div>`;
              }).join("")}
            </div>
          </div>
          <div class="card">
            <div class="card-title"><h3>What drives this risk</h3><span class="hint">Change vs. a healthy business</span></div>
            <div class="contrib">
              ${(res.contributions || []).slice(0, 8).map((c) => {
                const w = (Math.abs(c.impact) / maxImpact) * 50;
                const up = c.impact >= 0;
                return `<div class="contrib-row" data-tip="<b>${esc(c.label)}</b>${up ? "Raises" : "Lowers"} the distress probability by ${pct(Math.abs(c.impact))} compared with a typical healthy business">
                  <span class="c-label" title="${esc(c.label)}">${esc(c.label)}</span>
                  <div class="contrib-track"><div class="contrib-bar ${up ? "up" : "down"}" data-w="${w}%"></div></div>
                  <span class="c-val tabular" style="color:${up ? "var(--high-text)" : "var(--low-text)"}">${up ? "+" : "−"}${(Math.abs(c.impact) * 100).toFixed(1)}</span>
                </div>`;
              }).join("")}
            </div>
            <div class="contrib-legend"><span><i style="background:var(--high)"></i>Increases risk</span><span><i style="background:var(--low)"></i>Reduces risk</span><span>Values in percentage points</span></div>
          </div>
        </div>
      </div>`;
    animateGauge(container);
    animateBars(container);
    $$("[data-up]", container).forEach((el) => countUp(el, +el.dataset.up, { decimals: 1 }));
    bindTips(container);
    $("[data-act=print]", container)?.addEventListener("click", () => {
      if (container.closest(".modal")) { closeModal(); location.hash = "#assess"; renderResult($("#resultArea"), res, inputs, meta); setTimeout(() => window.print(), 600); }
      else window.print();
    });
    $("[data-act=sim]", container)?.addEventListener("click", () => openInSimulator(inputs, meta));
  }

  // ================================================================== SIMULATOR
  const sim = { base: null, meta: null, baseScore: null, initialised: false };
  const SIM_RANGE = { annual_revenue: [-50, 50], operating_expenses: [-50, 50], total_debt: [-80, 50], total_assets: [-50, 50], cash_flow: [-100, 100], net_profit: [-100, 100] };

  function openInSimulator(inputs, meta) {
    closeModal();
    sim.base = { ...inputs }; sim.meta = meta || {}; sim.initialised = false;
    location.hash = "#simulator";
    if (location.hash === "#simulator") initSimulator();
  }
  function simValues() {
    const out = {};
    RAW.forEach((k) => {
      const pctChange = +$(`#sl-${k}`).value / 100;
      const b = sim.base[k];
      // percentage of the base value; for values near zero use a share of revenue
      const ref = Math.abs(b) > 0 ? Math.abs(b) : Math.max(sim.base.annual_revenue * 0.1, 1);
      out[k] = b + ref * pctChange;
    });
    out.total_assets = Math.max(out.total_assets, 1);
    ["annual_revenue", "operating_expenses", "total_debt"].forEach((k) => { out[k] = Math.max(0, out[k]); });
    return out;
  }
  function initSimulator() {
    if (sim.initialised && sim.base) return;
    if (!sim.base) {
      const last = JSON.parse(localStorage.getItem("fs-last") || "null");
      if (last) { sim.base = last.inputs; sim.meta = last.meta; }
      else { const { business_name, sector, period, ...rest } = PRESETS.warning; sim.base = rest; sim.meta = { business_name, sector }; }
    }
    $("#simBaseName").textContent = `Base: ${sim.meta?.business_name || "last assessment"}`;
    $("#sliders").innerHTML = RAW.map((k) => `
      <div class="slider-row">
        <div class="slider-head"><span>${RAW_LABEL[k]}</span><span><span class="delta tabular" id="sd-${k}">0%</span> · <span class="tabular muted" id="sv-${k}">${money(sim.base[k])}</span></span></div>
        <input type="range" id="sl-${k}" min="${SIM_RANGE[k][0]}" max="${SIM_RANGE[k][1]}" step="1" value="0" aria-label="${RAW_LABEL[k]} change">
      </div>`).join("") + `<div class="live-ratios" id="simRatios"></div>`;
    $$("#sliders input").forEach((s) => s.addEventListener("input", () => { updateSimLabels(); runSim(); }));
    sim.initialised = true;
    sim.baseScore = null;
    updateSimLabels();
    runSim(true);
  }
  function updateSimLabels() {
    const v = simValues();
    RAW.forEach((k) => {
      const p = +$(`#sl-${k}`).value;
      $(`#sd-${k}`).textContent = `${p > 0 ? "+" : ""}${p}%`;
      $(`#sd-${k}`).style.color = p === 0 ? "var(--navy)" : "";
      $(`#sv-${k}`).textContent = money(v[k]);
    });
    const r = localRatios(v);
    $("#simRatios").innerHTML = [
      ["Debt-to-asset", "debt_to_asset_ratio", num(r.debt_to_asset_ratio, 2)], ["ROA", "roa", pct(r.roa)],
      ["Expense ratio", "expense_ratio", num(r.expense_ratio, 2)], ["Profit margin", "profit_margin", pct(r.profit_margin)],
    ].map(([l, k, f]) => `<div class="ratio-box"><div class="r-label">${l}</div><div class="r-value tabular" style="color:var(--${(r[k] == null ? "Low" : classify(k, r[k])).toLowerCase()}-text)">${f}</div></div>`).join("");
  }
  const runSim = debounce(async (isBase = false) => {
    try {
      const res = await api("/api/predict?save=false", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(simValues()) });
      if (isBase || sim.baseScore == null) {
        const baseRes = isBase ? res : await api("/api/predict?save=false", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sim.base) });
        sim.baseScore = baseRes.health_score; sim.baseLevel = baseRes.risk_level;
      }
      $("#simGauge").innerHTML = gaugeSVG(res.probability, res.risk_level);
      animateGauge($("#simGauge"));
      $("#simBadge").innerHTML = badge(res.risk_level);
      $("#simBefore").innerHTML = `${num(sim.baseScore, 1)}`;
      const diff = res.health_score - sim.baseScore;
      $("#simAfter").innerHTML = `${num(res.health_score, 1)} <span style="font-size:13px;color:${diff >= 0 ? "var(--low-text)" : "var(--high-text)"}">${diff >= 0 ? "▲" : "▼"} ${Math.abs(diff).toFixed(1)}</span>`;
      const changed = res.risk_level !== sim.baseLevel;
      $("#simAdvice").innerHTML = `
        <div class="rec-banner ${res.risk_level}" style="margin-bottom:12px"><div class="rb-icon">${ICON[res.risk_level].replace("<svg", '<svg width="20" height="20"')}</div>
          <div><h4>${changed ? `This scenario moves the business from ${LEVEL_TEXT[sim.baseLevel]} to ${LEVEL_TEXT[res.risk_level]}` : `Risk level stays: ${LEVEL_TEXT[res.risk_level]}`}</h4><p>${esc(res.recommendations.summary)}</p></div></div>
        ${res.recommendations.alerts.slice(0, 3).map((a) => `<div class="alert-item ${a.severity}">${ICON.alert}<div><strong>${esc(a.indicator)}</strong>${esc(a.message)}</div></div>`).join("") || `<div class="alert-item strength">${ICON.check}<div><strong>No warning signs</strong>All key indicators are in a healthy range in this scenario.</div></div>`}`;
    } catch (e) { toast(e.message, "error"); }
  }, 250);
  $("#simReset").addEventListener("click", () => { $$("#sliders input").forEach((s) => { s.value = 0; }); updateSimLabels(); runSim(); });
  $("#simLoadLast").addEventListener("click", () => {
    const last = JSON.parse(localStorage.getItem("fs-last") || "null");
    if (!last) return toast("No assessment yet. Run one on the Risk Assessment page first.", "error");
    sim.base = last.inputs; sim.meta = last.meta; sim.initialised = false; initSimulator();
  });

  // ================================================================== BATCH
  const dz = $("#dropzone"), csvInput = $("#csvInput");
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
  dz.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) uploadCsv(e.dataTransfer.files[0]); });
  csvInput.addEventListener("change", () => { if (csvInput.files[0]) uploadCsv(csvInput.files[0]); csvInput.value = ""; });

  async function uploadCsv(file) {
    if (!file.name.toLowerCase().endsWith(".csv")) return toast("Please choose a .csv file.", "error");
    $("#dzTitle").innerHTML = `<span class="spinner dark" style="display:inline-block;vertical-align:-3px;margin-right:8px"></span>Analysing ${esc(file.name)}…`;
    const fd = new FormData(); fd.append("file", file);
    try {
      const res = await api(`/api/predict/batch?save=${$("#batchSave").checked}`, { method: "POST", body: fd });
      renderBatch(res, file.name);
      toast(`${res.processed} businesses analysed`);
    } catch (e) { toast(e.message, "error"); $("#batchResult").innerHTML = ""; }
    finally { $("#dzTitle").textContent = "Drop your CSV here or click to browse"; }
  }

  function renderBatch(res, name) {
    state.batch = res.results;
    $("#batchResult").innerHTML = `
      <div class="grid grid-4 stagger">
        <div class="card kpi navy"><div class="kpi-label">Processed</div><div class="kpi-value tabular" data-up="${res.processed}">0</div><div class="kpi-sub">${esc(name)}</div></div>
        ${["Low", "Medium", "High"].map((l) => `<div class="card kpi"><div class="kpi-label">${badge(l)}</div><div class="kpi-value tabular" style="margin-top:8px" data-up="${res.summary[l]}">0</div><div class="kpi-sub">${res.processed ? pct(res.summary[l] / res.processed, 0) : "0%"} of businesses</div></div>`).join("")}
      </div>
      ${res.errors.length ? `<div class="notice mt-20">${ICON.alert}<div><strong>${res.errors.length} row(s) skipped:</strong> ${res.errors.slice(0, 5).map((e) => `row ${e.row} – ${esc(e.errors.join(" "))}`).join("; ")}${res.errors.length > 5 ? "…" : ""}</div></div>` : ""}
      <div class="card mt-20">
        <div class="card-title"><h3>Results (highest risk first)</h3><button class="btn btn-outline btn-sm" id="batchExport">Export results</button></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Business</th><th>Sector</th><th>Risk level</th><th class="num">Distress prob.</th><th>Health score</th><th class="num">Debt/assets</th><th class="num">ROA</th><th>Main warning</th></tr></thead>
          <tbody>${[...res.results].sort((a, b) => b.probability - a.probability).map((r, i) => `
            <tr style="animation-delay:${Math.min(i, 20) * 25}ms" ${r.id ? `data-id="${r.id}" class="clickable"` : ""}>
              <td><strong>${esc(r.business_name)}</strong></td><td>${esc(r.sector || "–")}</td><td>${badge(r.risk_level)}</td>
              <td class="num tabular">${pct(r.probability)}</td><td>${scoreBar(r.health_score, r.risk_level)}</td>
              <td class="num tabular">${num(r.indicators.debt_to_asset_ratio, 2)}</td><td class="num tabular">${pct(r.indicators.roa)}</td>
              <td style="white-space:normal;min-width:260px;font-size:12.5px" class="muted">${esc(r.top_alert || "No warning signs")}</td>
            </tr>`).join("")}</tbody>
        </table></div>
      </div>`;
    $$("#batchResult [data-up]").forEach((el) => countUp(el, +el.dataset.up));
    $$("#batchResult tr[data-id]").forEach((tr) => { tr.style.cursor = "pointer"; tr.addEventListener("click", () => openDetail(+tr.dataset.id)); });
    $("#batchExport").addEventListener("click", () => downloadCsv("finsight_batch_results.csv",
      ["business_name", "sector", "risk_level", "probability", "health_score", "debt_to_asset_ratio", "roa", "top_alert"],
      res.results.map((r) => [r.business_name, r.sector, r.risk_level, r.probability, r.health_score, r.indicators.debt_to_asset_ratio, r.indicators.roa, r.top_alert])));
  }
  const scoreBar = (s, l) => `<span class="score-bar"><span class="mini"><i style="width:${s}%;background:${LEVEL_COLOR[l]}"></i></span><span class="tabular">${num(s, 1)}</span></span>`;

  function downloadCsv(filename, headers, rows) {
    const q = (v) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const csv = [headers.join(","), ...rows.map((r) => r.map(q).join(","))].join("\n");
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: filename });
    document.body.appendChild(a); a.click(); a.remove();
  }

  // ================================================================== HISTORY
  async function loadHistory() {
    const params = new URLSearchParams();
    if ($("#histLevel").value) params.set("risk_level", $("#histLevel").value);
    if ($("#histSearch").value.trim()) params.set("search", $("#histSearch").value.trim());
    $("#histTable").innerHTML = `<div class="skeleton" style="height:200px"></div>`;
    try {
      const rows = await api(`/api/assessments?${params}`);
      state.history = rows;
      $("#histTable").innerHTML = rows.length ? `
        <div class="table-wrap"><table>
          <thead><tr><th>Business</th><th>Sector</th><th>Period</th><th>Date</th><th>Risk level</th><th>Health score</th><th class="num">Revenue</th><th class="num">Net profit</th><th></th></tr></thead>
          <tbody>${rows.map((r, i) => `
            <tr style="animation-delay:${Math.min(i, 20) * 25}ms">
              <td><strong>${esc(r.business_name)}</strong></td><td>${esc(r.sector || "–")}</td><td>${esc(r.period || "–")}</td>
              <td class="muted">${fmtDate(r.created_at)}</td><td>${badge(r.risk_level)}</td><td>${scoreBar(r.health_score, r.risk_level)}</td>
              <td class="num tabular">${money(r.inputs.annual_revenue)}</td>
              <td class="num tabular" style="color:${r.inputs.net_profit < 0 ? "var(--high-text)" : ""}">${money(r.inputs.net_profit)}</td>
              <td style="text-align:right"><button class="btn btn-ghost btn-sm" data-view="${r.id}">View</button><button class="btn btn-ghost btn-sm" data-del="${r.id}" aria-label="Delete" style="color:var(--high-text)">Delete</button></td>
            </tr>`).join("")}</tbody>
        </table></div>
        <p class="muted" style="font-size:12.5px;margin-top:10px">${rows.length} assessment${rows.length > 1 ? "s" : ""}</p>`
        : `<div class="empty-state"><div class="es-icon">${ICON.info}</div><h3>No assessments found</h3><p>Try another filter or <a href="#assess">run a new assessment</a>.</p></div>`;
      $$("[data-view]").forEach((b) => b.addEventListener("click", () => openDetail(+b.dataset.view)));
      $$("[data-del]").forEach((b) => b.addEventListener("click", async () => {
        if (!confirm("Delete this assessment?")) return;
        try { await api(`/api/assessments/${b.dataset.del}`, { method: "DELETE" }); toast("Assessment deleted"); loadHistory(); }
        catch (e) { toast(e.message, "error"); }
      }));
    } catch (e) { $("#histTable").innerHTML = ""; toast(e.message, "error"); }
  }
  $("#histSearch").addEventListener("input", debounce(loadHistory, 300));
  $("#histLevel").addEventListener("change", loadHistory);
  $("#histClear").addEventListener("click", async () => {
    if (!confirm("Delete ALL saved assessments? This cannot be undone.")) return;
    try { const r = await api("/api/assessments", { method: "DELETE" }); toast(`${r.deleted} assessments deleted`); loadHistory(); }
    catch (e) { toast(e.message, "error"); }
  });
  $("#histExport").addEventListener("click", () => {
    if (!state.history.length) return toast("Nothing to export.", "error");
    downloadCsv("finsight_history.csv",
      ["id", "created_at", "business_name", "sector", "period", "risk_level", "probability", "health_score", ...RAW],
      state.history.map((r) => [r.id, r.created_at, r.business_name, r.sector, r.period, r.risk_level, r.probability, r.health_score, ...RAW.map((k) => r.inputs[k])]));
  });

  // modal
  const modal = $("#modal");
  let modalItem = null;
  async function openDetail(id) {
    try {
      const item = await api(`/api/assessments/${id}`);
      modalItem = item;
      $("#modalTitle").textContent = item.business_name;
      modal.classList.add("open");
      document.body.style.overflow = "hidden";
      renderResult($("#modalBody"), item.result, item.inputs, item);
    } catch (e) { toast(e.message, "error"); }
  }
  function closeModal() { modal.classList.remove("open"); document.body.style.overflow = ""; }
  $("#modalClose").addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
  $("#modalSim").addEventListener("click", () => modalItem && openInSimulator(modalItem.inputs, modalItem));

  // ================================================================== MODEL PAGE
  async function loadModelPage() {
    const el = $("#modelContent");
    el.innerHTML = `<div class="skeleton" style="height:140px"></div>`;
    try {
      state.model = await api("/api/model");
      const m = state.model.metrics, t = state.model.thresholds;
      const [[tn, fp], [fn, tp]] = m.confusion_matrix;
      const cmCell = (v, good, lbl) => `<div class="cell" style="background:${good ? "rgba(18,58,99,.85)" : "rgba(18,58,99,.12)"};color:${good ? "#fff" : "var(--navy)"}">${v}<small>${lbl}</small></div>`;
      el.innerHTML = `
        ${m.synthetic ? `<div class="notice">${ICON.info}<div><strong>Demo model trained on synthetic data.</strong> No labelled dataset was found in <code>data/raw/</code>, so the model was trained on ${m.n_samples.toLocaleString()} simulated businesses. Add a real dataset (with a <code>distressed</code>/<code>bankrupt</code> column) and run <code>python train_model.py</code> to retrain on real data.</div></div>` : ""}
        <div class="grid grid-4 stagger">
          <div class="card kpi navy"><div class="kpi-label">Selected model</div><div class="kpi-value" style="font-size:21px">${esc(m.model_name)}</div><div class="kpi-sub">Trained ${fmtDate(m.trained_at)}</div></div>
          <div class="card kpi"><div class="kpi-label">Accuracy</div><div class="kpi-value tabular" data-up="${m.accuracy * 100}">0</div><div class="kpi-sub">Correct predictions on test set</div></div>
          <div class="card kpi"><div class="kpi-label">ROC AUC</div><div class="kpi-value tabular">${num(m.roc_auc, 3)}</div><div class="kpi-sub">1.0 = perfect separation</div></div>
          <div class="card kpi"><div class="kpi-label">Recall (distress caught)</div><div class="kpi-value tabular" data-up="${m.recall * 100}">0</div><div class="kpi-sub">Precision ${pct(m.precision)} · F1 ${num(m.f1, 3)}</div></div>
        </div>
        <div class="grid grid-2 mt-20">
          <div class="card">
            <div class="card-title"><h3>Most important financial indicators</h3><span class="hint">Permutation importance (AUC drop)</span></div>
            <div class="hbar" id="impBars"></div>
          </div>
          <div class="card">
            <div class="card-title"><h3>ROC curve</h3><span class="hint">Test set · AUC ${num(m.roc_auc, 3)}</span></div>
            <div class="chart" id="rocChart"></div>
          </div>
        </div>
        <div class="grid grid-3 mt-20">
          <div class="card">
            <div class="card-title"><h3>Risk level thresholds</h3></div>
            <p class="muted" style="font-size:13.5px">The model outputs a distress probability, which is mapped to a risk level:</p>
            <div class="threshold-bar">
              <div style="flex:${t.medium};background:var(--low)">Low</div>
              <div class="t-medium" style="flex:${t.high - t.medium};background:var(--medium)">Medium</div>
              <div style="flex:${1 - t.high};background:var(--high)">High</div>
            </div>
            <div class="threshold-scale"><span>0%</span><span>${pct(t.medium, 0)}</span><span>${pct(t.high, 0)}</span><span>100%</span></div>
          </div>
          <div class="card">
            <div class="card-title"><h3>Confusion matrix</h3><span class="hint">${m.n_test} test businesses</span></div>
            <div class="cm">
              <span></span><span class="cm-h">Predicted healthy</span><span class="cm-h">Predicted distressed</span>
              <span class="cm-side">Actually healthy</span>${cmCell(tn, true, "correct")}${cmCell(fp, false, "false alarm")}
              <span class="cm-side">Actually distressed</span>${cmCell(fn, false, "missed")}${cmCell(tp, true, "caught")}
            </div>
          </div>
          <div class="card">
            <div class="card-title"><h3>Model comparison</h3><span class="hint">5-fold CV ROC AUC</span></div>
            <div class="hbar" id="cmpBars"></div>
            <p class="muted" style="font-size:12.5px;margin-top:14px">Dataset: ${m.n_samples.toLocaleString()} businesses · ${pct(m.distress_rate)} distressed · ${m.n_train.toLocaleString()} train / ${m.n_test.toLocaleString()} test</p>
          </div>
        </div>`;
      $$("#modelContent [data-up]").forEach((x) => countUp(x, +x.dataset.up, { decimals: 1, suffix: "%" }));
      hbars($("#impBars"), m.feature_importance.map((f) => ({ label: f.label, value: f.importance })), { fmt: (v) => num(v, 3) });
      const best = m.model_name;
      hbars($("#cmpBars"), Object.entries(m.model_comparison).map(([k, v]) => ({ label: k, value: v })),
        { max: 1, fmt: (v) => num(v, 3), color: (r) => (r.label === best ? NAVY : "rgba(18,58,99,.35)") });
      rocChart($("#rocChart"), m.roc_curve);
    } catch (e) { el.innerHTML = `<div class="card empty-state"><h3>Model unavailable</h3><p>${esc(e.message)}</p></div>`; }
  }

  function rocChart(el, roc) {
    const S = 300, m = 36, iw = S - m - 12;
    const x = (v) => m + v * iw, y = (v) => 12 + (1 - v) * iw;
    const d = roc.fpr.map((f, i) => `${i ? "L" : "M"}${x(f)},${y(roc.tpr[i])}`).join(" ");
    el.innerHTML = `
      <svg viewBox="0 0 ${S} ${S}" style="max-width:340px;margin:0 auto" role="img" aria-label="ROC curve">
        ${[0, .25, .5, .75, 1].map((t) => `<line class="grid-line" x1="${x(0)}" x2="${x(1)}" y1="${y(t)}" y2="${y(t)}"/><text class="axis-text" x="${m - 6}" y="${y(t) + 4}" text-anchor="end">${t}</text><text class="axis-text" x="${x(t)}" y="${S - 10}" text-anchor="middle">${t}</text>`).join("")}
        <line x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}" stroke="rgba(18,58,99,.3)" stroke-dasharray="4 4"/>
        <path d="${d} L${x(1)},${y(0)} L${x(0)},${y(0)} Z" fill="rgba(18,58,99,.08)"/>
        <path d="${d}" fill="none" stroke="${NAVY}" stroke-width="2" stroke-linejoin="round" pathLength="1" stroke-dasharray="1" stroke-dashoffset="1">
          <animate attributeName="stroke-dashoffset" from="1" to="0" dur="1.4s" fill="freeze"/></path>
        <text class="axis-text" x="${x(0.5)}" y="${S + 4}" text-anchor="middle">False positive rate</text>
        <text class="axis-text" transform="translate(8 ${y(0.5)}) rotate(-90)" text-anchor="middle">True positive rate</text>
      </svg>`;
  }

  // ------------------------------------------------------------------ boot
  (async () => {
    await checkHealth();
    const last = JSON.parse(localStorage.getItem("fs-last") || "null");
    if (last) { state.lastInputs = last.inputs; state.lastMeta = last.meta; }
    route();
    setInterval(checkHealth, 30000);
  })();
})();
