"""What a person may see, set on their page in the admin panel."""

from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from core import access
from core.models import AccessScope, UserAccess
from ingest.pipeline import run_import
from ingest.sources import DataFrameSource
from ingest.testing import frame, sale
from metrics import urls
from targets.mapping import apply_all
from targets.models import Target, TargetUnit, TargetUnitRule

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


class AccessFixture:
    """Tehran has two units (100 and 200 sold), Isfahan is one unit (50 sold)."""

    def setUp(self):
        run_import(DataFrameSource(frame(
            sale(100, "1405/01/10", org="تهران", channel="پروژه", section="اداری", agent="الف", customer_code="A"),
            sale(200, "1405/01/11", org="تهران", channel="شوروم", section="شوروم", agent="ب", customer_code="B"),
            sale(50, "1405/01/12", org="اصفهان", channel="پروژه", section="اداری", agent="ج", customer_code="C"),
        )))
        self.units = {}
        for name, rule in (("اداری", {"org": "تهران", "channel": "پروژه"}), ("شوروم", {"channel": "شوروم"}), ("اصفهان", {"org": "اصفهان"})):
            self.units[name] = TargetUnit.objects.create(name=name)
            TargetUnitRule.objects.create(unit=self.units[name], **rule)
        apply_all()
        Target.objects.create(year=1405, amount=1000)
        Target.objects.create(year=1405, org="تهران", amount=700)
        for name, amount in (("اداری", 300), ("شوروم", 400), ("اصفهان", 300)):
            Target.objects.create(year=1405, target_unit=self.units[name], amount=amount)

    def person(self, name="p", *, orgs=(), units=(), **options):
        user = User.objects.create_user(name, password="x")
        UserAccess.objects.create(user=user, **options).units.set([self.units[u] for u in units])
        for org in orgs:
            AccessScope.objects.create(user=user, org=org)
        return user

    def get(self, user, path, **params):
        client = APIClient()
        client.force_authenticate(user)
        return client.get(f"/api/{path}", {"year": 1405, **params})

    def sold(self, user):
        return self.get(user, "kpis/", metrics="net_ex_tax").json()["values"]["net_ex_tax"]["value"]

    def targets(self, user, dims):
        results = self.get(user, "targets/attainment/", dims=dims).json()["results"]
        return {r["label"]: (r["amount"]["target"], r["amount"]["actual"]) for r in results}


class DataTests(AccessFixture, TestCase):
    def test_all_data_branches_and_units(self):
        self.assertEqual(self.sold(self.person("all", all_data=True)), 350)
        self.assertEqual(self.sold(self.person("branch", orgs=["تهران"])), 300)
        self.assertEqual(self.sold(self.person("unit", units=["اداری"])), 100)
        self.assertEqual(self.sold(self.person("both", orgs=["اصفهان"], units=["اداری"])), 150)
        self.assertIsNone(self.sold(self.person("nothing")))
        self.assertIsNone(self.sold(User.objects.create_user("never_set")))

    def test_a_unit_does_not_open_the_rest_of_its_branch(self):
        user = self.person(units=["اداری"])
        rows = self.get(user, "breakdown/", by="customer").json()["rows"]
        self.assertEqual([r["key"]["customer__code"] for r in rows], ["A"])
        self.assertEqual(self.get(user, "customers/B/").status_code, 404)
        self.assertEqual(self.targets(user, "target_unit"), {"اداری": (300, 100)})
        self.assertEqual(self.targets(user, "org"), {})
        options = self.get(user, "filters/").json()
        self.assertEqual([u["name"] for u in options["target_units"]], ["اداری"])
        self.assertEqual([s["channel"] for s in options["sales_orgs"]], ["پروژه"])
        self.assertEqual(self.get(user, "me/").json()["scope"], ["اداری"])

    def test_all_units_of_a_branch_open_the_branch_target(self):
        user = self.person(units=["اداری", "شوروم"])
        self.assertEqual(self.targets(user, "org"), {"تهران": (700, 300)})

    def test_a_section_added_later_follows_the_unit(self):
        user = self.person(units=["اداری"])
        run_import(DataFrameSource(frame(sale(7, "1405/01/13", org="تهران", channel="پروژه", section="تازه"))))
        self.assertEqual(self.sold(user), 107)


class CompanyTargetTests(AccessFixture, TestCase):
    def test_hidden_until_opened(self):
        user = self.person(orgs=["اصفهان"])
        self.assertEqual(self.targets(user, "company"), {})
        self.assertIsNone(self.get(user, "targets/progress/").json()["total"])
        self.assertFalse(self.get(user, "me/").json()["company_target"])

    def test_opened_it_is_compared_with_the_whole_company_and_opens_nothing_else(self):
        admin = User.objects.create_superuser("admin", password="x")
        user = self.person(orgs=["اصفهان"], company_target=True)
        self.assertEqual(self.targets(user, "company"), {"کل شرکت": (1000, 350)})
        mine, whole = (self.get(u, "targets/progress/").json() for u in (user, admin))
        self.assertEqual((mine["total"], mine["months"], mine["years"]), (whole["total"], whole["months"], whole["years"]))
        self.assertEqual([o["label"] for o in mine["options"]["target_unit"]], ["اصفهان"])
        self.assertEqual(mine["options"]["org"], [])
        self.assertEqual(self.targets(user, "target_unit"), {"اصفهان": (300, 50)})
        self.assertIsNone(self.get(user, "targets/progress/", target_unit=self.units["شوروم"].id).json()["total"])
        self.assertIsNone(self.get(user, "targets/report/", by="target_unit").json()["total"])
        self.assertEqual(self.sold(user), 50)


