from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

EMAIL_RE: Final[re.Pattern[str]] = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
PHONE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)(?:\+?61[\s-]?|0)(?:[2-478](?:[\s-]?\d){8}|4(?:[\s-]?\d){8})(?!\d)"
)
BSB_ACCOUNT_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:BSB[:\s-]*)?(?P<bsb>\d{3}-?\d{3})\b(?:\s*(?:ACC(?:OUNT)?|A/C)?[:\s-]*)?"
    r"(?P<acct>\d{6,10})\b",
    re.IGNORECASE,
)
BSB_ONLY_RE: Final[re.Pattern[str]] = re.compile(
    r"\bBSB[:\s-]*(?P<bsb>\d{3}-?\d{3})\b",
    re.IGNORECASE,
)
DIGIT_RUN_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\d)(\d[ \-]?){12,19}(?!\d)")
TFN_LABELLED_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:TFN|tax\s*file(?:\s*number)?)[:\s-]*(\d{3}\s?\d{3}\s?\d{2,3})\b",
    re.IGNORECASE,
)
TFN_BARE_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\d)(\d{3}\s?\d{3}\s?\d{2,3})(?!\d)")

TFN_WEIGHTS_9: Final[tuple[int, ...]] = (1, 4, 3, 7, 5, 8, 6, 9, 10)
TFN_WEIGHTS_8: Final[tuple[int, ...]] = (10, 7, 8, 4, 6, 3, 5, 1)


@dataclass(frozen=True)
class RedactionResult:
    text: str
    classes: tuple[str, ...]
    replacements: int


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def luhn_ok(number: str) -> bool:
    digits = _digits(number)
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse = digits[::-1]
    for index, char in enumerate(reverse):
        n = int(char)
        if index % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def tfn_ok(number: str) -> bool:
    digits = _digits(number)
    if len(digits) == 9:
        weights = TFN_WEIGHTS_9
    elif len(digits) == 8:
        weights = TFN_WEIGHTS_8
    else:
        return False
    total = sum(int(d) * w for d, w in zip(digits, weights, strict=True))
    return total % 11 == 0


def _replace(pattern: re.Pattern[str], text: str, token: str) -> tuple[str, int]:
    count = 0

    def _sub(_match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return token

    return pattern.sub(_sub, text), count


def redact_pii(text: str) -> RedactionResult:
    """Deterministic redaction. Order is PAN, TFN, BSB/account, email, phone."""
    classes: list[str] = []
    replacements = 0
    working = text

    def mark(label: str, n: int) -> None:
        nonlocal replacements
        if n:
            classes.append(label)
            replacements += n

    pan_count = 0

    def _pan(match: re.Match[str]) -> str:
        nonlocal pan_count
        raw = match.group(0)
        if luhn_ok(raw):
            pan_count += 1
            return "[REDACTED_PAN]"
        return raw

    working = DIGIT_RUN_RE.sub(_pan, working)
    mark("PAN", pan_count)

    tfn_count = 0

    def _tfn_labelled(match: re.Match[str]) -> str:
        nonlocal tfn_count
        tfn_count += 1
        return "[REDACTED_TFN]"

    working = TFN_LABELLED_RE.sub(_tfn_labelled, working)

    def _tfn_bare(match: re.Match[str]) -> str:
        nonlocal tfn_count
        raw = match.group(0)
        if tfn_ok(raw):
            tfn_count += 1
            return "[REDACTED_TFN]"
        return raw

    working = TFN_BARE_RE.sub(_tfn_bare, working)
    mark("TFN", tfn_count)

    bsb_count = 0

    def _bsb_acct(match: re.Match[str]) -> str:
        nonlocal bsb_count
        bsb_count += 1
        return "[REDACTED_BSB_ACCOUNT]"

    working = BSB_ACCOUNT_RE.sub(_bsb_acct, working)
    working, labelled_bsb = _replace(BSB_ONLY_RE, working, "[REDACTED_BSB]")
    mark("BSB_ACCOUNT", bsb_count + labelled_bsb)

    working, email_n = _replace(EMAIL_RE, working, "[REDACTED_EMAIL]")
    mark("EMAIL", email_n)

    working, phone_n = _replace(PHONE_RE, working, "[REDACTED_PHONE]")
    mark("PHONE", phone_n)

    return RedactionResult(text=working, classes=tuple(classes), replacements=replacements)


def contains_raw_pii(text: str) -> bool:
    probe = redact_pii(text)
    return probe.replacements > 0
