"""
Django settings for Adukala AI.

On your laptop:  SQLite database (db.sqlite3), DEBUG on.
On Vercel:       Neon PostgreSQL (DATABASE_URL), DEBUG off.
Settings come from environment variables or a .env file next to manage.py.
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

ON_VERCEL = bool(os.environ.get("VERCEL"))
DEBUG = os.environ.get("DEBUG", "0" if ON_VERCEL else "1") == "1"

# Neon on Vercel sets DATABASE_URL (older setups call it POSTGRES_URL)
DB_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""

# Use DJANGO_SECRET_KEY if set. On Vercel without it, derive a key from the private database URL,
# so nobody has to paste a secret by hand. Locally a dev key is fine.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (
    "derived-" + __import__("hashlib").sha256(("adukala-ai:" + DB_URL).encode()).hexdigest() if DB_URL else "dev-only-not-secret-change-me")
if not DEBUG and SECRET_KEY.startswith("dev-only"):
    raise RuntimeError("Connect a database (DATABASE_URL) or set DJANGO_SECRET_KEY.")

ALLOWED_HOSTS = ["localhost", "127.0.0.1", ".vercel.app"] + [h for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h]
CSRF_TRUSTED_ORIGINS = ["https://*.vercel.app"] + [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "kitchen",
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

ROOT_URLCONF = "adukala.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "adukala.wsgi.application"

# Database: Neon PostgreSQL when DATABASE_URL is set, otherwise a local SQLite file
DATABASES = {
    "default": dj_database_url.parse(DB_URL or f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=0)
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 6}},
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_USE_FINDERS = True          # serve static files without running collectstatic

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Logins last 30 days; cookies are HTTPS-only on the live site
SESSION_COOKIE_AGE = 30 * 24 * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---- Adukala AI plan settings ----
TRIAL_DAYS = int(os.environ.get("TRIAL_DAYS", 7))
PLAN_PRICE = int(os.environ.get("PLAN_PRICE", 100))   # rupees per month
PLAN_DAYS = 30
# usernames that become admins when they sign up or log in (comma separated)
# The one admin account. It signs in only at /admin-panel/, never through the normal app login.
# On the live site set ADMIN_USERNAME and ADMIN_PASSWORD in Vercel (ADMIN_PASSWORD as a secret).
# On your laptop the defaults below are used unless you set them in .env.
ADMIN_USERNAME = (os.environ.get("ADMIN_USERNAME") or "adukala").split(",")[0].strip().lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or ("adukala-local" if DEBUG else "")
