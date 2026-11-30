from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie


@login_required
@ensure_csrf_cookie
def app(request):
    """Serve the built single-page front end; it talks to /api/."""
    try:
        html = settings.FRONTEND_INDEX.read_text(encoding="utf-8")
    except FileNotFoundError:
        return render(request, "web/not_built.html", status=503)
    return HttpResponse(html)
