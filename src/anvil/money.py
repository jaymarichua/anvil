from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Final

# ISO-4217 minor-unit exponents for currencies used by the treasury blueprint.
ISO4217_EXPONENT: Final[dict[str, int]] = {
    "AUD": 2,
    "NZD": 2,
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "SGD": 2,
    "HKD": 2,
    "JPY": 0,
    "KRW": 0,
    "BHD": 3,
    "KWD": 3,
    "OMR": 3,
}

# Indicative Sydney-book mid rates quoted as units of quote currency per 1 AUD.
AUD_MID: Final[dict[str, Decimal]] = {
    "AUD": Decimal("1"),
    "USD": Decimal("0.6600"),
    "NZD": Decimal("1.0900"),
    "EUR": Decimal("0.6100"),
    "GBP": Decimal("0.5200"),
    "SGD": Decimal("0.8800"),
    "HKD": Decimal("5.1500"),
    "JPY": Decimal("98.50"),
}


class MoneyError(ValueError):
    """Raised when a monetary value fails ISO-4217 or sign checks."""


def parse_currency(code: object) -> str:
    if not isinstance(code, str):
        raise MoneyError("currency must be an ISO-4217 alphabetic code")
    normalised = code.strip().upper()
    if normalised not in ISO4217_EXPONENT:
        raise MoneyError(f"unsupported or invalid ISO-4217 currency: {code!r}")
    return normalised


def parse_amount(value: object, currency: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise MoneyError("amount must be a decimal string or integer")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MoneyError(f"amount is not a valid decimal: {value!r}") from exc
    if not amount.is_finite():
        raise MoneyError("amount must be finite")
    if amount <= 0:
        raise MoneyError("amount must be strictly positive")
    exponent = ISO4217_EXPONENT[currency]
    quantum = Decimal("1").scaleb(-exponent)
    quantized = amount.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized != amount:
        raise MoneyError(
            f"{currency} amount {amount} exceeds ISO-4217 minor unit 10^-{exponent}"
        )
    return quantized


def to_aud(amount: Decimal, currency: str) -> Decimal:
    rate = AUD_MID[currency]
    return (amount / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def slippage_bps(locked_rate: Decimal, candidate_rate: Decimal) -> Decimal:
    if locked_rate <= 0 or candidate_rate <= 0:
        raise MoneyError("FX rates must be strictly positive")
    delta = abs(candidate_rate - locked_rate) / locked_rate
    return (delta * Decimal("10000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def format_amount(amount: Decimal, currency: str) -> str:
    exponent = ISO4217_EXPONENT[currency]
    quantum = Decimal("1").scaleb(-exponent)
    return f"{amount.quantize(quantum, rounding=ROUND_HALF_EVEN)} {currency}"
