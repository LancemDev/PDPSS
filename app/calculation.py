"""Monthly PAYE calculation. Pure function: Decimal in, breakdown out."""

from dataclasses import dataclass
from decimal import Decimal

from app.tax_rules import (
    HOUSING_LEVY_RATE,
    NSSF_CAP,
    NSSF_RATE,
    PERSONAL_RELIEF,
    SHIF_MINIMUM,
    SHIF_RATE,
    TAX_BANDS,
    round2,
)


@dataclass(frozen=True)
class PayeBreakdown:
    gross_salary: Decimal
    nssf: Decimal
    shif: Decimal
    housing_levy: Decimal
    taxable_pay: Decimal
    tax_before_relief: Decimal
    paye: Decimal


def _tax_on_taxable(taxable_pay: Decimal) -> Decimal:
    """Apply marginal bands to taxable pay."""
    remaining = taxable_pay
    tax = Decimal("0")
    for width, rate in TAX_BANDS:
        if remaining <= 0:
            break
        in_band = remaining if width is None else min(remaining, width)
        tax += in_band * rate
        remaining -= in_band
    return round2(tax)


def calculate_paye(gross_salary: Decimal) -> PayeBreakdown:
    """Calculate deductions and PAYE for one month.

    Order is deliberate and matches the brief's worked examples:
    round each deduction to cents first, derive taxable pay from the
    rounded deductions, then bands, then relief (floored at zero).
    """
    gross = round2(gross_salary)
    nssf = min(round2(gross * NSSF_RATE), NSSF_CAP)
    shif = max(round2(gross * SHIF_RATE), SHIF_MINIMUM)
    housing_levy = round2(gross * HOUSING_LEVY_RATE)

    taxable_pay = max(gross - nssf - shif - housing_levy, Decimal("0"))
    taxable_pay = round2(taxable_pay)

    tax_before_relief = _tax_on_taxable(taxable_pay)
    paye = round2(max(tax_before_relief - PERSONAL_RELIEF, Decimal("0")))

    return PayeBreakdown(
        gross_salary=gross,
        nssf=nssf,
        shif=shif,
        housing_levy=housing_levy,
        taxable_pay=taxable_pay,
        tax_before_relief=tax_before_relief,
        paye=paye,
    )
