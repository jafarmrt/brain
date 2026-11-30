"""Synthetic sales data with the same columns and quirks as the real export.

Every name and number here is invented. Development, tests and demos use this
data; the real export only ever goes into the app on the company server.
The generator deliberately reproduces the real data's problems (Arabic
yeh/kaf, rolls without a conversion factor, sparse cost price) so the
cleaning and data-quality code is exercised.
"""

import numpy as np
import pandas as pd

from core import jalali

ORGS = {"تهران": 0.72, "اصفهان": 0.17, "تبریز": 0.11}
CHANNELS = {
    "تهران": {"پروژه": 0.45, "نمایندگی": 0.33, "شوروم": 0.14, "فروش آنلاین": 0.08},
    "اصفهان": {"پروژه": 0.55, "نمایندگی": 0.45},
    "تبریز": {"پروژه": 0.5, "نمایندگی": 0.5},
}
SECTIONS = {
    "پروژه": {"اداری تجاری": 0.45, "مسکونی": 0.4, "هتلی": 0.15},
    "نمایندگی": {"عامل": 0.5, "نماینده": 0.5},
    "شوروم": {"شوروم": 1.0},
    "فروش آنلاین": {"فروش آنلاین": 1.0},
    "خدمات": {"اداری تجاری": 0.4, "مسکونی": 0.45, "هتلی": 0.1, "شوروم": 0.05},
}
DISCOUNT = {"پروژه": (0.04, 0.15), "نمایندگی": (0.10, 0.25), "شوروم": (0.0, 0.05),
            "فروش آنلاین": (0.0, 0.08), "خدمات": (0.0, 0.05)}
CITIES = {
    "تهران": ["تهران", "کرج", "قم", "رشت", "ساری", "قزوین", "کیش"],
    "اصفهان": ["اصفهان", "کاشان", "یزد", "شهرکرد"],
    "تبریز": ["تبریز", "ارومیه", "اردبیل", "زنجان"],
}
SEASONALITY = [0.55, 0.85, 0.95, 0.95, 0.9, 0.9, 1.0, 1.05, 1.1, 1.1, 1.15, 1.4]

# (level0, level1, level2, unit, factor, base price per unit in rials, share)
CATALOGUE = [
    ("محصولات وارداتی", "دیوار", "کاغذ دیواری رولی", "رول 5/32 مترمربع", 5.32, 9_000_000, 0.30),
    ("محصولات وارداتی", "دیوار", "کاغذ دیواری عریض", "رول 10/60 مترمربع", 10.6, 16_000_000, 0.10),
    ("محصولات داخلی", "دیوار", "دیوارپوش", "رول", None, 6_000_000, 0.03),
    ("محصولات وارداتی", "کف", "پارکت لمینت", "متر مربع", None, 1_500_000, 0.18),
    ("محصولات وارداتی", "کف", "کفپوش SPC", "متر مربع", None, 1_800_000, 0.12),
    ("محصولات داخلی", "کف", "موکت رولی", "متر مربع", None, 800_000, 0.12),
    ("محصولات داخلی", "متعلقات", "قرنیز", "مترطول", None, 300_000, 0.09),
    ("محصولات داخلی", "متعلقات", "چسب", "کیلو گرم", None, 200_000, 0.06),
]
SERVICES = [
    ("خدمات نصب کاغذ دیواری", "متر مربع", 120_000),
    ("خدمات نصب کفپوش", "متر مربع", 150_000),
    ("هزینه حمل", "عدد", 2_000_000),
]
FIRST = ["علی", "مریم", "رضا", "زهرا", "حسین", "سارا", "محمد", "نرگس", "امیر", "لیلا", "مهدی", "نسرین", "پویا", "الهام", "کاوه"]
LAST = ["احمدی", "کریمی", "رضایی", "موسوی", "حسینی", "جعفری", "صادقی", "نوری", "کاظمی", "یوسفی", "رحیمی", "فرهادی", "شریفی", "قاسمی"]
COMPANY = ["ساختمانی", "معماری", "دکوراسیون", "عمران", "طراحی داخلی", "هتل", "اداره کل"]
WORDS = ["آرمان", "پارس", "نوین", "سپهر", "آینده", "البرز", "کوثر", "مهرگان", "آبان", "تابان"]


