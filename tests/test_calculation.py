"""PAYE calculation tests: brief's worked examples + boundary cases."""

from decimal import Decimal

import pytest

from app.calculation import _tax_on_taxable, calculate_paye


@pytest.mark.parametrize(
    "gross,nssf,shif,levy,taxable,tax_before,paye",
    [
        ("20000", "1200.00", "550.00", "300.00", "17950.00", "1795.00", "0.00"),
        ("30000", "1800.00", "825.00", "450.00", "26925.00", "3131.25", "731.25"),
        ("85000", "4320.00", "2337.50", "1275.00", "77067.50", "17903.60", "15503.60"),
        (
            "1000000",
            "4320.00",
            "27500.00",
            "15000.00",
            "953180.00",
            "295896.35",
            "293496.35",
        ),
    ],
)
def test_brief_examples_match_to_the_cent(gross, nssf, shif, levy, taxable, tax_before, paye):
    r = calculate_paye(Decimal(gross))
    assert r.nssf == Decimal(nssf)
    assert r.shif == Decimal(shif)
    assert r.housing_levy == Decimal(levy)
    assert r.taxable_pay == Decimal(taxable)
    assert r.tax_before_relief == Decimal(tax_before)
    assert r.paye == Decimal(paye)


@pytest.mark.parametrize(
    "taxable,expected_tax",
    [
        ("0", "0.00"),
        ("24000", "2400.00"),          # exactly top of 10% band
        ("24000.01", "2400.00"),       # 1 cent into 25%: 2400.0025 -> 2400.00
        ("32333", "4483.25"),          # exactly top of 25% band
        ("500000", "144783.35"),       # exactly top of 30% band
        ("800000", "242283.35"),       # exactly top of 32.5% band
        ("800001", "242283.70"),       # 1 KES at 35%
    ],
)
def test_band_boundaries(taxable, expected_tax):
    assert _tax_on_taxable(Decimal(taxable)) == Decimal(expected_tax)


def test_shif_minimum_applies_below_crossover():
    # 2.75% of 5,000 = 137.50 < 300 minimum.
    assert calculate_paye(Decimal("5000")).shif == Decimal("300.00")


def test_nssf_cap_applies_above_72000():
    assert calculate_paye(Decimal("72000")).nssf == Decimal("4320.00")
    assert calculate_paye(Decimal("200000")).nssf == Decimal("4320.00")


def test_paye_never_below_zero_after_relief():
    assert calculate_paye(Decimal("10000")).paye == Decimal("0.00")


def test_taxable_pay_never_below_zero():
    # Tiny gross: deductions (SHIF min 300) exceed gross.
    r = calculate_paye(Decimal("100"))
    assert r.taxable_pay == Decimal("0.00")
    assert r.paye == Decimal("0.00")


def test_half_up_rounding():
    # 1.5% of 33333 = 499.995 -> 500.00 half-up (float would risk 499.99).
    assert calculate_paye(Decimal("33333")).housing_levy == Decimal("500.00")
