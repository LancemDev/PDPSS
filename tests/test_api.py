"""API + pipeline integration tests (hermetic SQLite)."""

from app import pipeline
from app.models import PayrollRecord

CSV = """KRA PIN,Gross Salary,Period
a123456789b,"KES 30,000",Sep 2026
A123456789B,85000,10/2026
A123456789B,30000,2026-09
P987654321Z,50000,2026-08
P987654321Z,55000,2026-08
bad-pin,abc,2025-01
"""


def upload(client, csv_text=CSV, submit=False):
    return client.post(
        f"/runs?submit={str(submit).lower()}",
        files={"file": ("payroll.csv", csv_text, "text/csv")},
    )


def test_upload_counts_identity_and_exceptions(client):
    r = upload(client)
    assert r.status_code == 201
    run = r.json()
    # 6 read: 2 loaded, 1 duplicate (line 4 repeats line 2 after cleaning),
    # 2 conflicts (P...987 rows differ), 1 rejected.
    assert (run["rows_read"], run["loaded"], run["rejected"],
            run["duplicates_dropped"], run["conflicts"]) == (6, 2, 1, 1, 2)
    assert run["rows_read"] == (
        run["loaded"] + run["rejected"] + run["duplicates_dropped"] + run["conflicts"]
    )

    exceptions = client.get(f"/runs/{run['id']}/exceptions").json()
    by_line = {e["line_number"]: e for e in exceptions}
    assert by_line[4]["category"] == "duplicate"
    assert by_line[5]["category"] == "conflict" and by_line[6]["category"] == "conflict"
    assert by_line[7]["category"] == "rejected"
    assert "INVALID_PIN" in by_line[7]["reason"]
    assert by_line[7]["raw"]["pin"] == "bad-pin"  # nothing silently dropped

    filtered = client.get(f"/runs/{run['id']}/exceptions?category=conflict").json()
    assert len(filtered) == 2


def test_employee_summary_normalises_pin(client):
    upload(client)
    r = client.get("/employees/a123456789b/summary")  # lowercase is cleaned
    assert r.status_code == 200
    body = r.json()
    assert body["pin"] == "A123456789B"
    assert [m["period"] for m in body["months"]] == ["2026-09", "2026-10"]
    assert body["months"][0]["paye"] == "731.25"  # brief example: gross 30,000


def test_not_found_and_bad_file(client):
    assert client.get("/runs/999").status_code == 404
    assert client.get("/runs/999/exceptions").status_code == 404
    assert client.get("/employees/A000000000X/summary").status_code == 404
    r = client.post("/runs?submit=false", files={"file": ("x.csv", "a,b\n1,2\n", "text/csv")})
    assert r.status_code == 400


def test_dashboard_is_served_and_root_redirects(client):
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Runs Dashboard" in r.text
    assert "/runs" in r.text and "/employees/" in r.text
    assert 'id="upload-status"' in r.text and "indeterminate" in r.text

    r = client.get("/", follow_redirects=False)
    assert r.status_code in (301, 302, 307)
    assert r.headers["location"] == "/dashboard"


def test_run_report_html_and_markdown(client):
    run = upload(client).json()
    rid = run["id"]

    html = client.get(f"/runs/{rid}/report?format=html")
    assert html.status_code == 200
    assert html.headers["content-type"].startswith("text/html")
    assert f"Run #{rid}" in html.text
    assert "Counts chart" in html.text
    assert "Reasons breakdown" in html.text
    assert (
        "rows_read (6) = loaded (2) + rejected (1) + duplicates (1) + conflicts (2)"
        in html.text
    )

    md = client.get(f"/runs/{rid}/report?format=md")
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    assert f"# Payroll data-quality report — run #{rid}" in md.text
    assert "INVALID_PIN" in md.text

    attachment = client.get(f"/runs/{rid}/report?format=md&download=true")
    assert attachment.headers["content-disposition"].startswith("attachment;")

    assert client.get("/runs/999/report").status_code == 404
    assert client.get(f"/runs/{rid}/report?format=pdf").status_code == 422


def test_rerunning_same_file_creates_no_duplicates(client, db):
    first = upload(client).json()
    second = upload(client).json()
    assert second["loaded"] == first["loaded"] == 2
    assert db.query(PayrollRecord).count() == 2
    # And through the service layer directly, counts stay identical.
    pipeline.process_csv(db, "payroll.csv", CSV)
    assert db.query(PayrollRecord).count() == 2
