"""Read-only HTML dashboard for runs, exceptions and employee summaries.

Served by the same FastAPI process at ``/dashboard``. It is a single,
dependency-free page: no Jinja, no build step, no extra process. All data
comes from the existing JSON API via ``fetch`` so the dashboard can never
drift from the documented contract.

Visual system: Kikin style reference — Forest Ink hero, Paper Cream content,
Meadow as the single action accent, condensed display type (Oswald as the
Deacon substitute) and Graphik-style body (Inter substitute). Fonts load from
Google Fonts with system fallbacks, so the page still works offline.
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()


DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDPSS — Runs Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;700&family=Oswald:wght@400;500;700&display=swap" rel="stylesheet">
<style>
  :root {
    --forest-ink: #122315;
    --meadow: #55dd4a;
    --meadow-deep: #45c43a;
    --sage-border: #566053;
    --lichen: #77e46e;
    --paper-cream: #f3ede4;
    --charcoal: #333333;
    --slate: #141414;
    --frost: #e5e7eb;
    --moss-gray: #999c91;
    --driftwood: #626d66;
    --river-blue: #73d3eb;
    --sun-yellow: #ffed52;
    --deep-navy: #0a071b;
    --card-surface: #faf6ef;
    --font-display: 'Oswald', 'Arial Narrow', 'Helvetica Neue Condensed', ui-sans-serif, sans-serif;
    --font-body: 'Inter', ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    --font-numeric: 'Arial', Helvetica, sans-serif;
    --radius-card: 20px;
    --radius-button: 10px;
    --shadow-card: 0 12px 40px rgba(10, 7, 27, .10);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0; background: var(--paper-cream); color: var(--charcoal);
    font: 16px/1.43 var(--font-body); -webkit-font-smoothing: antialiased;
  }
  a { color: inherit; }
  .hidden { display: none !important; }

  /* --- Navigation ------------------------------------------------------ */
  .nav { position: sticky; top: 0; z-index: 20; background: var(--forest-ink); color: var(--paper-cream); }
  .nav-inner {
    max-width: 1200px; margin: 0 auto; min-height: 64px; padding: 0 24px;
    display: flex; align-items: center; gap: 20px;
  }
  .wordmark {
    font: 700 18px/1 var(--font-body); letter-spacing: -.2px;
    text-decoration: none; color: var(--paper-cream); white-space: nowrap;
  }
  .wordmark::after {
    content: ""; display: inline-block; width: 8px; height: 8px; margin-left: 8px;
    border-radius: 50%; background: var(--meadow); vertical-align: 2px;
  }
  .nav-tag { font-size: 11px; text-transform: uppercase; letter-spacing: .18em; color: var(--moss-gray); }
  .nav-actions { margin-left: auto; display: flex; align-items: center; gap: 10px; }
  .nav .btn-ghost { border-color: var(--paper-cream); color: var(--paper-cream); }
  .nav .btn-ghost:hover { background: rgba(243, 237, 228, .10); }

  /* --- Hero ------------------------------------------------------------ */
  .hero { position: relative; overflow: hidden; background: var(--forest-ink); color: var(--paper-cream); }
  .hero-inner { position: relative; z-index: 2; max-width: 1200px; margin: 0 auto; padding: 64px 24px 0; }
  .hero .eyebrow { color: var(--moss-gray); }
  .hero .eyebrow::after { background: var(--sage-border); opacity: .6; }
  .hero h1 {
    margin: 0; font-family: var(--font-display); font-weight: 700;
    font-size: clamp(56px, 14vw, 164px); line-height: .80; letter-spacing: -2.5px;
    text-transform: uppercase;
  }
  .hero h1 span { color: var(--meadow); }
  .hero-sub { max-width: 560px; margin: 22px 0 0; color: #cfd6cd; font-size: 16px; }
  .hero-sticker {
    position: absolute; right: 0; top: 18px; transform: rotate(-6deg);
    background: var(--meadow); color: var(--forest-ink); padding: 10px 14px;
    font-size: 11px; font-weight: 700; line-height: 1.2; text-transform: uppercase;
    letter-spacing: .12em;
  }
  .landscape { display: block; width: 100%; height: clamp(110px, 16vw, 190px); margin-top: 24px; }

  /* --- Eyebrow --------------------------------------------------------- */
  .eyebrow {
    display: flex; align-items: center; gap: 10px; margin: 0 0 18px;
    font-size: 12px; font-weight: 500; letter-spacing: .22em; text-transform: uppercase;
    color: var(--sage-border);
  }
  .eyebrow .step {
    display: inline-grid; place-items: center; min-width: 26px; height: 26px; padding: 0 7px;
    border-radius: 9999px; background: var(--meadow); color: var(--forest-ink);
    font-size: 11px; font-weight: 700; letter-spacing: .02em;
  }
  .eyebrow::after { content: ""; flex: 1; height: 1px; background: currentColor; opacity: .3; }

  /* --- Page & cards ---------------------------------------------------- */
  .page { max-width: 1200px; margin: 0 auto; padding: 48px 24px 96px; display: grid; gap: 28px; }
  .panel {
    background: var(--card-surface); border: 1px solid rgba(86, 96, 83, .35);
    border-radius: var(--radius-card); padding: 32px; box-shadow: var(--shadow-card);
  }
  .panel-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
  .panel h2 {
    margin: 0; font-family: var(--font-display); font-weight: 700;
    font-size: clamp(28px, 3.4vw, 44px); line-height: .92; letter-spacing: -1.2px;
    text-transform: uppercase; color: var(--forest-ink);
  }
  .panel h3 {
    margin: 26px 0 12px; font-size: 11px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .18em; color: var(--driftwood);
  }
  .lede { margin: 10px 0 0; max-width: 660px; color: var(--charcoal); font-size: 15px; }
  .sub { color: var(--driftwood); font-size: 13px; margin: 4px 0 0; }
  .hint { color: var(--moss-gray); font-size: 12px; margin: 12px 0 0; }

  /* --- Processing state ------------------------------------------------ */
  .processing {
    margin-top: 16px; padding: 14px 16px; border-radius: 12px;
    background: rgba(85, 221, 74, .10); border: 1px solid rgba(85, 221, 74, .45);
  }
  .processing-line {
    display: flex; align-items: center; gap: 10px;
    font-size: 13px; font-weight: 500; color: var(--forest-ink);
  }
  .spinner {
    flex: none; width: 16px; height: 16px; border-radius: 50%;
    border: 2px solid rgba(18, 35, 21, .22); border-top-color: var(--forest-ink);
    animation: spin .7s linear infinite;
  }
  .progress {
    margin-top: 10px; height: 6px; border-radius: 9999px;
    background: rgba(86, 96, 83, .18); overflow: hidden;
  }
  .progress span {
    display: block; height: 100%; width: 30%; border-radius: 9999px;
    background: var(--meadow); animation: indeterminate 1.1s ease-in-out infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  @keyframes indeterminate { 0% { margin-left: -30%; } 100% { margin-left: 100%; } }
  @media (prefers-reduced-motion: reduce) {
    .spinner, .progress span { animation: none; }
    .progress span { width: 100%; opacity: .55; }
  }

  /* --- Forms ----------------------------------------------------------- */
  form.inline, #upload-form { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; margin-top: 18px; }
  input[type="file"] {
    font: 14px var(--font-body); color: var(--charcoal); padding: 10px 12px;
    border: 1px solid rgba(86, 96, 83, .5); border-radius: var(--radius-button);
    background: #fbf7f0; max-width: 100%;
  }
  input[type="file"]::file-selector-button {
    font: 500 12px var(--font-body); text-transform: uppercase; letter-spacing: .12em;
    color: var(--forest-ink); background: var(--paper-cream);
    border: 1px solid rgba(86, 96, 83, .5); border-radius: 8px;
    padding: 8px 12px; margin-right: 12px; cursor: pointer;
  }
  input[type="text"], input:not([type]) {
    font: 14px var(--font-body); color: var(--charcoal); background: #fbf7f0;
    border: 1px solid rgba(86, 96, 83, .5); border-radius: var(--radius-button);
    padding: 12px 14px; min-width: 260px;
  }
  input:focus { outline: 2px solid var(--lichen); outline-offset: 1px; }
  .check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--driftwood); }
  .check input { accent-color: var(--meadow); width: 16px; height: 16px; }

  /* --- Buttons --------------------------------------------------------- */
  button, .btn {
    font: 500 12px var(--font-body); text-transform: uppercase; letter-spacing: .18em;
    cursor: pointer; border-radius: var(--radius-button); border: 1px solid transparent;
    padding: 13px 24px; text-decoration: none;
  }
  .btn-primary, button[type="submit"], #upload-btn {
    background: var(--meadow); color: var(--forest-ink); border-color: var(--meadow);
  }
  .btn-primary:hover, button[type="submit"]:hover, #upload-btn:hover {
    background: var(--meadow-deep); border-color: var(--meadow-deep);
  }
  button:disabled { opacity: .45; cursor: not-allowed; }
  .btn-ghost, button.ghost {
    background: transparent; color: var(--forest-ink); border-color: var(--sage-border);
  }
  .btn-ghost:hover, button.ghost:hover { background: rgba(18, 35, 21, .06); }
  a.btn { display: inline-block; }
  .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }

  /* --- Tables ---------------------------------------------------------- */
  .table-wrap {
    overflow-x: auto; border: 1px solid rgba(86, 96, 83, .3);
    border-radius: 14px; background: #fbf7f0;
  }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td {
    text-align: left; padding: 11px 14px; border-bottom: 1px solid var(--frost);
    white-space: nowrap; vertical-align: top;
  }
  th {
    background: var(--paper-cream); color: var(--driftwood);
    font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .14em;
    border-bottom: 1px solid rgba(86, 96, 83, .35);
  }
  tbody tr:last-child td { border-bottom: none; }
  tbody tr.clickable { cursor: pointer; }
  tbody tr.clickable:hover { background: rgba(85, 221, 74, .08); }
  tbody tr.selected { background: rgba(85, 221, 74, .16); box-shadow: inset 3px 0 0 var(--meadow); }
  td.num { text-align: right; font-family: var(--font-numeric); font-variant-numeric: tabular-nums; }
  td.raw code {
    white-space: pre-wrap; word-break: break-word; color: var(--driftwood); font-size: 11px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }

  /* --- Badges ---------------------------------------------------------- */
  .badge, .pill {
    display: inline-block; padding: 3px 9px; border-radius: 9999px;
    font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em;
  }
  .badge.completed, .pill.loaded { background: var(--meadow); color: var(--forest-ink); }
  .badge.processing { background: var(--sun-yellow); color: var(--forest-ink); }
  .badge.failed, .badge.rejected, .pill.rejected { background: var(--deep-navy); color: var(--paper-cream); }
  .badge.duplicate, .pill.duplicate { background: var(--sun-yellow); color: var(--forest-ink); }
  .badge.conflict, .pill.conflict { background: var(--river-blue); color: var(--deep-navy); }
  .badge.gateway_rejected, .pill.gateway_rejected { background: var(--sage-border); color: var(--paper-cream); }

  /* --- Count cards ----------------------------------------------------- */
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 14px; }
  .card {
    --accent: var(--sage-border);
    border: 1px solid rgba(86, 96, 83, .3); border-top: 4px solid var(--accent);
    border-radius: 14px; padding: 16px 18px; background: #fbf7f0;
  }
  .card.loaded { --accent: var(--meadow); }
  .card.rejected { --accent: var(--deep-navy); }
  .card.duplicates { --accent: var(--sun-yellow); }
  .card.conflicts { --accent: var(--river-blue); }
  .card .label {
    color: var(--driftwood); font-size: 10.5px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .12em;
  }
  .card .value {
    font-family: var(--font-numeric); font-size: 40px; line-height: 1.05; font-weight: 400;
    font-variant-numeric: tabular-nums; margin-top: 6px; color: var(--forest-ink);
  }

  /* --- Filters --------------------------------------------------------- */
  .filters { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
  .filters button {
    background: transparent; color: var(--forest-ink);
    border-color: rgba(86, 96, 83, .45); padding: 8px 14px; letter-spacing: .10em;
  }
  .filters button.active { background: var(--forest-ink); color: var(--paper-cream); border-color: var(--forest-ink); }

  /* --- Messages -------------------------------------------------------- */
  .msg {
    margin-top: 14px; padding: 12px 16px; border-radius: 12px; font-size: 13px;
    display: none; border: 1px solid transparent;
  }
  .msg.show { display: block; }
  .msg.ok { background: rgba(85, 221, 74, .16); color: var(--forest-ink); border-color: rgba(85, 221, 74, .55); }
  .msg.err { background: var(--deep-navy); color: var(--paper-cream); border-color: var(--deep-navy); }
  .empty { color: var(--moss-gray); font-size: 13px; margin: 12px 0 0; }
  .totals { display: flex; gap: 28px; margin-top: 16px; font-size: 13px; color: var(--driftwood); }
  .totals b { color: var(--forest-ink); font-family: var(--font-numeric); font-variant-numeric: tabular-nums; }

  /* --- Footer ---------------------------------------------------------- */
  footer { background: var(--forest-ink); color: var(--moss-gray); }
  .footer-inner {
    max-width: 1200px; margin: 0 auto; padding: 28px 24px;
    display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between;
    font-size: 12px;
  }
  footer .wordmark { font-size: 15px; }
  footer a { color: var(--paper-cream); text-decoration: none; }
  footer a:hover { text-decoration: underline; }

  @media (max-width: 720px) {
    .panel { padding: 22px; }
    .nav-tag { display: none; }
    .hero-sticker { display: none; }
    .page { padding: 28px 16px 64px; }
    .hero-inner { padding: 44px 16px 0; }
    .filters button { padding: 7px 10px; }
  }
  @media print {
    .nav, footer, .landscape, .hero-sticker { display: none; }
    body { background: #fff; }
    .hero { background: #fff; color: var(--forest-ink); }
  }
</style>
</head>
<body>
<header class="nav">
  <div class="nav-inner">
    <a class="wordmark" href="/dashboard">PDPSS</a>
    <span class="nav-tag">Track B · Data &amp; Integration</span>
    <div class="nav-actions">
      <a class="btn btn-ghost" href="/docs" target="_blank" rel="noopener">API docs</a>
      <a class="btn btn-primary" href="#upload-panel">New run</a>
    </div>
  </div>
</header>

<section class="hero">
  <div class="hero-inner">
    <p class="eyebrow">Payroll data pipeline &amp; submission</p>
    <h1>Payroll<br><span>in the clear.</span></h1>
    <p class="hero-sub">Every row accounted for — loaded, rejected, duplicated or flagged as a conflict. Review runs, download a data-quality report, and resubmit clean batches.</p>
    <span class="hero-sticker">Decimal-exact<br>PAYE</span>
  </div>
  <svg class="landscape" viewBox="0 0 1440 220" preserveAspectRatio="none" aria-hidden="true">
    <circle cx="1130" cy="62" r="42" fill="#ffed52"/>
    <path d="M0 220V150l170-76 170 82 190-102 200 108 190-88 200 96 170-64 150 78v36z" fill="#0a071b"/>
    <path d="M0 220v-52l200-54 190 60 220-62 210 66 210-58 200 52 210-44v92z" fill="#566053"/>
    <path d="M0 220c240-26 480-10 720-20s480-4 720 2v18z" fill="#73d3eb"/>
    <g fill="#0a071b">
      <path d="M196 220l26-60 26 60z"/>
      <path d="M250 220l20-46 20 46z"/>
      <path d="M1166 220l28-64 28 64z"/>
      <path d="M1224 220l22-50 22 50z"/>
    </g>
  </svg>
</section>

<main class="page">
  <section class="panel" id="upload-panel">
    <p class="eyebrow"><span class="step">01</span> Upload</p>
    <div class="panel-head">
      <h2>New payroll run</h2>
    </div>
    <p class="lede">Drop a CSV to clean, validate, classify and calculate PAYE. Amounts stay exact — cents included.</p>
    <form id="upload-form">
      <input type="file" id="file-input" name="file" accept=".csv,text/csv" required>
      <label class="check"><input type="checkbox" id="submit-after" checked> Submit to gateway after ingest</label>
      <button type="submit" id="upload-btn">Run pipeline</button>
    </form>
    <div id="upload-status" class="processing hidden" role="status" aria-live="polite">
      <div class="processing-line"><span class="spinner" aria-hidden="true"></span><span id="upload-status-text">Processing…</span></div>
      <div class="progress" aria-hidden="true"><span></span></div>
    </div>
    <p class="hint">Upload is synchronous. Uncheck the box to ingest only; you can submit later from the run detail.</p>
    <div id="upload-msg" class="msg"></div>
  </section>

  <section class="panel">
    <p class="eyebrow"><span class="step">02</span> Runs</p>
    <div class="panel-head">
      <h2>Run history</h2>
      <button class="ghost" id="refresh-btn">Refresh</button>
    </div>
    <div class="table-wrap">
      <table id="runs-table">
        <thead>
          <tr>
            <th>Run</th><th>File</th><th>Status</th>
            <th class="num">Read</th><th class="num">Loaded</th>
            <th class="num">Rejected</th><th class="num">Dup</th><th class="num">Conflict</th>
            <th>Created</th>
          </tr>
        </thead>
        <tbody id="runs-body"></tbody>
      </table>
    </div>
    <p id="runs-empty" class="empty hidden">No runs yet — upload a CSV above.</p>
  </section>

  <section class="panel hidden" id="detail-panel">
    <p class="eyebrow"><span class="step">03</span> Run detail</p>
    <div class="panel-head">
      <h2>Run <span id="detail-id"></span></h2>
      <div class="actions">
        <a class="btn btn-ghost" id="report-html" href="#" target="_blank" rel="noopener">HTML report &#8599;</a>
        <a class="btn btn-ghost" id="report-md" href="#">Markdown</a>
        <button class="ghost" id="resubmit-btn">Re-submit batches</button>
      </div>
    </div>
    <p class="sub" id="detail-meta"></p>
    <div class="cards" id="detail-cards"></div>
    <div id="detail-msg" class="msg"></div>
    <h3>Exceptions</h3>
    <div class="filters" id="filters"></div>
    <div class="table-wrap">
      <table id="exceptions-table">
        <thead>
          <tr><th class="num">Line</th><th>Category</th><th>Reason</th><th>PIN</th><th>Period</th><th>Raw row</th></tr>
        </thead>
        <tbody id="exceptions-body"></tbody>
      </table>
    </div>
    <p id="exceptions-empty" class="empty hidden">No exceptions for this run.</p>
  </section>

  <section class="panel">
    <p class="eyebrow"><span class="step">04</span> Employee</p>
    <div class="panel-head">
      <h2>Payslip by month</h2>
    </div>
    <p class="lede">Look up one PIN to see gross, PAYE and totals across every loaded period.</p>
    <form class="inline" id="employee-form">
      <input id="employee-pin" type="text" placeholder="KRA PIN, e.g. A347712782A" autocomplete="off">
      <button type="submit">Look up</button>
    </form>
    <div id="employee-msg" class="msg"></div>
    <div id="employee-result"></div>
  </section>
</main>

<footer>
  <div class="footer-inner">
    <span class="wordmark">PDPSS</span>
    <span>Payroll data pipeline · Decimal-exact PAYE · Idempotent gateway submission</span>
    <a href="/docs" target="_blank" rel="noopener">API docs</a>
  </div>
</footer>

<script>
(function () {
  "use strict";

  var state = {
    runs: [],
    selectedRunId: null,
    exceptions: [],
    filter: "all"
  };

  var ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) { return ESC[c]; });
  }

  function $(id) { return document.getElementById(id); }

  function showMsg(el, text, kind) {
    el.textContent = text;
    el.className = "msg show " + (kind || "ok");
  }
  function hideMsg(el) {
    el.className = "msg";
    el.textContent = "";
  }

  function fmtDate(value) {
    if (!value) return "—";
    var d = new Date(value);
    if (isNaN(d.getTime())) return String(value);
    return d.toLocaleString();
  }

  function api(path, options) {
    return fetch(path, options).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var detail = data && data.detail ? data.detail : (text || ("HTTP " + res.status));
          throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
        }
        return data;
      });
    });
  }

  // ---- Runs list ---------------------------------------------------------

  function loadRuns() {
    return api("/runs?limit=100").then(function (runs) {
      state.runs = runs || [];
      renderRuns();
      if (state.selectedRunId) {
        var stillThere = state.runs.some(function (r) { return r.id === state.selectedRunId; });
        if (stillThere) { selectRun(state.selectedRunId, true); }
      }
    }).catch(function (err) {
      showMsg($("upload-msg"), "Could not load runs: " + err.message, "err");
    });
  }

  function renderRuns() {
    var body = $("runs-body");
    body.innerHTML = "";
    $("runs-empty").classList.toggle("hidden", state.runs.length > 0);

    state.runs.forEach(function (run) {
      var tr = document.createElement("tr");
      tr.className = "clickable" + (run.id === state.selectedRunId ? " selected" : "");
      tr.innerHTML =
        "<td><b>#" + esc(run.id) + "</b></td>" +
        "<td>" + esc(run.filename) + "</td>" +
        "<td><span class='badge " + esc(run.status) + "'>" + esc(run.status) + "</span></td>" +
        "<td class='num'>" + esc(run.rows_read) + "</td>" +
        "<td class='num'>" + esc(run.loaded) + "</td>" +
        "<td class='num'>" + esc(run.rejected) + "</td>" +
        "<td class='num'>" + esc(run.duplicates_dropped) + "</td>" +
        "<td class='num'>" + esc(run.conflicts) + "</td>" +
        "<td>" + esc(fmtDate(run.created_at)) + "</td>";
      tr.addEventListener("click", function () { selectRun(run.id); });
      body.appendChild(tr);
    });
  }

  // ---- Run detail --------------------------------------------------------

  function selectRun(id, silent) {
    state.selectedRunId = id;
    state.filter = "all";
    renderRuns();
    $("detail-panel").classList.remove("hidden");
    hideMsg($("detail-msg"));
    $("detail-id").textContent = "#" + id;
    $("report-html").href = "/runs/" + encodeURIComponent(id) + "/report?format=html";
    $("report-md").href = "/runs/" + encodeURIComponent(id) + "/report?format=md&download=true";
    $("detail-cards").innerHTML = "";
    $("exceptions-body").innerHTML = "";
    $("filters").innerHTML = "";

    Promise.all([
      api("/runs/" + encodeURIComponent(id)),
      api("/runs/" + encodeURIComponent(id) + "/exceptions")
    ]).then(function (results) {
      var run = results[0];
      state.exceptions = results[1] || [];
      renderRunDetail(run);
      renderExceptions();
    }).catch(function (err) {
      showMsg($("detail-msg"), "Could not load run #" + id + ": " + err.message, "err");
    });
  }

  function card(label, value, cls) {
    return "<div class='card " + (cls || "") + "'><div class='label'>" + esc(label) +
      "</div><div class='value'>" + esc(value) + "</div></div>";
  }

  function renderRunDetail(run) {
    var created = fmtDate(run.created_at);
    var finished = fmtDate(run.finished_at);
    $("detail-meta").textContent =
      run.filename + " · status " + run.status + " · created " + created +
      " · finished " + finished + (run.error ? " · error: " + run.error : "");

    $("detail-cards").innerHTML =
      card("Rows read", run.rows_read, "read") +
      card("Loaded", run.loaded, "loaded") +
      card("Rejected", run.rejected, "rejected") +
      card("Duplicates", run.duplicates_dropped, "duplicates") +
      card("Conflicts", run.conflicts, "conflicts");
  }

  function categoryCounts() {
    var counts = {};
    state.exceptions.forEach(function (e) {
      counts[e.category] = (counts[e.category] || 0) + 1;
    });
    return counts;
  }

  function renderFilters() {
    var counts = categoryCounts();
    var total = state.exceptions.length;
    var cats = ["rejected", "duplicate", "conflict", "gateway_rejected"];
    var html = "<button data-filter='all' class='" + (state.filter === "all" ? "active" : "") +
      "'>All (" + total + ")</button>";
    cats.forEach(function (cat) {
      var n = counts[cat] || 0;
      if (n === 0) return;
      html += "<button data-filter='" + esc(cat) + "' class='" + (state.filter === cat ? "active" : "") +
        "'>" + esc(cat) + " (" + n + ")</button>";
    });
    var box = $("filters");
    box.innerHTML = html;
    Array.prototype.forEach.call(box.querySelectorAll("button"), function (btn) {
      btn.addEventListener("click", function () {
        state.filter = btn.getAttribute("data-filter");
        renderFilters();
        renderExceptions();
      });
    });
  }

  function renderExceptions() {
    renderFilters();
    var body = $("exceptions-body");
    body.innerHTML = "";
    var rows = state.exceptions.filter(function (e) {
      return state.filter === "all" || e.category === state.filter;
    });
    $("exceptions-empty").classList.toggle("hidden", rows.length > 0);
    $("exceptions-table").classList.toggle("hidden", rows.length === 0);

    rows.forEach(function (e) {
      var tr = document.createElement("tr");
      var raw = e.raw == null ? "" : JSON.stringify(e.raw);
      tr.innerHTML =
        "<td class='num'>" + esc(e.line_number == null ? "—" : e.line_number) + "</td>" +
        "<td><span class='badge " + esc(e.category) + "'>" + esc(e.category) + "</span></td>" +
        "<td>" + esc(e.reason) + "</td>" +
        "<td>" + esc(e.pin || "—") + "</td>" +
        "<td>" + esc(e.period || "—") + "</td>" +
        "<td class='raw'><code>" + esc(raw) + "</code></td>";
      body.appendChild(tr);
    });
  }

  // ---- Upload ------------------------------------------------------------

  function setUploadBusy(busy, filename, submit) {
    var btn = $("upload-btn");
    var status = $("upload-status");
    btn.disabled = busy;
    btn.textContent = busy ? "Processing…" : "Run pipeline";
    $("file-input").disabled = busy;
    $("submit-after").disabled = busy;
    $("upload-panel").setAttribute("aria-busy", busy ? "true" : "false");
    if (busy) {
      var what = submit
        ? "cleaning, validating, calculating PAYE and submitting batches"
        : "cleaning, validating and calculating PAYE";
      $("upload-status-text").textContent = "Processing " + filename + " — " + what + "…";
      status.classList.remove("hidden");
    } else {
      status.classList.add("hidden");
    }
  }

  function upload(event) {
    event.preventDefault();
    var fileInput = $("file-input");
    if (!fileInput.files || !fileInput.files.length) return;

    var submit = $("submit-after").checked;
    var file = fileInput.files[0];
    var form = new FormData();
    form.append("file", file);

    hideMsg($("upload-msg"));
    setUploadBusy(true, file.name, submit);

    api("/runs?submit=" + (submit ? "true" : "false"), { method: "POST", body: form })
      .then(function (run) {
        showMsg($("upload-msg"),
          "Run #" + run.id + " completed: read " + run.rows_read + ", loaded " + run.loaded +
          ", rejected " + run.rejected + ", duplicates " + run.duplicates_dropped +
          ", conflicts " + run.conflicts + ".",
          "ok");
        fileInput.value = "";
        return loadRuns().then(function () { selectRun(run.id); });
      })
      .catch(function (err) {
        showMsg($("upload-msg"), "Upload failed: " + err.message, "err");
      })
      .then(function () { setUploadBusy(false); });
  }

  // ---- Re-submit ---------------------------------------------------------

  function resubmit() {
    if (!state.selectedRunId) return;
    var btn = $("resubmit-btn");
    var label = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Submitting…";
    hideMsg($("detail-msg"));
    api("/runs/" + encodeURIComponent(state.selectedRunId) + "/submit", { method: "POST" })
      .then(function (out) {
        var batches = (out && out.batches) || [];
        var sent = batches.filter(function (b) { return b.status === "sent"; }).length;
        var failed = batches.filter(function (b) { return b.status === "failed"; }).length;
        showMsg($("detail-msg"),
          "Submission finished: " + batches.length + " batch(es), " + sent + " sent, " + failed + " failed.",
          failed ? "err" : "ok");
        return selectRun(state.selectedRunId);
      })
      .catch(function (err) {
        showMsg($("detail-msg"), "Submit failed: " + err.message, "err");
      })
      .then(function () { btn.disabled = false; btn.textContent = label; });
  }

  // ---- Employee summary --------------------------------------------------

  function lookupEmployee(event) {
    event.preventDefault();
    var pin = $("employee-pin").value.trim();
    var result = $("employee-result");
    hideMsg($("employee-msg"));
    result.innerHTML = "";
    if (!pin) return;

    api("/employees/" + encodeURIComponent(pin) + "/summary")
      .then(function (s) {
        var rows = s.months.map(function (m) {
          return "<tr><td>" + esc(m.period) + "</td><td class='num'>" + esc(m.gross_salary) +
            "</td><td class='num'>" + esc(m.paye) + "</td></tr>";
        }).join("");
        result.innerHTML =
          "<p class='sub'>PIN <b>" + esc(s.pin) + "</b></p>" +
          "<div class='table-wrap'><table><thead><tr><th>Period</th><th class='num'>Gross</th>" +
          "<th class='num'>PAYE</th></tr></thead><tbody>" + rows + "</tbody></table></div>" +
          "<div class='totals'><span>Total gross: <b>" + esc(s.total_gross) +
          "</b></span><span>Total PAYE: <b>" + esc(s.total_paye) + "</b></span></div>";
      })
      .catch(function (err) {
        showMsg($("employee-msg"), "Lookup failed: " + err.message, "err");
      });
  }

  // ---- Wire up -----------------------------------------------------------

  $("upload-form").addEventListener("submit", upload);
  $("refresh-btn").addEventListener("click", loadRuns);
  $("resubmit-btn").addEventListener("click", resubmit);
  $("employee-form").addEventListener("submit", lookupEmployee);

  loadRuns();
})();
</script>
</body>
</html>
"""


@router.get("/dashboard", include_in_schema=False)
def dashboard() -> HTMLResponse:
    return HTMLResponse(DASHBOARD_HTML)


@router.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/dashboard")
