"""Cleaning + validation tests, one case per safe fix and per rejection."""

import pytest
from decimal import Decimal

from app.cleaning import clean_and_validate_row, normalize_period, parse_gross


def row(pin="A123456789B", gross="50000", period="2026-09", line=2):
    return clean_and_validate_row(line, {"pin": pin, "gross_salary": gross, "period": period})


# --- safely fixable -------------------------------------------------------

def test_lowercase_pin_and_spaces_are_cleaned():
    r = row(pin="  a123456789b ")
    assert r.is_valid and r.pin == "A123456789B"


@pytest.mark.parametrize("raw", ["KES 62,000", "62,000", " 62000.00 ", "KES62,000.50"])
def test_amount_formats_parse(raw):
    r = row(gross=raw)
    assert r.is_valid, r.reasons


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2026-09", "2026-09"),
        ("09/2026", "2026-09"),
        ("9/2026", "2026-09"),
        ("Sep 2026", "2026-09"),
        ("September 2026", "2026-09"),
        ("sep-2026", "2026-09"),
        ("Aug 2026", "2026-08"),
    ],
)
def test_period_formats_normalise(raw, expected):
    assert normalize_period(raw) == expected
    assert row(period=raw).is_valid


# --- rejections -----------------------------------------------------------

@pytest.mark.parametrize(
    "pin",
    ["X123456789B", "A12345678B", "A1234567899", "123456789B", "A123456789"],
)
def test_invalid_pins_rejected(pin):
    r = row(pin=pin)
    assert not r.is_valid
    assert any(reason.startswith("INVALID_PIN") for reason in r.reasons)


@pytest.mark.parametrize("gross", ["", "abc", "0", "-5000", "KES"])
def test_unusable_gross_rejected(gross):
    assert not row(gross=gross).is_valid


@pytest.mark.parametrize("period", ["2025-12", "Jan 2027", "13/2026", "2026-00", "whenever", ""])
def test_invalid_periods_rejected(period):
    assert not row(period=period).is_valid


def test_all_reasons_collected_not_just_first():
    r = row(pin="bad", gross="abc", period="2025-01")
    assert len(r.reasons) >= 3
    assert r.line_number == 2
    assert r.raw["pin"] == "bad"  # raw preserved for the exceptions list


def test_parse_gross_value():
    assert parse_gross("KES 62,000") == Decimal("62000")