def _pick(rng, weights):
    keys = list(weights)
    p = np.array([weights[k] for k in keys], dtype=float)
    return keys[rng.choice(len(keys), p=p / p.sum())]


def _person(rng):
    return f"{FIRST[rng.integers(len(FIRST))]} {LAST[rng.integers(len(LAST))]}"


def _products(rng, per_line=6):
    products, code = [], 1000
    for level0, level1, level2, unit, factor, price, share in CATALOGUE:
        for b in range(per_line):
            code += 1
            brand = f"BRAND-{chr(65 + b % 5)}"
            collection = f"COLL-{code % 97:02d}"
            products.append({
                "code": str(code), "name": f"{level2} {collection} کد {code}",
                "levels": [level0, level1, level2, brand, collection, None],
                "unit": unit, "factor": factor, "price": price * rng.uniform(0.7, 1.5),
                "weight": share / per_line, "active": rng.random() > 0.2,
            })
    services = []
    for name, unit, price in SERVICES:
        code += 1
        services.append({
            "code": f"S{code}", "name": name, "levels": ["هزینه ها و خدمات", None, None, None, None, None],
            "unit": unit, "factor": None, "price": price, "weight": 1, "active": True,
        })
    return products, services


def _customers(rng, count, first_year, agents_by_org):
    customers = []
    for i in range(count):
        org = _pick(rng, ORGS)
        channel = _pick(rng, CHANNELS[org])
        if rng.random() < 0.6:
            name = _person(rng)
        else:
            name = f"{COMPANY[rng.integers(len(COMPANY))]} {WORDS[rng.integers(len(WORDS))]} {WORDS[rng.integers(len(WORDS))]}"
        since = int(first_year + min(rng.exponential(5), 14))
        customers.append({
            "code": str(200000 + i), "name": name, "since": since,
            "org": org, "channel": channel, "section": _pick(rng, SECTIONS[channel]),
            "city": CITIES[org][rng.integers(len(CITIES[org]))],
            "agent": agents_by_org[org][rng.integers(len(agents_by_org[org]))],
            "loyalty": rng.uniform(0.3, 1.0), "churn": since + int(rng.integers(2, 20)),
        })
    return customers


def _sales_area(org, channel):
    """The redundant «حوزه فروش» column, with the Arabic letters seen in real data."""
    if channel == "خدمات":
        return None
    if org != "تهران":
        return f"دفتر {org}"
    return {"نمایندگی": "نمايندگي", "فروش آنلاین": "فروش آنلاين"}.get(channel, channel)


