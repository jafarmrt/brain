from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings


@override_settings(ALLOWED_HOSTS=["testserver"])
class AppViewTests(TestCase):
    def test_login_required(self):
        response = self.client.get("/targets")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_login_page_is_persian(self):
        response = self.client.get("/accounts/login/")
        self.assertContains(response, 'dir="rtl"')

    def test_serves_built_front_end_or_explains(self):
        self.client.force_login(User.objects.create_user("u", password="x"))
        with self.settings(FRONTEND_INDEX=Path("/nonexistent/index.html")):
            response = self.client.get("/explore?by=agent")
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "npm run build", status_code=503)

    def test_api_and_admin_are_not_swallowed_by_the_app_route(self):
        self.assertEqual(self.client.get("/api/kpis/").status_code, 403)
        self.assertEqual(self.client.get("/admin/").status_code, 302)
