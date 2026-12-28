"""Read sales lines from one read-only SQL view on the Rahkaran database.

Nothing here knows Rahkaran's own tables. The view, written by the company's
IT, delivers the columns of `contract.py` under the same names; everything
else is configuration (docs/rahkaran-setup.md). Only SELECT is ever sent.
"""

import datetime
import logging
import re
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, fields

import pandas as pd
from django.conf import settings

from core import jalali
from core.normalize import normalize_text

from .contract import BY_FIELD, BY_SOURCE, ContractError, check_columns
from .sources import canonical

log = logging.getLogger(__name__)

ISOLATION_LEVELS = {"read committed", "snapshot", "read uncommitted"}
LOCK_TIMEOUT_MS = 30_000
LOGIN_TIMEOUT = 15
FETCH_ROWS = 20_000
TEXT_DATE = re.compile(r"^1[34]\d\d([/\-.])\d\d\1\d\d$")


class RahkaranError(ContractError):
    """A problem with the connection or the view, in words safe to show and store."""


# SQL Server and driver error numbers → what the admin should do about it.
# The server's own text can hold the server, database and user name, so it
# only goes to the server log.
ERRORS = {
    (18456, 18452, 18470, 18486, 18487, 18488): "نام کاربری، رمز یا نام پایگاه داده راهکاران پذیرفته نشد.",
    (4060, 916): "کاربر به پایگاه داده راهکاران دسترسی ندارد یا نام پایگاه داده اشتباه است.",
    (229, 230): "کاربر اجازه خواندن view فروش را ندارد.",
    (208,): "view فروش با نام تنظیم‌شده پیدا نشد.",
    (207, 4413, 4502): "view فروش ستونی را می‌خواهد که دیگر وجود ندارد؛ باید در راهکاران اصلاح شود.",
    (1222,): "پایگاه داده راهکاران مشغول بود و خواندن در زمان مجاز ممکن نشد.",
    (1205,): "خواندن به‌خاطر هم‌زمانی با کار دیگری در راهکاران قطع شد.",
    (3952,): "پایگاه داده راهکاران سطح جداسازی snapshot را فعال نکرده است.",
    (20002, 20009, 20047, 20006, 20004): "ارتباط با سرور راهکاران برقرار نشد یا قطع شد.",
    (20003,): "خواندن از راهکاران بیش از زمان مجاز طول کشید.",
    (245, 8114, 8117, 8115): "یکی از ستون‌های عددی یا تاریخ view مقداری دارد که عدد یا تاریخ نیست.",
}


def _error_number(exc):
    """The error number, wherever the driver put it in the exception's arguments."""
    args = exc.args
    while args and isinstance(args[0], tuple):
        args = args[0]
    return args[0] if args and isinstance(args[0], int) else None


@contextmanager
def _explained(errors):
    try:
        yield
    except errors as exc:
        log.warning("Rahkaran database error: %s", exc)
        number = _error_number(exc)
        for numbers, message in ERRORS.items():
            if number in numbers:
                raise RahkaranError(message) from None
        code = f" (کد {number})" if number else ""
        raise RahkaranError(f"خطای پایگاه داده راهکاران{code}. شرح کامل در گزارش سرور است.") from None


def configured():
    config = settings.RAHKARAN
    needed = ["view", "database"] + (["server", "user", "password"] if config["engine"] == "mssql" else [])
    return all(config[key] for key in needed)


def _quote(name):
    return "[" + name.replace("]", "]]") + "]"


def _quote_path(name):
    """schema.view (or database.schema.view), with or without brackets."""
    return ".".join(_quote(part.strip().removeprefix("[").removesuffix("]")) for part in name.split("."))


@dataclass
class Totals:
    """What is compared with Rahkaran, for a day or a month."""

    rows: int = 0
    qty: float = 0.0
    net: float = 0.0
    net_ex_tax: float = 0.0
    cost_rows: int = 0

    def add(self, other):
        for f in fields(self):
            setattr(self, f.name, getattr(self, f.name) + (getattr(other, f.name) or 0))


