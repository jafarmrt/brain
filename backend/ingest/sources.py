"""Data sources. Each returns a pandas DataFrame with the contract's columns.

The rest of the pipeline does not know where the data came from, so moving
from Excel to Rahkaran changes nothing downstream.
"""

import pandas as pd

from core.normalize import normalize_text

from .contract import BY_SOURCE, check_columns


def _canonical(frame):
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

    def __init__(self, path):
        self.path = path

    def read(self):
        frame = pd.read_excel(self.path, dtype=object)
        frame.columns = [normalize_text(c) or "" for c in frame.columns]
        check_columns(frame.columns)
        return _canonical(frame)


class DataFrameSource:
    """Already-loaded rows (synthetic data, tests)."""

    name = "synthetic"

    def __init__(self, frame):
        self.frame = frame

    def read(self):
        frame = self.frame.copy()
        frame.columns = [normalize_text(c) or "" for c in frame.columns]
        check_columns(frame.columns)
        return _canonical(frame)


class RahkaranSource:
    """Read-only SQL view(s) on the Rahkaran database.

    Waiting on: the view name(s) and column list, SQL Server version, and a
    read-only login (see docs/roadmap.md, phase 3). The view must expose the
    contract's columns under the same names, so `read()` will be one SELECT
    with a date window.
    """

    name = "rahkaran"

    def __init__(self, connection_string, view_name, date_from=None):
        self.connection_string = connection_string
        self.view_name = view_name
        self.date_from = date_from

    def read(self):
        raise NotImplementedError("اتصال به راهکاران در فاز ۳ پیاده می‌شود (منتظر مشخصات view).")
