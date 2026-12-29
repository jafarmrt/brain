"""Helpers for tests: build small sales frames with the export's headers."""

import itertools

import pandas as pd

_ids = itertools.count(1)


def line(**overrides):
    """One invoice line with sensible defaults; override any header by field name."""
    n = next(_ids)
    values = {
        "line_id": f"T-{n}", "doc_type": "فاکتور", "invoice_no": f"INV-{n}", "date": "1404/05/10",
        "product_code": "P1", "product_name": "پارکت نمونه", "level0": "محصولات وارداتی", "level1": "کف",
        "level2": "پارکت", "product_status": "Continue", "uom": "متر مربع", "conv_factor": None,
        "qty": 10, "qty2": 10, "unit_price": 100, "gross": 1000, "additions": 90, "deductions": 100,
        "net": 990, "net_ex_tax": 900, "unit_cost": None, "customer_code": "C1", "customer_name": "مشتری نمونه",
        "customer_since": 1400, "city": "تهران", "agent": "واسط یک", "org": "تهران", "channel": "پروژه",
        "section": "مسکونی", "sales_group": "مسکونی",
    }
    values.update(overrides)
    return values


HEADERS = {
    "line_id": "UniqueID", "doc_type": "نوع سند", "invoice_no": "شماره سند سال", "date": "تاریخ",
    "product_code": "کد کالا", "product_name": "نام کالا", "level0": "سطح صفر", "level1": "سطح یک",
    "level2": "سطح دو", "product_status": "ConType", "uom": "واحد سنجش", "conv_factor": "ضریب تبدیل",
    "qty": "مقدار", "qty2": "مقدار 2", "unit_price": "فی", "gross": "ناخالص ریالی", "additions": "اضافات",
    "deductions": "کسورات", "net": "خالص ریالی", "net_ex_tax": "خالص بدون مالیات", "unit_cost": "فی بهای تمام شده",
    "customer_code": "کد تفصیلی", "customer_name": "نام مشتری", "customer_since": "سال معرفی مشتری",
    "city": "شهر", "agent": "واسط فروش", "org": "سازمان فروش", "channel": "کانال فروش", "section": "بخش فروش",
    "sales_group": "گروه فروش",
}


def frame(*lines):
    return pd.DataFrame([{HEADERS[k]: v for k, v in item.items()} for item in lines])


def refund(amount, date, **overrides):
    """A return whose net excl. tax is −`amount`."""
    return line(**{"doc_type": "فاکتور برگشتی", "date": date, "gross": -amount, "additions": 0, "deductions": 0,
                   "net": -amount, "net_ex_tax": -amount, "qty": -1, "qty2": -1, **overrides})


def sale(amount, date, **overrides):
    """A sale whose net excl. tax is `amount`."""
    return line(date=date, gross=amount, additions=0, deductions=0, net=amount, net_ex_tax=amount, **overrides)