class PageTests(AccessFixture, TestCase):
    PATHS = {
        "kpis/": {"overview", "explore"}, "breakdown/": {"overview", "explore"}, "timeseries/": {"overview", "trend"},
        "daily/": {"explore"}, "matrix/": {"explore"}, "lines/": {"explore"}, "lines.csv": {"explore"},
        "drivers/": {"why"}, "movers/": {"why"}, "customers/": {"customers"}, "customers/A/": {"customers"},
        "targets/progress/": {"targets"}, "targets/grid/": {"targets"}, "targets/report/": {"targets"},
        "targets/attainment/": {"targets"}, "data-quality/": {"quality"},
        "rfm/": {"rfm"}, "receivables/": {"receivables"}, "stock/": {"inventory"},
    }
    OPEN = {"me/", "metrics/", "filters/"}

    def test_every_address_opens_only_with_its_page(self):
        known = {str(p.pattern).replace("<path:code>", "A") for p in urls.urlpatterns}
        self.assertEqual(known, set(self.PATHS) | self.OPEN, "a new address needs a page")
        user = self.person(all_data=True)
        for page in access.PAGES:
            UserAccess.objects.filter(user=user).update(pages=[page.key])
            user = User.objects.get(pk=user.pk)
            for path, pages in self.PATHS.items():
                with self.subTest(page=page.key, path=path):
                    response = self.get(user, path)
                    self.assertEqual(response.status_code, 200 if page.key in pages else 403)
                    if response.status_code == 403:  # tells the front end that logging in again will not help
                        self.assertEqual(response.json()["code"], "no_access")
            self.assertEqual(self.get(user, "me/").json()["pages"], [page.key])

    def test_other_pages_do_not_open_every_split(self):
        summary = self.person("summary", all_data=True, pages=["overview"])
        self.assertEqual(self.get(summary, "breakdown/", by="product_group").status_code, 200)
        self.assertEqual(self.get(summary, "breakdown/", by="customer").status_code, 403)
        calls = self.person("calls", all_data=True, pages=["customers"])
        self.assertEqual(self.get(calls, "breakdown/", by="product", customer="A").status_code, 200)
        self.assertEqual(self.get(calls, "breakdown/", by="product").status_code, 403)

    def test_a_page_added_later_stays_hidden(self):
        user = self.person(all_data=True)
        later = [*access.PAGES, access.Page("later", "تازه", default=False)]
        with mock.patch.object(access, "PAGES", later):
            self.assertNotIn("later", access.visible_pages(user))
            self.assertIn("later", access.visible_pages(User.objects.create_superuser("root", password="x")))


@override_settings(STORAGES=PLAIN_STATIC, ALLOWED_HOSTS=["testserver"])
class PersonPageTests(AccessFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.browser = Client()
        self.browser.force_login(User.objects.create_superuser("admin", password="x"))

    def save(self, user, **choices):
        page = self.browser.get(f"/admin/auth/user/{user.pk}/change/")
        record = UserAccess.objects.filter(user=user).first()
        data = {
            "username": user.username, "is_active": "on", "date_joined_0": "2026-12-30", "date_joined_1": "10:00:00",
            "access-TOTAL_FORMS": 1, "access-INITIAL_FORMS": 1 if record else 0, "access-MIN_NUM_FORMS": 1,
            "access-MAX_NUM_FORMS": 1, "access-0-id": record.pk if record else "", "access-0-user": user.pk,
            **{f"access-0-{k}": v for k, v in choices.items()},
        }
        response = self.browser.post(f"/admin/auth/user/{user.pk}/change/", data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["errors"])
        return page

    def test_an_administrator_sets_what_a_person_sees(self):
        user = User.objects.create_user("manager", password="x")
        page = self.save(user, branches=["اصفهان"], units=[self.units["اداری"].pk], company_target="on", pages=["overview", "targets"])
        self.assertContains(page, 'value="اصفهان"')
        user = User.objects.get(pk=user.pk)
        self.assertEqual(self.sold(user), 150)
        me = self.get(user, "me/").json()
        self.assertEqual((me["scope"], me["pages"], me["company_target"]), (["اصفهان", "اداری"], ["overview", "targets"], True))
        listed = self.browser.get("/admin/auth/user/").content.decode()
        self.assertIn("اصفهان، اداری", listed)
        # Unticking takes it away again.
        self.save(user, branches=["تهران"], pages=["overview"])
        user = User.objects.get(pk=user.pk)
        self.assertEqual(self.sold(user), 300)
        self.assertFalse(self.get(user, "me/").json()["company_target"])

    def test_saving_a_new_person_unchanged_gives_the_default(self):
        user = User.objects.create_user("new", password="x")
        self.save(user, pages=access.default_pages())
        self.assertEqual(self.get(User.objects.get(pk=user.pk), "me/").json()["pages"], access.default_pages())
        self.assertIsNone(self.sold(User.objects.get(pk=user.pk)))

    def test_administrators_have_no_limits_to_set(self):
        root = User.objects.create_superuser("root", password="x")
        page = self.browser.get(f"/admin/auth/user/{root.pk}/change/")
        self.assertNotContains(page, "access-0-pages")
        self.assertEqual(self.browser.get("/admin/auth/user/add/").status_code, 200)
