import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("SECRET_KEY", "demo-only-not-for-real-payments")
DEMO_MODE = os.getenv("DEMO_MODE", "1") == "1"
DEBUG = False
if not DEMO_MODE and SECRET_KEY == "demo-only-not-for-real-payments":
    raise RuntimeError("Set SECRET_KEY before enabling real bot mode")
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
PREFIX = os.getenv("APP_PREFIX", "").strip("/")
BASE_PATH = "/" + (PREFIX + "/" if PREFIX else "")
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "shop",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "shop.middleware.ResponseHeaders",
]
ROOT_URLCONF = "access_shop.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "access_shop"),
        "USER": os.getenv("POSTGRES_USER", "access_shop"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "access_shop"),
        "HOST": os.getenv("POSTGRES_HOST", "db"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "OPTIONS": {"options": "-c lock_timeout=3000"},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "ru"
STATIC_URL = BASE_PATH + "assets/"
STATIC_ROOT = BASE_DIR / "staticfiles"
SESSION_COOKIE_NAME = "access_shop_session"
CSRF_COOKIE_NAME = "access_shop_csrf"
SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = BASE_PATH
SESSION_COOKIE_AGE = 86400
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.getenv("SECURE_COOKIES", "0") == "1"
CSRF_TRUSTED_ORIGINS = list(filter(None, os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")))
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
DATA_UPLOAD_MAX_MEMORY_SIZE = 16384
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_API_URL = os.getenv("TELEGRAM_API_URL", "https://api.telegram.org").rstrip("/")
TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY", "")
TELEGRAM_TEST_MODE = os.getenv("TELEGRAM_TEST_MODE", "1") == "1"
TELEGRAM_DEMO_MODE = os.getenv("TELEGRAM_DEMO_MODE", "1") == "1"
TELEGRAM_WEBAPP_URL = os.getenv("TELEGRAM_WEBAPP_URL", "")
TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "")
TELEGRAM_INIT_DATA_TTL = 3600
SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "Обратитесь к владельцу бота с номером заказа.")
