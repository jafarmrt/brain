"""Data sources. Each returns a pandas DataFrame with the contract's columns.

The rest of the pipeline does not know where the data came from, so moving
from Excel to Rahkaran changes nothing downstream. The Rahkaran source is in
`ingest/rahkaran.py`.

A source that knows it delivers every line of a period sets `window` to its
first and last day; «جایگزینی کامل بازه» then covers exactly that period.
"""

import pandas as pd

from core.normalize import normalize_text

from .contract import BY_SOURCE, check_columns


def canonical(frame):
    """Rename source headers to canonical field names and drop the rest."""
    rename = {}
    for header in frame.columns:
        column = BY_SOURCE.get(normalize_text(header))
        if column:
            rename[header] = column.field
    frame = frame.rename(columns=rename)
    keep = [c for c in frame.columns if c in {col.field for col in BY_SOURCE.values()}]
    return frame[keep]


class ExcelSource:
    """A sales export saved as .xlsx (first sheet)."""

    name = "excel"
    window = None

    def __init__(self, path):
        self.path = path

    def read(self):
        frame = pd.read_excel(self.path, dtype=object)
        frame.columns = [normalize_text(c) or "" for c in frame.columns]
        check_columns(frame.columns)
        return canonical(frame)


class DataFrameSource:
    """Already-loaded rows (synthetic data, tests)."""

    name = "synthetic"
    window = None

    def __init__(self, frame):
        self.frame = frame

    def read(self):
        frame = self.frame.copy()
        frame.columns = [normalize_text(c) or "" for c in frame.columns]
        check_columns(frame.columns)
        return canonical(frame)
