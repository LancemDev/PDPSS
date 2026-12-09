#!/usr/bin/env python3
"""Generate sample_data/payroll_sample.csv (64 rows) deterministically.

This is a synthetic stand-in built to the brief's stated problems; when the
pack's own payroll_sample.csv is supplied, drop it in
sample_data/payroll_sample.csv and re-run — header aliases in
app/pipeline.py handle naming variations without code changes.

Expected classification (asserted in-script):
  rows_read=64 loaded=44 rejected=12 duplicates_dropped=4 conflicts=4
"""

import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cleaning import clean_and_validate_row  # noqa: E402
from app.pipeline import classify_rows  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "sample_data" / "payroll_sample.csv"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def period_variant(month: int, style: int) -> str:
    if style == 0:
        return f"2026-{month:02d}"
    if style == 1:
        return f"{month:02d}/2026"
    if style == 2:
        return f"{MONTHS[month - 1]} 2026"
    return f"2026-{month:02d}"


def build_rows() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []

    # The brief's four worked examples, in assorted raw formats.
    rows += [
        ("A100000001A", "20000", "2026-01"),
        ("a100000002b", "KES 30,000", "02/2026"),
        (" A100000003C ", "85000", "Mar 2026"),
        ("P100000004D", "1,000,000", "2026-04"),
    ]

    # 40 more valid rows with cleaning variations.
    for i in range(40):
        pin = f"A{100000010 + i:09d}B"
        gross = 15000 + (i * 1737) % 180000
        month = (i % 12) + 1
        style = i % 4
        gross_text = ""
        if style == 0:
            gross_text = str(gross)
        elif style == 1:
            gross_text = f"KES {gross:,}"
        elif style == 2:
            gross_text = f" {gross:,} "
            pin = pin.lower() if i % 3 == 0 else pin
        else:
            gross_text = f"{gross:,}.00"
        if style == 3:
            period = f"{MONTHS[month - 1]} 2026"
        else:
            period = period_variant(month, style)
        rows.append((pin, gross_text, period))

    # Exact duplicates after cleaning (different raw spellings).
    rows += [
        ("A100000001A", "KES 20,000", "Jan 2026"),
        ("a100000002b", "30000", "2026-02"),
        ("P100000004D", " 1,000,000 ", "04/2026"),
        (f"A{100000010:09d}B", "15000", "2026-01"),
    ]

    # Conflicts: same PIN+period, different salaries -> load neither.
    rows += [
        ("P200000001E", "50000", "2026-05"),
        ("P200000001E", "55000", "2026-05"),
        ("P200000002F", "KES 70,000", "Jun 2026"),
        ("P200000002F", "72000", "06/2026"),
    ]

    # Rejected: invalid PINs, unusable gross, invalid periods.
    rows += [
        ("X100000001A", "40000", "2026-01"),   # bad prefix letter
        ("A10000001A", "40000", "2026-01"),    # only 8 digits
        ("123456789B", "40000", "2026-01"),    # no A/P prefix
        ("A1000000011", "40000", "2026-01"),   # no trailing letter
        ("A300000001G", "", "2026-01"),        # missing gross
        ("A300000002H", "abc", "2026-01"),     # non-numeric gross
        ("A300000003J", "0", "2026-01"),       # zero gross
        ("A300000004K", "-5000", "2026-01"),   # negative gross
        ("A300000005L", "40000", "2025-12"),   # wrong year
        ("A300000006M", "40000", "13/2026"),   # month 13
        ("A300000007N", "40000", "Jan 2027"),  # wrong year, named month
        ("A300000008P", "40000", "whenever"),  # unparseable period
    ]

    assert len(rows) == 64, len(rows)
    random.Random(42).shuffle(rows)  # mixed order, deterministic
    return rows


def main() -> None:
    rows = build_rows()
    cleaned = [
        clean_and_validate_row(i + 2, {"pin": p, "gross_salary": g, "period": per})
        for i, (p, g, per) in enumerate(rows)
    ]
    c = classify_rows(cleaned)
    counts = {
        "rows_read": len(rows),
        "loaded": len(c.candidates),
        "rejected": len(c.rejected),
        "duplicates_dropped": len(c.duplicates),
        "conflicts": len(c.conflicts),
    }
    expected = {"rows_read": 64, "loaded": 44, "rejected": 12,
                "duplicates_dropped": 4, "conflicts": 4}
    assert counts == expected, f"{counts} != {expected}"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["pin", "gross_salary", "period"])
        writer.writerows(rows)
    print(f"wrote {OUT}: {counts}")


if __name__ == "__main__":
    main()
