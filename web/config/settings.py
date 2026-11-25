"""Django settings for the CBN Circulars site.

Django reads this file once at start-up. Each setting is a plain Python variable in
capitals. The ones a beginner most often touches are INSTALLED_APPS (which apps are
switched on), TEMPLATES (where HTML lives) and DATABASES.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # the web/ folder
PROJECT_ROOT = BASE_DIR.parent  # holds data/, src/, .env

load_dotenv(PROJECT_ROOT / ".env")

# The site's public address when it is online. Render and Hugging Face Spaces set these themselves.
SPACE_HOST = os.environ.get("SPACE_HOST", "")  # Hugging Face, e.g. name-space.hf.space
PUBLIC_HOST = SPACE_HOST or os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")  # Render, e.g. name.onrender.com

# On your own machine the defaults are fine. Online, DEBUG is off and
# DJANGO_SECRET_KEY must be set to a long random value.
DEBUG = os.environ.get("DJANGO_DEBUG", "0" if PUBLIC_HOST else "1") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-for-production" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY to a long random value.")

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
if PUBLIC_HOST:
    ALLOWED_HOSTS.append(PUBLIC_HOST)
    CSRF_TRUSTED_ORIGINS = [f"https://{PUBLIC_HOST}"]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
if SPACE_HOST:
    # huggingface.co shows the site inside a frame, so cookies must be allowed there.
    SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "None"

# How many questions one user may ask per day. 0 means no limit.
DAILY_QUESTION_LIMIT = int(os.environ.get("DAILY_QUESTION_LIMIT", "0"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Our apps. Each one is a folder next to this one.
    "pages",  # landing page
    "accounts",  # sign-up (login and logout come from django.contrib.auth)
    "circulars",  # the browsable list of circulars
    "chat",  # conversations with the RAG assistant
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves the CSS and JavaScript when DEBUG is off
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if SPACE_HOST:
    MIDDLEWARE.remove("django.middleware.clickjacking.XFrameOptionsMiddleware")

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": PROJECT_ROOT / "data" / "site.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "chat:new"
LOGOUT_REDIRECT_URL = "pages:home"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # filled by `manage.py collectstatic`

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Where the RAG engine (src/cbn_rag) keeps its files.
RAG_RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAG_INDEX_DIR = PROJECT_ROOT / "data" / "index"
RAG_CATALOGUE = PROJECT_ROOT / "data" / "catalogue.json"
RAG_ENV_FILE = PROJECT_ROOT / ".env"