class SalesView:
    """An open connection to the view. Use `open_view()`."""

    def __init__(self, connection, view, *, errors, placeholder="%s", top="TOP 1 ", limit=""):
        self._connection = connection
        self._view = _quote_path(view)
        self._errors = errors
        self._placeholder = placeholder
        self._top, self._limit = top, limit
        self._columns = None
        self._date_format = None

    @contextmanager
    def _query(self, sql, params=()):
        with _explained(self._errors):
            cursor = self._connection.cursor()
            try:
                cursor.execute(sql, tuple(params))
                yield cursor
            finally:
                cursor.close()

    def headers(self):
        """Column names of the view, exactly as they are."""
        with self._query(f"SELECT * FROM {self._view} WHERE 1 = 0") as cursor:
            return [column[0] for column in cursor.description]

    def columns(self):
        """{contract field: the view's own column name}; fails if one is missing."""
        if self._columns is None:
            headers = self.headers()
            check_columns(headers)
            names = {normalize_text(header): header for header in headers}
            self._columns = {
                column.field: names[normalize_text(source)]
                for source, column in BY_SOURCE.items() if normalize_text(source) in names
            }
        return self._columns

    def _column(self, field):
        return _quote(self.columns()[field])

    def _day(self, day):
        """A Gregorian date in the form the view's date column uses."""
        if self._date_format is None:
            column = self._column("date")
            with self._query(f"SELECT {self._top}{column} FROM {self._view} WHERE {column} IS NOT NULL{self._limit}") as cursor:
                row = cursor.fetchone()
            sample = row[0] if row else "1400/01/01"
            if isinstance(sample, datetime.date):  # datetime.datetime is one too
                self._date_format = "date"
            elif match := TEXT_DATE.match(str(sample).strip()):
                self._date_format = "%Y{0}%m{0}%d".format(match[1])
            else:
                raise RahkaranError(
                    f"ستون «{BY_FIELD['date'].source}» در view باید تاریخ شمسی ده‌نویسه‌ای مثل 1405/08/25 "
                    "یا از نوع تاریخ باشد."
                )
        return day if self._date_format == "date" else jalali.parse(day).strftime(self._date_format)

    def read(self, first, last):
        """Every line dated first..last (Gregorian, inclusive), with the contract's columns."""
        fields_, names = zip(*self.columns().items())
        date = self._column("date")
        sql = (f"SELECT {', '.join(map(_quote, names))} FROM {self._view} "
               f"WHERE {date} >= {self._placeholder} AND {date} < {self._placeholder}")
        rows = []
        with self._query(sql, [self._day(first), self._day(last + datetime.timedelta(days=1))]) as cursor:
            while batch := cursor.fetchmany(FETCH_ROWS):
                rows.extend(batch)
        # As in ExcelSource, no guessing of types: ids must not become floats.
        return pd.DataFrame(rows, columns=[BY_FIELD[f].source for f in fields_], dtype=object)

    def daily_totals(self):
        """[(date as stored in the view, Totals)] over the whole history, summed by the server."""
        def total(field):
            return f"SUM(CAST({self._column(field)} AS float))"

        cost = f"COUNT(NULLIF({self._column('unit_cost')}, 0))" if "unit_cost" in self.columns() else "0"
        date = self._column("date")
        sql = (f"SELECT {date}, COUNT(*), {total('qty')}, {total('net')}, {total('net_ex_tax')}, {cost} "
               f"FROM {self._view} GROUP BY {date}")
        with self._query(sql) as cursor:
            return [(row[0], Totals(*(value or 0 for value in row[1:]))) for row in cursor.fetchall()]

    def counts(self, field):
        """[(value, rows)] of one column."""
        column = self._column(field)
        with self._query(f"SELECT {column}, COUNT(*) FROM {self._view} GROUP BY {column}") as cursor:
            return cursor.fetchall()

    def duplicate_ids(self):
        """How many ids appear on more than one row."""
        column = self._column("line_id")
        sql = (f"SELECT COUNT(*) FROM (SELECT {column} AS id FROM {self._view} "
               f"GROUP BY {column} HAVING COUNT(*) > 1) AS repeated")
        with self._query(sql) as cursor:
            return cursor.fetchone()[0]

    def server_facts(self):
        """(version, whether readers and writers block each other) of SQL Server."""
        with self._query(
            "SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(50)), CAST(SERVERPROPERTY('Edition') AS nvarchar(100)), "
            "(SELECT CAST(is_read_committed_snapshot_on AS int) FROM sys.databases WHERE name = DB_NAME())"
        ) as cursor:
            return cursor.fetchone()


def _connect_mssql(config):
    import pymssql

    isolation = config["isolation"].strip().lower()
    if isolation not in ISOLATION_LEVELS:
        raise RahkaranError("BRAIN_RAHKARAN_ISOLATION باید یکی از این‌ها باشد: " + "، ".join(sorted(ISOLATION_LEVELS)))
    options = {"tds_version": config["tds_version"]} if config["tds_version"] else {}
    with _explained(pymssql.Error):
        connection = pymssql.connect(
            server=config["server"], database=config["database"], user=config["user"], password=config["password"],
            timeout=int(config["timeout"]), login_timeout=LOGIN_TIMEOUT, appname="brain", read_only=True,
            encryption=config["encryption"], autocommit=True, **options,
        )
        with connection.cursor() as cursor:
            cursor.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation.upper()}")
            cursor.execute(f"SET LOCK_TIMEOUT {LOCK_TIMEOUT_MS}")
    return connection, {"errors": pymssql.Error}


def _connect_sqlite(config):
    with _explained(sqlite3.Error):
        connection = sqlite3.connect(f"file:{config['database']}?mode=ro", uri=True)
    return connection, {"errors": sqlite3.Error, "placeholder": "?", "top": "", "limit": " LIMIT 1"}


@contextmanager
def open_view():
    config = settings.RAHKARAN
    if not configured():
        raise RahkaranError("اتصال به راهکاران هنوز تنظیم نشده است.")
    connect = {"mssql": _connect_mssql, "sqlite": _connect_sqlite}[config["engine"]]
    connection, dialect = connect(config)
    try:
        yield SalesView(connection, config["view"], **dialect)
    finally:
        connection.close()


class RahkaranSource:
    """Every sales line of one period."""

    name = "rahkaran"

    def __init__(self, view, first, last):
        self.view = view
        self.window = (first, last)

    def read(self):
        return canonical(self.view.read(*self.window))


def by_month(daily, first_year, last_day):
    """Sum daily totals to {(jyear, jmonth): Totals}.

    Also returns how many rows no import would accept: unreadable dates, and
    dates before first_year or after last_day.
    """
    months, outside = defaultdict(Totals), 0
    for value, totals in daily:
        try:
            day = jalali.parse(value)
        except (ValueError, TypeError):
            day = None
        if day is None or day.year < first_year or day.togregorian() > last_day:
            outside += totals.rows
        else:
            months[(day.year, day.month)].add(totals)
    return dict(months), outside
