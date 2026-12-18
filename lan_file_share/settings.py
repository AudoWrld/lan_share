import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DESKTOP_DATA = os.environ.get("LANSHARE_DATA")
DATA_DIR = Path(DESKTOP_DATA) if DESKTOP_DATA else BASE_DIR

SECRET_KEY = os.environ.get(
    "LANSHARE_SECRET",
    "django-insecure-4=3pvtv70l6kn^%zc^q0c6z1qq89x@$^1@c-es8cn_k#l&qcw5",
)

DEBUG = not DESKTOP_DATA

ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "sharing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "lan_file_share.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "lan_file_share.wsgi.application"
ASGI_APPLICATION = "lan_file_share.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = DATA_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = None

SESSION_COOKIE_AGE = 60 * 60 * 24 * 365

CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

LAN_MAX_UPLOAD_BYTES = 500 * 1024 * 1024
LAN_DEVICE_QUOTA_BYTES = 2 * 1024 * 1024 * 1024
LAN_FILE_TTL_HOURS = 24
LAN_DEVICE_TTL_DAYS = 7
