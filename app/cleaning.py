"""Cleaning (fix what's safely fixable) + validation for one CSV row.

Cleaning never guesses: anything it cannot parse unambiguously becomes a
validation reason and the row is rejected with its line number preserved.
Input rows are dicts with canonical keys: pin, gross_salary, period.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

PIN_RE = re.compile(r"^[AP][0-9]{9}[A-Z]$")

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


@dataclass
class CleanedRow:
    line_number: int
    raw: dict
    pin: str | None = None
    gross_salary: Decimal | None = None
    period: str | None = None  # normalised YYYY-MM when parseable
    reasons: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.reasons


def normalize_pin(raw: object) -> str:
    """Trim, drop inner spaces/hyphens, uppercase. Validity checked later."""
    if raw is None:
        return ""
    return re.sub(r"[\s-]", "", str(raw).strip()).upper()


def parse_gross(raw: object) -> Decimal:
    """Parse amounts like 'KES 62,000', ' 62000.00 ', '62,000'.

    Raises ValueError with a stable reason code.
    """
    if raw is None or str(raw).strip() == "":
        raise ValueError("MISSING_GROSS")
    text = str(raw).strip()
    text = re.sub(r"(?i)KES|KSH", "", text)
    text = text.replace(",", "").replace(" ", "").replace("_", "")
    if text == "" or text in {"-", "+"}:
        raise ValueError("GROSS_NOT_A_NUMBER")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("GROSS_NOT_A_NUMBER") from None
    if value <= 0:
        raise ValueError("GROSS_NOT_POSITIVE")
    return value


def normalize_period(raw: object) -> str:
    """Normalise a period to YYYY-MM. Accepted: 2026-09, 09/2026,
    9/2026, Aug 2026, August 2026, Aug-2026. Raises ValueError otherwise."""
    if raw is None or str(raw).strip() == "":
        raise ValueError("MISSING_PERIOD")
    text = str(raw).strip()

    m = re.fullmatch(r"(\d{4})-(\d{1,2})", text)          # 2026-09
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        return _fmt(year, month)

    m = re.fullmatch(r"(\d{1,2})[/-](\d{4})", text)       # 09/2026
    if m:
        month, year = int(m.group(1)), int(m.group(2))
        return _fmt(year, month)

    m = re.fullmatch(r"([A-Za-z]+)[\s\-/](\d{4})", text)  # Aug 2026
    if m and m.group(1).lower() in _MONTHS:
        return _fmt(int(m.group(2)), _MONTHS[m.group(1).lower()])

    raise ValueError("PERIOD_UNRECOGNISED_FORMAT")


def _fmt(year: int, month: int) -> str:
    if not 1 <= month <= 12:
        raise ValueError("INVALID_MONTH")
    return f"{year:04d}-{month:02d}"


def clean_and_validate_row(line_number: int, raw: dict) -> CleanedRow:
    """Clean one row and collect every validation reason (no silent drops)."""
    row = CleanedRow(line_number=line_number, raw=dict(raw))

    pin = normalize_pin(raw.get("pin"))
    row.pin = pin or None
    if not pin:
        row.reasons.append("MISSING_PIN")
    elif not PIN_RE.match(pin):
        row.reasons.append(f"INVALID_PIN:{pin}")

    try:
        row.gross_salary = parse_gross(raw.get("gross_salary"))
    except ValueError as exc:
        row.reasons.append(str(exc))

    try:
        row.period = normalize_period(raw.get("period"))
        if not row.period.startswith("2026-"):
            row.reasons.append(f"PERIOD_NOT_IN_2026:{row.period}")
    except ValueError as exc:
        row.reasons.append(str(exc))

    return row
