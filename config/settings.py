"""
Nastavení office aplikace.

Vše citlivé a vše, co se liší mezi vývojem (Dell) a produkcí (office.rudolf.cz),
se čte z env souboru:
  - produkce: /etc/office/env   (root:office, 640)
  - vývoj:    ./.env             (není v gitu)
Cestu lze přepsat proměnnou OFFICE_ENV_FILE.
"""
import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
)

ENV_FILE = os.environ.get("OFFICE_ENV_FILE", str(BASE_DIR / ".env"))
if Path(ENV_FILE).exists():
    environ.Env.read_env(ENV_FILE)

# --- Základ -----------------------------------------------------------------
SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if h not in ("localhost", "127.0.0.1")]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # přihlášení + 2FA
    "allauth",
    "allauth.account",
    "allauth.mfa",
    # moduly office
    "core",
    "flexi",
    "ingest",
    "faktury",
    "zakazky",
    "kyber",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.Vynutit2FAMiddleware",
    "core.middleware.AktivniFirmaMiddleware",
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
                "core.context_processors.navigace",
            ],
        },
    },
]

# --- Databáze ---------------------------------------------------------------
# Produkce: postgres:///office  -> unix socket, peer autentizace, bez hesla.
DATABASES = {"default": env.db("DATABASE_URL", default="postgres:///office")}
DATABASES["default"]["CONN_MAX_AGE"] = 60

# --- Uživatelé a hesla ------------------------------------------------------
AUTH_USER_MODEL = "core.User"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

# --- allauth: přihlášení jménem, bez registrace, povinné TOTP ---------------
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "/"
ACCOUNT_ADAPTER = "core.adapters.BezRegistraceAdapter"
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = True
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Office rudolf.cz"

# --- Lokalizace -------------------------------------------------------------
LANGUAGE_CODE = "cs"
TIME_ZONE = "Europe/Prague"
USE_I18N = True
USE_TZ = True

# --- Statické soubory a uploady --------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = env("STATIC_ROOT", default=str(BASE_DIR / "staticfiles"))
MEDIA_ROOT = env("MEDIA_ROOT", default=str(BASE_DIR / "media"))  # PDF faktur; nginx je NESERVÍRUJE přímo
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Bezpečnost (produkce) --------------------------------------------------
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False  # rudolf.cz má i jiné subdomény, nezamykat je
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    X_FRAME_OPTIONS = "DENY"

# W005: ne všechny subdomény rudolf.cz jsou HTTPS; W021: preload pro interní app nechceme
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 10  # 10 h
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# --- ABRA Flexi -------------------------------------------------------------
# Jeden server pro všechny firmy; firma = kód v URL (/c/<kod>/...).
FLEXI_URL = env("FLEXI_URL", default="https://crm.rudolf-net.cz:5434")
FLEXI_USER = env("FLEXI_USER", default="")
FLEXI_PASSWORD = env("FLEXI_PASSWORD", default="")
_verify = env.str("FLEXI_VERIFY_SSL", default="True")
FLEXI_VERIFY_SSL = {"true": True, "false": False}.get(_verify.lower(), _verify)  # True/False nebo cesta k PEM
FLEXI_TIMEOUT = 30
# přijaté faktury zapisovat s položkami (když sedí na rekapitulaci); False = jen rekapitulace DPH
FLEXI_ZAPIS_POLOZKY = env.bool("FLEXI_ZAPIS_POLOZKY", default=True)
# Připíchnutý certifikát Flexi (SHA-256 otisk) – jen dokud server nemá certifikát od CA. Prázdné = běžné ověření.
FLEXI_CERT_SHA256 = env("FLEXI_CERT_SHA256", default="")

# --- E-mail (odesílání faktur) ------------------------------------------------
EMAIL_HOST = env("EMAIL_HOST", default="email.rudolf-net.cz")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_TIMEOUT = 30
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="office@rudolf.cz")
if DEBUG and not EMAIL_HOST_USER:
    # vývoj bez SMTP: e-maily se jen vypíšou do konzole
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# --- Příjem faktur (IMAP) ---------------------------------------------------
INGEST_IMAP_HOST = env("INGEST_IMAP_HOST", default="email.rudolf-net.cz")
INGEST_IMAP_PORT = env.int("INGEST_IMAP_PORT", default=993)
INGEST_IMAP_USER = env("INGEST_IMAP_USER", default="")
INGEST_IMAP_PASSWORD = env("INGEST_IMAP_PASSWORD", default="")
# vývoj na PC: False → zprávy zůstanou v INBOXu (nekrade je serveru)
INGEST_PRESOUVAT = env.bool("INGEST_PRESOUVAT", default=True)
INGEST_SLOZKA_OK = "Zpracovano"   # bez diakritiky – IMAP názvy složek
INGEST_SLOZKA_CHYBA = "Chyba"
INGEST_MAX_PRILOHA = 25 * 1024 * 1024

# Vytěžení lokálním LLM (Ollama). Prázdné = vypnuto, doklady bez parseru se předvyplní jen z textu.
OLLAMA_URL = env("OLLAMA_URL", default="")          # např. http://127.0.0.1:11434
OLLAMA_MODEL = env("OLLAMA_MODEL", default="")      # např. gemma4:12b
OLLAMA_TIMEOUT = env.int("OLLAMA_TIMEOUT", default=600)

# --- Logování ---------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},  # -> journald přes systemd
    "root": {"handlers": ["console"], "level": "INFO"},
}
