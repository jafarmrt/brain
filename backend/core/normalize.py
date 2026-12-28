"""Text normalisation applied to every value that enters the warehouse.

Rahkaran exports mix Arabic and Persian letters («نمايندگي» / «نمایندگی»),
Persian and Latin digits, and inconsistent spacing («رول 5/20مترمربع» /
«رول 5/20 مترمربع»). Without one canonical form the same value is counted as
two. Rules that cannot be expressed here (two spellings of one customer) live
in the admin-editable `core.ValueAlias` table.
"""

import math
import re

_INVISIBLE = [
    0x200D,  # zero-width joiner
    0x200E, 0x200F, 0x061C,  # direction marks
    *range(0x202A, 0x202F),  # embedding / override controls
    *range(0x2066, 0x206A),  # isolate controls
    0xFEFF,  # byte-order mark
    0x0640,  # tatweel
]

_CHAR_MAP = str.maketrans(
    {
        "\u064a": "\u06cc",  # Arabic yeh
        "\u0649": "\u06cc",  # alef maksura
        "\u0643": "\u06a9",  # Arabic kaf
        "\u00a0": " ",  # no-break space
        # The source writes the same word with a half-space, a space or both;
        # a plain space is the one canonical form.
        "\u200c": " ",
        **{chr(code): None for code in _INVISIBLE},
        **{chr(0x06F0 + i): str(i) for i in range(10)},  # Persian digits
        **{chr(0x0660 + i): str(i) for i in range(10)},  # Arabic-Indic digits
    }
)

_PERSIAN_LETTER = "ء-يپچژکگی"
_DIGIT_THEN_LETTER = re.compile(rf"(\d)([{_PERSIAN_LETTER}])")
_LETTER_THEN_DIGIT = re.compile(rf"([{_PERSIAN_LETTER}])(\d)")
_SPACES = re.compile(r"\s+")


def is_missing(value):
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    try:  # pandas NA / NaT
        import pandas as pd

        return bool(pd.isna(value)) if not isinstance(value, (list, tuple, dict)) else False
    except (ImportError, TypeError, ValueError):
        return False


def normalize_text(value):
    """Canonical form of a free-text value; returns None for blank input."""
    if is_missing(value):
        return None
    text = str(value).translate(_CHAR_MAP)
    text = _DIGIT_THEN_LETTER.sub(r"\1 \2", text)
    text = _LETTER_THEN_DIGIT.sub(r"\1 \2", text)
    text = _SPACES.sub(" ", text).strip()
    return text or None


def normalize_code(value):
    """Canonical form of a code (product code, invoice number, line id)."""
    if is_missing(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).translate(_CHAR_MAP).strip()
    text = _SPACES.sub("", text)
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".")[0]
    return text or None


_NUMBER_CHARS = str.maketrans(
    {
        "\u066c": ",", "\u060c": ",", "'": ",", " ": None,  # thousands separators
        "\u066b": ".",  # Persian decimal separator
        "\u2212": "-",  # minus sign
    }
)


def parse_number(value):
    """A number from a cell that may be text; raises ValueError if it is not one.

    Accepts Persian digits, thousands separators, a trailing minus and
    accounting-style negatives in parentheses. Returns None for blank input.
    """
    if is_missing(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"not a number: {value!r}")
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).translate(_CHAR_MAP).translate(_NUMBER_CHARS).strip()
        if text in ("", "-"):
            return None
        negative = False
        if text.startswith("(") and text.endswith(")"):
            text, negative = text[1:-1], True
        elif text.endswith("-"):
            text, negative = text[:-1], True
        if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", text):
            text = text.replace(",", "")
        if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", text):
            raise ValueError(f"not a number: {value!r}")
        number = -float(text) if negative else float(text)
    if not math.isfinite(number):
        raise ValueError(f"not a number: {value!r}")
    return number
