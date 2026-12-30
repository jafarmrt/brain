"""What one person may see: which sales, which pages, and the company target.

An administrator sets it per person on the user's page in the admin panel
(`core.UserAccess`, `core.AccessScope`). The rules live here; queries use them
through `metrics.query.scoped_lines`, targets through
`targets.attainment.visible_scopes` and API views through `needs_page`.
"""

from dataclasses import dataclass
from functools import wraps

from django.db.models import Q
from rest_framework.exceptions import PermissionDenied


@dataclass(frozen=True)
class Page:
    key: str
    label: str
    # Whether people get the page without an administrator turning it on. A new
    # page stays hidden from everyone whose access was already saved.
    default: bool = True


PAGES = [
    Page("overview", "خلاصه"),
    Page("targets", "هدف و عملکرد"),
    Page("why", "علت تغییر فروش"),
    Page("customers", "مشتریان"),
    Page("trend", "روند فروش"),
    Page("explore", "تحلیل جزئیات"),
    Page("rfm", "ارزش مشتریان (RFM)", default=False),
    Page("receivables", "مطالبات", default=False),
    Page("inventory", "موجودی", default=False),
    Page("quality", "کیفیت داده"),
]


def default_pages():
    return [page.key for page in PAGES if page.default]


def access_of(user):
    """The saved access of a user; without one, the default: no data, the default pages."""
    from .models import UserAccess

    try:
        return user.access
    except UserAccess.DoesNotExist:
        return UserAccess()


def sees_everything(user):
    """No limit on data: an administrator, or a person with access to all data."""
    return user is None or user.is_superuser or access_of(user).all_data


def visible_pages(user):
    if user.is_superuser:
        return [page.key for page in PAGES]
    chosen = access_of(user).pages
    return [page.key for page in PAGES if page.key in chosen]


def sees_company_target(user):
    return sees_everything(user) or access_of(user).company_target


def visible_sections(user):
    """The rows of `SalesOrg` whose sales a user may see, or None for all of them."""
    from warehouse.models import SalesOrg

    if sees_everything(user):
        return None
    return SalesOrg.objects.filter(
        Q(org__in=user.access_scopes.values("org")) | Q(target_unit__in=_units(user))
    )


def _units(user):
    from targets.models import TargetUnit

    return TargetUnit.objects.filter(people__user=user)


@dataclass(frozen=True)
class Reach:
    """The limits of a user as plain sets, for deciding about many targets at once."""

    orgs: frozenset
    units: frozenset  # ids of TargetUnit
    sections: frozenset  # ids of SalesOrg


def reach_of(user):
    """None means no limit."""
    if sees_everything(user):
        return None
    return Reach(
        orgs=frozenset(user.access_scopes.values_list("org", flat=True)),
        units=frozenset(_units(user).values_list("id", flat=True)),
        sections=frozenset(visible_sections(user).values_list("id", flat=True)),
    )


class NoAccess(PermissionDenied):
    """The person is logged in, but this page is not open to them (the front end must not ask for a login)."""

    def __init__(self):
        super().__init__({"detail": "این بخش برای شما باز نیست. از مدیر سامانه بپرسید.", "code": "no_access"})


def needs_page(*keys):
    """Open an API view only to people who see at least one of these pages. Goes under @api_view."""
    unknown = set(keys) - {page.key for page in PAGES}
    if unknown:
        raise ValueError(f"Unknown pages: {sorted(unknown)}")

    def decorate(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if not set(keys) & set(visible_pages(request.user)):
                raise NoAccess
            return view(request, *args, **kwargs)
        return checked
    return decorate
