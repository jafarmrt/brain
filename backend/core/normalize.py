"""Text normalisation applied to every value that enters the warehouse.

Rahkaran exports mix Arabic and Persian letters («نمايندگي» / «نمایندگی»),
Persian and Latin digits, and inconsistent spacing («رول 5/20مترمربع» /
«رول 5/20 مترمربع»). Without one canonical form the same value is counted as
two. Rules that cannot be expressed here (two spellings of one customer) live
in the admin-editable `core.ValueAlias` table.
"""

import math
import re

_CHAR_MAP = str.maketrans(
    {
        "ي": "ی",  # Arabic yeh
        "ى": "ی",  # alef maksura
        "ك": "ک",  # Arabic kaf
        "ـ": None,  # tatweel
        " ": " ",  # no-break space
        "‏": None,  # RLM
        "‎": None,  # LRM
        "﻿": None,  # BOM
        **{chr(0x06F0 + i): str(i) for i in range(10)},  # Persian digits
        **{chr(0x0660 + i): str(i) for i in range(10)},  # Arabic-Indic digits
    }
)

_PERSIAN_LETTER = "ء-يپچژکگی"
_DIGIT_THEN_LETTER = re.compile(rf"(\d)([{_PERSIAN_LETTER}])")
_LETTER_THEN_DIGIT = re.compile(rf"([{_PERSIAN_LETTER}])(\d)")
_ZWNJ_RUN = re.compile(r"\s*‌[\s‌]*")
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
    text = _ZWNJ_RUN.sub("‌", text)
    text = _DIGIT_THEN_LETTER.sub(r"\1 \2", text)
    text = _LETTER_THEN_DIGIT.sub(r"\1 \2", text)
    text = _SPACES.sub(" ", text).strip(" ‌")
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