def generate(first_year=1391, end="1405/08/25", invoices_per_year=1500, customers=900,
             cost_coverage=0.06, service_share=0.12, return_rate=0.03, seed=7):
    rng = np.random.default_rng(seed)
    end_date = jalali.parse(end)
    agents_by_org = {org: [_person(rng) for _ in range(n)] for org, n in (("تهران", 10), ("اصفهان", 4), ("تبریز", 4))}
    products, services = _products(rng)
    product_p = np.array([p["weight"] for p in products]) / sum(p["weight"] for p in products)
    people = _customers(rng, customers, first_year, agents_by_org)

    rows = []
    price_index = 1.0
    for year in range(first_year, end_date.year + 1):
        if year > first_year:
            price_index *= 1 + rng.uniform(0.12, 0.45)
        vat = 0.09 if year < 1402 else 0.10
        volume = invoices_per_year * (1.03 ** (year - first_year))
        active = [c for c in people if c["since"] <= year < c["churn"]] or people
        weights = np.array([c["loyalty"] for c in active])
        line_no = 0
        last_month = end_date.month if year == end_date.year else 12
        for month in range(1, last_month + 1):
            days = jalali.month_length(year, month)
            if year == end_date.year and month == end_date.month:
                days = end_date.day
            n_invoices = rng.poisson(volume / 12 * SEASONALITY[month - 1] * days / jalali.month_length(year, month))
            for inv in range(n_invoices):
                customer = active[rng.choice(len(active), p=weights / weights.sum())]
                is_service = rng.random() < service_share and customer["channel"] in ("پروژه", "شوروم")
                channel = "خدمات" if is_service else customer["channel"]
                section = _pick(rng, SECTIONS["خدمات"]) if is_service else customer["section"]
                day = int(rng.integers(1, days + 1))
                date = f"{year}/{month:02d}/{day:02d}"
                invoice_no = f"F{year}-{line_no + 1}"
                low, high = DISCOUNT[channel]
                discount = rng.uniform(low, high)
                taxed = rng.random() < 0.92
                for _ in range(int(rng.integers(1, 5))):
                    line_no += 1
                    product = services[rng.integers(len(services))] if is_service else products[rng.choice(len(products), p=product_p)]
                    if product["unit"].startswith("رول"):
                        qty = float(rng.integers(2, 60))
                    elif product["unit"] == "عدد":
                        qty = float(rng.integers(1, 4))
                    else:
                        qty = round(float(rng.uniform(10, 400)) * (2.5 if channel == "پروژه" else 1), 2)
                    price = int(product["price"] * price_index * rng.uniform(0.95, 1.05))
                    gross = int(qty * price)
                    deductions = int(gross * discount)
                    additions = int((gross - deductions) * vat) if taxed else 0
                    net = gross + additions - deductions
                    rows.append({
                        "UniqueID": f"F{year}-{100000 + line_no}", "نوع سند": "فاكتور", "شماره سند سال": invoice_no,
                        "تاریخ": date, "سال": year, "ماه": month, "عنوان ماه": jalali.MONTH_NAMES[month - 1],
                        "کد کالا": product["code"], "نام کالا": product["name"],
                        **{f"سطح {name}": product["levels"][i] for i, name in enumerate(["صفر", "یک", "دو", "سه", "چهار", "پنج"])},
                        "ConType": "Continue" if product["active"] else "Discontinue",
                        "واحد سنجش": product["unit"], "ضریب تبدیل": product["factor"], "مقدار": qty,
                        "مقدار 2": qty * product["factor"] if product["factor"] else qty,
                        "فی": price, "ناخالص ریالی": gross, "اضافات": additions, "کسورات": deductions,
                        "خالص ریالی": net, "خالص بدون مالیات": gross - deductions,
                        "فی بهای تمام شده": (price * rng.uniform(0.55, 0.75)) if (not is_service and rng.random() < cost_coverage) else None,
                        "کد تفصیلی": customer["code"], "نام مشتری": customer["name"], "سال معرفی مشتری": customer["since"],
                        "شهر": customer["city"], "واسط فروش": customer["agent"], "آخرین واسط مشتری": customer["agent"],
                        "سازمان فروش": customer["org"], "کانال فروش": channel, "بخش فروش": section, "گروه فروش": section,
                        "حوزه فروش": _sales_area(customer["org"], channel),
                        "حوزه فروش اصلی": " - ".join(p for p in (customer["org"] if customer["org"] != "تهران" else None, channel, section) if p),
                        "مرکز فروش": "خدمات" if is_service else "فروش",
                        "نام انبار": "انبار خدمات" if is_service else f"انبار {customer['org']}",
                        "نام نصاب": _person(rng) if is_service else None,
                    })
                    if not is_service and rng.random() < return_rate:
                        share = rng.uniform(0.2, 1.0)
                        back = dict(rows[-1])
                        rqty = -max(1.0, round(qty * share, 2))
                        ratio = rqty / qty
                        line_no += 1
                        back.update({
                            "UniqueID": f"R{year}-{100000 + line_no}", "نوع سند": "فاكتور برگشتي",
                            "شماره سند سال": f"R{year}-{line_no}", "مقدار": rqty,
                            "مقدار 2": rqty * product["factor"] if product["factor"] else rqty,
                            **{k: int(rows[-1][k] * ratio) for k in ("ناخالص ریالی", "اضافات", "کسورات")},
                        })
                        back["خالص ریالی"] = back["ناخالص ریالی"] + back["اضافات"] - back["کسورات"]
                        back["خالص بدون مالیات"] = back["ناخالص ریالی"] - back["کسورات"]
                        rows.append(back)
    return pd.DataFrame(rows)
