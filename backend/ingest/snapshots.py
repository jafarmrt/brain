"""Load receivables and stock from Excel: the state on one day, all rows or none.

Unlike sales these are not documents with an id of their own, so a file
replaces what was loaded for the same day. Earlier days are kept; the reports
show the latest one.
"""

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd
from django.db import transaction

from core import jalali
from core.models import ValueAlias
from core.normalize import is_missing, normalize_code, normalize_text, parse_number
from warehouse.models import Receivable, StockItem

from .contract import RECEIVABLE_COLUMNS, STOCK_COLUMNS

MAX_ERRORS = 15
CHUNK = 2000


class SnapshotError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class Kind:
    """One sort of file: its columns, its table and which aliases apply to which field."""

    model: type
    columns: list
    aliases: dict
    whole: tuple  # amounts, stored in whole rials


KINDS = {
    "receivables": Kind(Receivable, RECEIVABLE_COLUMNS, {"name": "customer_name", "agent": "agent"}, ("balance",)),
    "stock": Kind(StockItem, STOCK_COLUMNS,
                  {"name": "product_name", "uom": "uom", **{f"level{i}": "level" for i in range(5)}}, ("value",)),
}


@dataclass
class Result:
    loaded: int
    replaced: int  # rows of the same day that were there before


def _rows(path, kind):
    frame = pd.read_excel(path, dtype=object)
    by_header = {normalize_text(c.source): c for c in kind.columns}
    found = {}
    for header in frame.columns:
        column = by_header.get(normalize_text(header))
        if column is None:
            continue
        if column.field in found:
            raise SnapshotError([f"دو ستون «{column.source}» در فایل هست."])
        found[column.field] = header
    missing = [c.source for c in kind.columns if c.required and c.field not in found]
    if missing:
        raise SnapshotError(["ستون‌های لازم در فایل نیست: " + "، ".join(missing)])
    columns = [c for c in kind.columns if c.field in found]
    for index, row in frame.dropna(how="all").iterrows():
        yield index + 2, columns, {c.field: row[found[c.field]] for c in columns}  # +2: header row, counting from 1


def _value(column, raw):
    if column.kind == "code":
        return normalize_code(raw)
    if column.kind == "text":
        return normalize_text(raw)
    if is_missing(raw) or normalize_text(raw) is None:
        return None
    return parse_number(raw) if column.kind == "number" else jalali.parse(raw).togregorian()


def import_snapshot(name, path, as_of):
    """Load one file as the state on `as_of` (a date); raises SnapshotError and then changes nothing."""
    kind = KINDS[name]
    aliases = defaultdict(dict)
    for alias in ValueAlias.objects.filter(field__in=set(kind.aliases.values())):
        aliases[alias.field][alias.raw_value] = alias.canonical_value
    errors, items = [], {}
    for line, columns, row in _rows(path, kind):
        values = {}
        for column in columns:
            try:
                value = _value(column, row[column.field])
            except ValueError:
                what = "عدد" if column.kind == "number" else "تاریخ شمسی"
                errors.append(f"ردیف {line}: «{column.source}» {what} نیست: {row[column.field]}")
                continue
            if value is None and column.required:
                errors.append(f"ردیف {line}: «{column.source}» خالی است.")
            if column.field in kind.aliases:
                value = aliases[kind.aliases[column.field]].get(value, value)
            if column.field in kind.whole and value is not None:
                value = round(value)
            if column.kind == "text":
                value = value or ""
            values[column.field] = value
        code = values.get("code")
        if code in items:
            errors.append(f"ردیف {line}: کد {code} در فایل تکراری است.")
        if code:
            items[code] = kind.model(as_of=as_of, **values)
    if not items and not errors:
        errors.append("هیچ ردیفی در فایل نبود.")
    if errors:
        more = len(errors) - MAX_ERRORS
        raise SnapshotError(errors[:MAX_ERRORS] + ([f"و {more} خطای دیگر."] if more > 0 else []))
    with transaction.atomic():
        replaced, _ = kind.model.objects.filter(as_of=as_of).delete()
        kind.model.objects.bulk_create(items.values(), batch_size=CHUNK)
    return Result(loaded=len(items), replaced=replaced)
