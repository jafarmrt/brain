"""Jalali (Persian) calendar helpers. All periods in the app are Jalali."""

import datetime
import re

import jdatetime

MONTH_NAMES = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]

_DATE_RE = re.compile(r"^\s*(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})\s*$")


def parse(value):
    """Parse '1405/08/25' (or a datetime/date) into a jdatetime.date."""
    if isinstance(value, jdatetime.date):
        return value
    if isinstance(value, datetime.datetime):
        return jdatetime.date.fromgregorian(date=value.date())
    if isinstance(value, datetime.date):
        return jdatetime.date.fromgregorian(date=value)
    from .normalize import normalize_code

    text = normalize_code(value)
    match = _DATE_RE.match(text or "")
    if not match:
        raise ValueError(f"تاریخ شمسی نامعتبر: {value!r}")
    year, month, day = (int(g) for g in match.groups())
    return jdatetime.date(year, month, day)


def to_gregorian(jdate):
    return jdate.togregorian()


def is_leap(year):
    return jdatetime.date(year, 1, 1).isleap()


def month_length(year, month):
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if is_leap(year) else 29


def year_length(year):
    return 366 if is_leap(year) else 365


def clamp(year, month, day):
    """A valid Jalali date, moving 30 Esfand to 29 Esfand in common years."""
    return jdatetime.date(year, month, min(day, month_length(year, month)))


def month_bounds(year, month):
    """Gregorian (first_day, last_day) of a Jalali month."""
    start = jdatetime.date(year, month, 1).togregorian()
    end = jdatetime.date(year, month, month_length(year, month)).togregorian()
    return start, end


def year_bounds(year):
    return month_bounds(year, 1)[0], month_bounds(year, 12)[1]


def previous_year_range(start, end):
    """The same period one year earlier.

    A period that ends on the last day of a month ends on the last day of that
    month a year earlier too, so 30 Esfand of a leap year is not left out.
    """
    day = end.day
    if day == month_length(end.year, end.month):
        day = month_length(end.year - 1, end.month)
    return (
        clamp(start.year - 1, start.month, start.day),
        clamp(end.year - 1, end.month, day),
    )


def day_of_year(jdate):
    """1-based day number inside the Jalali year."""
    return (jdate.togregorian() - jdatetime.date(jdate.year, 1, 1).togregorian()).days + 1


def today():
    return jdatetime.date.today()
