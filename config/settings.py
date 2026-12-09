import os, json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL = (
	json.loads((BASE_DIR / ".local.json").read_text())
	if (BASE_DIR / ".local.json").exists()
	else {}
)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", LOCAL.get("secret_key", "development-only"))
DEBUG = False
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
INSTALLED_APPS = [
	"django.contrib.auth",
	"django.contrib.contenttypes",
	"django.contrib.sessions",
	"django.contrib.messages",
	"django.contrib.staticfiles",
	"registry",
]
MIDDLEWARE = [
	"django.middleware.security.SecurityMiddleware",
	"whitenoise.middleware.WhiteNoiseMiddleware",
	"registry.privacy.private_responses",
	"django.contrib.sessions.middleware.SessionMiddleware",
	"django.middleware.common.CommonMiddleware",
	"django.middleware.csrf.CsrfViewMiddleware",
	"django.contrib.auth.middleware.AuthenticationMiddleware",
	"django.contrib.messages.middleware.MessageMiddleware",
	"django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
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
			]
		},
	}
]
# В Docker адрес базы — имя сервиса db. Параметры подключения приходят из окружения.
DATABASES = {
	"default": {
		"ENGINE": "django.db.backends.postgresql",
		"NAME": os.environ.get("PGDATABASE", LOCAL.get("database", "sqlonik")),
		"USER": os.environ.get("PGUSER", LOCAL.get("user", "slonik")),
		"PASSWORD": os.environ.get("PGPASSWORD", LOCAL.get("password", "")),
		"HOST": os.environ.get("PGHOST", "127.0.0.1"),
		"PORT": os.environ.get("PGPORT", LOCAL.get("port", "55432")),
		"OPTIONS": {"options": "-c search_path=app,public -c lock_timeout=5000"},
		"CONN_MAX_AGE": 60,
	}
}
AUTH_PASSWORD_VALIDATORS = [
	{
		"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
		"OPTIONS": {"min_length": 8},
	}
]
LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "Asia/Tomsk"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
if os.environ.get("DJANGO_HTTPS") == "1":
	SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
	SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = True

# Не показываем диагностические страницы Django при отказе проверки CSRF.
CSRF_FAILURE_VIEW = "registry.privacy.csrf_failure"
SECURE_REFERRER_POLICY = "same-origin"
