"""Settings for Brain (sales analytics and decision support).

Configuration comes from environment variables so the same code runs on a
developer machine, in tests and on the company server. See `.env.example`.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("BRAIN_DEBUG", False)
SECRET_KEY = env("BRAIN_SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("BRAIN_SECRET_KEY must be set when BRAIN_DEBUG is off.")

ALLOWED_HOSTS = [h.strip() for h in env("BRAIN_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("BRAIN_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "core",
    "warehouse",
    "targets",
    "ingest",
    "metrics",
    "web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "brain.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "brain.wsgi.application"

# PostgreSQL in every real environment; SQLite only as a quick fallback.
if env("BRAIN_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("BRAIN_DB_NAME"),
            "USER": env("BRAIN_DB_USER", "brain"),
            "PASSWORD": env("BRAIN_DB_PASSWORD", ""),
            "HOST": env("BRAIN_DB_HOST", "localhost"),
            "PORT": env("BRAIN_DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Persian first.
LANGUAGE_CODE = "fa"
LANGUAGES = [("fa", "فارسی"), ("en", "English")]
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = Path(env("BRAIN_STATIC_ROOT", BASE_DIR / "staticfiles"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Uploaded source files (sales exports) are confidential: they are kept outside
# any web-served folder and deleted after the import finishes.
PRIVATE_DATA_ROOT = Path(env("BRAIN_PRIVATE_DATA_ROOT", BASE_DIR.parent / "data" / "private"))

# Read-only connection to the Rahkaran database (docs/rahkaran-setup.md).
# Without a view name the connection is off and data comes from Excel files.
RAHKARAN = {
    "engine": env("BRAIN_RAHKARAN_ENGINE", "mssql"),  # "sqlite": a demo file, for development
    "server": env("BRAIN_RAHKARAN_SERVER", ""),
    "database": env("BRAIN_RAHKARAN_DATABASE", ""),
    "user": env("BRAIN_RAHKARAN_USER", ""),
    "password": env("BRAIN_RAHKARAN_PASSWORD", ""),
    "view": env("BRAIN_RAHKARAN_VIEW", ""),
    "encryption": env("BRAIN_RAHKARAN_ENCRYPTION", "request"),
    "tds_version": env("BRAIN_RAHKARAN_TDS_VERSION", ""),
    "isolation": env("BRAIN_RAHKARAN_ISOLATION", "read committed"),
    "timeout": env("BRAIN_RAHKARAN_TIMEOUT", "900"),
}

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"

# The built front end (frontend/ → `npm run build`) lands here.
FRONTEND_INDEX = BASE_DIR / "web" / "static" / "web" / "index.html"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

if not DEBUG:
    SESSION_COOKIE_SECURE = env_bool("BRAIN_SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("BRAIN_SECURE_COOKIES", True)
