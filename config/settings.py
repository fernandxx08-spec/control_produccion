import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent

ngrok_host = os.getenv("ARCUEROS_NGROK_HOST", "").strip()
DEBUG = os.getenv("ARCUEROS_DEBUG", "1") == "1" and not ngrok_host

SECRET_KEY = os.getenv("ARCUEROS_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Configura ARCUEROS_SECRET_KEY.")
    SECRET_KEY = "django-insecure-arcueros-recuperacion-solo-pruebas-locales"

ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]

if ngrok_host:
    ALLOWED_HOSTS.append(ngrok_host)
    CSRF_TRUSTED_ORIGINS = [f"https://{ngrok_host}"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "inventario",
    "produccion",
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

if os.getenv("ARCUEROS_DB_ENGINE", "postgresql") == "postgresql":
    db_nombre = os.getenv("ARCUEROS_DB_NAME", "arcueros_control_recuperacion")
    if not db_nombre:
        raise ImproperlyConfigured("Configura ARCUEROS_DB_NAME.")

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": db_nombre,
            "USER": os.getenv("ARCUEROS_DB_USER", "arcueros_app"),
            "PASSWORD": os.getenv("ARCUEROS_DB_PASSWORD", ""),
            "HOST": os.getenv("ARCUEROS_DB_HOST", "localhost"),
            "PORT": os.getenv("ARCUEROS_DB_PORT", "5432"),
        },
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "recuperacion.sqlite3",
        },
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "consola": {"class": "logging.StreamHandler"},
    },
    "loggers": {
        "django.request": {
            "handlers": ["consola"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}