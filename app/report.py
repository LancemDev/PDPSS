"""Self-contained data-quality report for a single run.

``GET /runs/{id}/report?format=html|md`` renders the persisted run + its
exceptions as a standalone document: counts summary, an inline bar chart (no
JS or chart library), a reasons breakdown, and the full exception table.

Pure builders keep formatting testable; the router only loads rows and sets
the HTTP response headers. The HTML uses the Kikin visual system (Forest Ink
hero, Paper Cream canvas, Meadow action accent, condensed display type) and is
print-friendly so it can be saved as a PDF.
"""

import json
from collections import Counter
from datetime import datetime
from html import escape
from string import Template

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Run, RunException

router = APIRouter()

# (attribute, label, colour) — the four buckets reconcile to rows_read.
_BUCKETS = [
    ("loaded", "Loaded", "#55dd4a"),          # Meadow
    ("rejected", "Rejected", "#0a071b"),      # Deep Navy
    ("duplicates_dropped", "Duplicates dropped", "#ffed52"),  # Sun Yellow
    ("conflicts", "Conflicts", "#73d3eb"),    # River Blue
]


def _h(value: object) -> str:
    return escape(str(value), quote=True)


def _fmt_dt(value: datetime | None) -> str:
    return value.isoformat() if value is not None else "—"


def _counts(run: Run) -> list[tuple[str, int, str]]:
    return [(label, int(getattr(run, attr)), colour) for attr, label, colour in _BUCKETS]


def _identity(run: Run) -> tuple[str, bool]:
    total = run.loaded + run.rejected + run.duplicates_dropped + run.conflicts
    ok = total == run.rows_read
    text = (
        f"rows_read ({run.rows_read}) = loaded ({run.loaded}) + rejected ({run.rejected}) "
        f"+ duplicates ({run.duplicates_dropped}) + conflicts ({run.conflicts})"
    )
    return text, ok


def _reason_rows(exceptions: list[RunException]) -> list[tuple[str, str, int]]:
    counts = Counter((e.category, e.reason) for e in exceptions)
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))


def _category_totals(exceptions: list[RunException]) -> list[tuple[str, int]]:
    counts = Counter(e.category for e in exceptions)
    order = ["rejected", "duplicate", "conflict", "gateway_rejected"]
    return [(cat, counts[cat]) for cat in order if counts.get(cat)] + [
        (cat, n) for cat, n in counts.items() if cat not in order
    ]


def _raw(e: RunException) -> str:
    return json.dumps(e.raw or {}, sort_keys=True, separators=(",", ":"))


# --------------------------------------------------------------------------- HTML


def _html_cards(run: Run) -> str:
    items = [
        ("Rows read", run.rows_read, "read"),
        ("Loaded", run.loaded, "loaded"),
        ("Rejected", run.rejected, "rejected"),
        ("Duplicates dropped", run.duplicates_dropped, "duplicates"),
        ("Conflicts", run.conflicts, "conflicts"),
    ]
    return "".join(
        f'<div class="card {cls}"><div class="label">{_h(label)}</div>'
        f'<div class="value">{value}</div></div>'
        for label, value, cls in items
    )


def _html_chart(run: Run) -> str:
    values = _counts(run)
    peak = max([v for _, v, _ in values] + [1])
    rows = "".join(
        f'<div class="bar-row"><span class="bar-label">{_h(label)}</span>'
        f'<span class="bar-track"><span class="bar-fill" '
        f'style="width:{(value / peak) * 100:.1f}%;background:{colour}"></span></span>'
        f'<span class="bar-value">{value}</span></div>'
        for label, value, colour in values
    )
    return f'<div class="chart">{rows}</div>'


