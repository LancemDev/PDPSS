"""Single source of truth for the simplified PAYE rules in the brief.

Rates are exercise-only (not current Kenyan law). Keeping them as data here
means a rate/band change is a one-file edit, including for the live
interview change.
"""

from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")

NSSF_RATE = Decimal("0.06")
NSSF_CAP = Decimal("4320")

SHIF_RATE = Decimal("0.0275")
SHIF_MINIMUM = Decimal("300")

HOUSING_LEVY_RATE = Decimal("0.015")

PERSONAL_RELIEF = Decimal("2400")

# (width_of_band, marginal_rate); last band width is None = everything above.
# Boundaries on taxable pay: 24,000 / 32,333 / 500,000 / 800,000.
TAX_BANDS: tuple[tuple[Decimal | None, Decimal], ...] = (
    (Decimal("24000"), Decimal("0.10")),
    (Decimal("8333"), Decimal("0.25")),
    (Decimal("467667"), Decimal("0.30")),
    (Decimal("300000"), Decimal("0.325")),
    (None, Decimal("0.35")),
)


def round2(value: Decimal) -> Decimal:
    """Round to cents, half-up (brief requirement; never float)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)