_REPORT_TEMPLATE = Template(r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title</title>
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
  body {
    margin: 0; background: var(--paper-cream); color: var(--charcoal);
    font: 16px/1.43 var(--font-body); -webkit-font-smoothing: antialiased;
  }
  a { color: inherit; }
  .report-inner { max-width: 1000px; margin: 0 auto; padding: 0 24px; }

  .report-hero { background: var(--forest-ink); color: var(--paper-cream); padding: 34px 0 40px; }
  .hero-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
  .eyebrow {
    display: flex; align-items: center; gap: 10px; margin: 0 0 16px;
    font-size: 12px; font-weight: 500; letter-spacing: .22em; text-transform: uppercase;
    color: var(--sage-border);
  }
  .eyebrow::after { content: ""; flex: 1; height: 1px; background: currentColor; opacity: .3; }
  .report-hero .eyebrow { color: var(--meadow); }
  h1 {
    margin: 0; font-family: var(--font-display); font-weight: 700;
    font-size: clamp(48px, 9vw, 110px); line-height: .80; letter-spacing: -2px;
    text-transform: uppercase;
  }
  .filename {
    margin: 8px 0 0; font-family: var(--font-display); font-weight: 500;
    font-size: clamp(20px, 3vw, 32px); line-height: .95; text-transform: uppercase;
    color: var(--meadow); letter-spacing: -.4px;
  }
  .meta { margin: 12px 0 0; color: #cfd6cd; font-size: 13px; }

  .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .btn, button {
    font: 500 12px var(--font-body); text-transform: uppercase; letter-spacing: .18em;
    cursor: pointer; border-radius: var(--radius-button); border: 1px solid transparent;
    padding: 12px 22px; text-decoration: none;
  }
  .btn-primary { background: var(--meadow); color: var(--forest-ink); border-color: var(--meadow); }
  .btn-primary:hover { background: var(--meadow-deep); border-color: var(--meadow-deep); }
  .btn-ghost { background: transparent; color: var(--forest-ink); border-color: var(--sage-border); }
  .btn-ghost:hover { background: rgba(18, 35, 21, .06); }
  .report-hero .btn-ghost { color: var(--paper-cream); border-color: var(--paper-cream); }
  .report-hero .btn-ghost:hover { background: rgba(243, 237, 228, .10); }

  .report-main { max-width: 1000px; margin: 0 auto; padding: 32px 24px 64px; display: grid; gap: 24px; }
  .report-card {
    background: var(--card-surface); border: 1px solid rgba(86, 96, 83, .35);
    border-radius: var(--radius-card); padding: 32px; box-shadow: var(--shadow-card);
  }
  .report-card .eyebrow { margin-bottom: 14px; color: var(--sage-border); }
  .report-card .eyebrow .step {
    display: inline-grid; place-items: center; min-width: 26px; height: 26px; padding: 0 7px;
    border-radius: 9999px; background: var(--meadow); color: var(--forest-ink);
    font-size: 11px; font-weight: 700; letter-spacing: .02em;
  }
  h2 {
    margin: 0 0 18px; font-family: var(--font-display); font-weight: 700;
    font-size: clamp(26px, 3.4vw, 40px); line-height: .92; letter-spacing: -1px;
    text-transform: uppercase; color: var(--forest-ink);
  }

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
    font-family: var(--font-numeric); font-size: 40px; line-height: 1.05;
    font-variant-numeric: tabular-nums; margin-top: 6px; color: var(--forest-ink);
  }

  .chart { display: grid; gap: 10px; }
  .bar-row { display: grid; grid-template-columns: 170px 1fr 48px; align-items: center; gap: 12px; }
  .bar-label { color: var(--driftwood); font-size: 13px; }
  .bar-track { height: 16px; background: rgba(86, 96, 83, .16); border-radius: 9999px; overflow: hidden; }
  .bar-fill { display: block; height: 100%; border-radius: 9999px; }
  .bar-value { text-align: right; font-family: var(--font-numeric); font-size: 16px; font-variant-numeric: tabular-nums; }

  .identity { margin: 18px 0 0; padding: 12px 16px; border-radius: 12px; font-size: 13px; font-weight: 500; }
  .identity.ok { background: rgba(85, 221, 74, .16); color: var(--forest-ink); border: 1px solid rgba(85, 221, 74, .55); }
  .identity.warn { background: rgba(255, 237, 82, .35); color: var(--forest-ink); border: 1px solid rgba(255, 237, 82, .85); }

  .table-wrap { overflow-x: auto; border: 1px solid rgba(86, 96, 83, .3); border-radius: 14px; background: #fbf7f0; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 11px 14px; border-bottom: 1px solid var(--frost); vertical-align: top; }
  th {
    background: var(--paper-cream); color: var(--driftwood);
    font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .14em;
    border-bottom: 1px solid rgba(86, 96, 83, .35); white-space: nowrap;
  }
  tbody tr:last-child td { border-bottom: none; }
  td.num { text-align: right; font-family: var(--font-numeric); font-variant-numeric: tabular-nums; }
  td.raw code {
    white-space: pre-wrap; word-break: break-word; color: var(--driftwood); font-size: 11px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .pill {
    display: inline-block; padding: 3px 9px; border-radius: 9999px;
    font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em;
  }
  .pill.loaded { background: var(--meadow); color: var(--forest-ink); }
  .pill.rejected { background: var(--deep-navy); color: var(--paper-cream); }
  .pill.duplicate { background: var(--sun-yellow); color: var(--forest-ink); }
  .pill.conflict { background: var(--river-blue); color: var(--deep-navy); }
  .pill.gateway_rejected { background: var(--sage-border); color: var(--paper-cream); }
  .muted { color: var(--moss-gray); }

  .report-footer { background: var(--forest-ink); color: var(--moss-gray); }
  .report-footer .report-inner { padding: 22px 24px; font-size: 12px; }

  @media (max-width: 720px) {
    .report-card { padding: 22px; }
    .hero-top { flex-direction: column; }
    .bar-row { grid-template-columns: 110px 1fr 40px; }
  }
  @media print {
    body { background: #fff; }
    .report-hero { background: #fff; color: var(--forest-ink); padding: 0 0 16px; border-bottom: 2px solid var(--forest-ink); }
    .report-hero .eyebrow, .filename { color: var(--forest-ink); }
    .meta { color: var(--charcoal); }
    .no-print { display: none; }
    .report-main { padding-top: 18px; }
    .report-card { border: none; box-shadow: none; padding: 0 0 18px; border-radius: 0; }
    .report-card, .card, tr { break-inside: avoid; }
    .report-footer { background: #fff; color: var(--driftwood); }
  }
</style>
</head>
<body>
<header class="report-hero">
  <div class="report-inner">
    <div class="hero-top">
      <div>
        <p class="eyebrow">Data-quality report</p>
        <h1>Run #$runid</h1>
        <p class="filename">$filename</p>
        <p class="meta">status $status · created $created · finished $finished$error_line</p>
      </div>
      <div class="actions no-print">
        <a class="btn btn-ghost" href="/dashboard">Dashboard</a>
        <button class="btn btn-primary" onclick="window.print()">Print / Save PDF</button>
      </div>
    </div>
  </div>
</header>

<main class="report-main">
  <section class="report-card">
    <p class="eyebrow"><span class="step">01</span> Summary</p>
    <div class="cards">$cards</div>
  </section>

  <section class="report-card">
    <p class="eyebrow"><span class="step">02</span> Counts</p>
    <h2>Counts chart</h2>
    $chart
    <p class="identity $identity_class">$identity_mark $identity_text</p>
  </section>

  <section class="report-card">
    <p class="eyebrow"><span class="step">03</span> Categories</p>
    <h2>Exceptions by category</h2>
    <div class="table-wrap">
      <table><thead><tr><th>Category</th><th class="num">Count</th></tr></thead>
      <tbody>$category_rows</tbody></table>
    </div>
  </section>

  <section class="report-card">
    <p class="eyebrow"><span class="step">04</span> Reasons</p>
    <h2>Reasons breakdown</h2>
    <div class="table-wrap">
      <table><thead><tr><th>Category</th><th>Reason</th><th class="num">Count</th></tr></thead>
      <tbody>$reason_rows</tbody></table>
    </div>
  </section>

  <section class="report-card">
    <p class="eyebrow"><span class="step">05</span> Detail</p>
    <h2>Exception detail ($exception_count)</h2>
    <div class="table-wrap">
      <table><thead><tr><th class="num">Line</th><th>Category</th><th>Reason</th>
      <th>PIN</th><th>Period</th><th>Raw row</th></tr></thead>
      <tbody>$exception_rows</tbody></table>
    </div>
  </section>
</main>

<footer class="report-footer">
  <div class="report-inner">Generated $generated by PDPSS · amounts are strings to preserve cents.</div>
</footer>
</body>
</html>
""")


def build_html_report(run: Run, exceptions: list[RunException]) -> str:
    identity_text, identity_ok = _identity(run)

    category_rows = "".join(
        f"<tr><td>{_h(cat)}</td><td class='num'>{count}</td></tr>"
        for cat, count in _category_totals(exceptions)
    ) or '<tr><td colspan="2" class="muted">None</td></tr>'

    reason_rows = "".join(
        f'<tr><td><span class="pill {_h(cat)}">{_h(cat)}</span></td>'
        f"<td>{_h(reason)}</td><td class='num'>{count}</td></tr>"
        for (cat, reason), count in _reason_rows(exceptions)
    ) or '<tr><td colspan="3" class="muted">No exceptions — every row loaded.</td></tr>'

    exception_rows = "".join(
        f"<tr><td class='num'>{e.line_number if e.line_number is not None else '—'}</td>"
        f'<td><span class="pill {_h(e.category)}">{_h(e.category)}</span></td>'
        f"<td>{_h(e.reason)}</td><td>{_h(e.pin or '—')}</td>"
        f"<td>{_h(e.period or '—')}</td><td class='raw'><code>{_h(_raw(e))}</code></td></tr>"
        for e in exceptions
    ) or '<tr><td colspan="6" class="muted">No exceptions.</td></tr>'

    return _REPORT_TEMPLATE.substitute(
        title=f"Run #{run.id} data-quality report — {_h(run.filename)}",
        runid=run.id,
        filename=_h(run.filename),
        status=_h(run.status),
        created=_h(_fmt_dt(run.created_at)),
        finished=_h(_fmt_dt(run.finished_at)),
        error_line=(f" · error {_h(run.error)}" if run.error else ""),
        cards=_html_cards(run),
        chart=_html_chart(run),
        identity_class="ok" if identity_ok else "warn",
        identity_mark="✓" if identity_ok else "⚠",
        identity_text=_h(identity_text),
        category_rows=category_rows,
        reason_rows=reason_rows,
        exception_rows=exception_rows,
        exception_count=len(exceptions),
        generated=_h(datetime.now().isoformat(timespec="seconds")),
    )


# ----------------------------------------------------------------------- Markdown


def _md(value: object) -> str:
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _md_code(value: object) -> str:
    return "`" + _md(value).replace("`", "'") + "`"


def build_markdown_report(run: Run, exceptions: list[RunException]) -> str:
    identity_text, identity_ok = _identity(run)
    identity_mark = "✅" if identity_ok else "⚠️"

    lines = [
        f"# Payroll data-quality report — run #{run.id}",
        "",
        f"- **File:** {_md(run.filename)}",
        f"- **Status:** {_md(run.status)}",
        f"- **Created:** {_md(_fmt_dt(run.created_at))}",
        f"- **Finished:** {_md(_fmt_dt(run.finished_at))}",
    ]
    if run.error:
        lines.append(f"- **Error:** {_md(run.error)}")
    lines += [
        "",
        "## Counts",
        "",
        "| Metric | Count |",
        "|---|---:|",
        f"| Rows read | {run.rows_read} |",
        f"| Loaded | {run.loaded} |",
        f"| Rejected | {run.rejected} |",
        f"| Duplicates dropped | {run.duplicates_dropped} |",
        f"| Conflicts | {run.conflicts} |",
        "",
        f"{identity_mark} `{identity_text}`",
        "",
        "## Exceptions by category",
        "",
        "| Category | Count |",
        "|---|---:|",
    ]
    for cat, count in _category_totals(exceptions):
        lines.append(f"| {_md(cat)} | {count} |")
    if not exceptions:
        lines.append("| _(none)_ | 0 |")

    lines += [
        "",
        "## Reasons breakdown",
        "",
        "| Category | Reason | Count |",
        "|---|---|---:|",
    ]
    for (cat, reason), count in _reason_rows(exceptions):
        lines.append(f"| {_md(cat)} | {_md(reason)} | {count} |")
    if not exceptions:
        lines.append("| _(none)_ | Every row loaded | 0 |")

    lines += [
        "",
        f"## Exception detail ({len(exceptions)})",
        "",
        "| Line | Category | Reason | PIN | Period | Raw row |",
        "|---:|---|---|---|---|---|",
    ]
    for e in exceptions:
        line = e.line_number if e.line_number is not None else "—"
        lines.append(
            f"| {line} | {_md(e.category)} | {_md(e.reason)} | {_md(e.pin or '—')} "
            f"| {_md(e.period or '—')} | {_md_code(_raw(e))} |"
        )
    if not exceptions:
        lines.append("| — | — | No exceptions | — | — | — |")

    lines.append("")
    return "\n".join(lines)


# -------------------------------------------------------------------------- HTTP


@router.get("/runs/{run_id}/report")
def run_report(
    run_id: int,
    format: str = Query("html", pattern="^(html|md)$", description="html or md"),
    download: bool = Query(False, description="Send as an attachment instead of inline"),
    db: Session = Depends(get_db),
) -> Response:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    exceptions = (
        db.query(RunException)
        .filter_by(run_id=run_id)
        .order_by(RunException.line_number.asc().nulls_last(), RunException.id.asc())
        .all()
    )

    if format == "md":
        body = build_markdown_report(run, exceptions)
        media_type = "text/markdown; charset=utf-8"
        filename = f"run_{run_id}_report.md"
    else:
        body = build_html_report(run, exceptions)
        media_type = "text/html; charset=utf-8"
        filename = f"run_{run_id}_report.html"

    disposition = "attachment" if download else "inline"
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )
