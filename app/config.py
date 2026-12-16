"""Centralised configuration loaded from environment variables."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


def _bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def normalise_database_url(url):
    """Make provider URLs usable by SQLAlchemy + PyMySQL."""
    if not url:
        return url
    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://"):]
    return url


def mysql_engine_options(url):
    """Connection options for TiDB Cloud / MySQL (SSL + connection recycling)."""
    options = {
        "pool_pre_ping": True,     # drop dead connections before use
        "pool_recycle": 280,       # TiDB Starter closes idle connections; recycle early
        "pool_size": int(os.environ.get("DB_POOL_SIZE", 5)),
        "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", 5)),
    }
    if url and url.startswith("mysql"):
        if _bool("DB_SSL", True):
            ca_path = os.environ.get("DB_SSL_CA")
            if not ca_path:
                try:
                    import certifi
                    ca_path = certifi.where()
                except ImportError:  # pragma: no cover
                    ca_path = "/etc/ssl/certs/ca-certificates.crt"
            options["connect_args"] = {"ssl": {"ca": ca_path}, "charset": "utf8mb4"}
        else:
            options["connect_args"] = {"charset": "utf8mb4"}
    return options


class BaseConfig:
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or os.environ.get("SECRET_KEY")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Sessions and cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    WTF_CSRF_TIME_LIMIT = 60 * 60 * 4

    # Rate limiting (use a shared store such as Redis when running several instances)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Uploads (local disk is ephemeral on Render: disabled by default in production)
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "app" / "static" / "uploads"))
    ALLOW_LOCAL_UPLOADS = _bool("ALLOW_LOCAL_UPLOADS", True)
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    # Shop rules
    CURRENCY = "INR"
    FREE_SHIPPING_THRESHOLD = float(os.environ.get("FREE_SHIPPING_THRESHOLD", 25000))
    SHIPPING_FEE = float(os.environ.get("SHIPPING_FEE", 499))
    LOW_STOCK_THRESHOLD = int(os.environ.get("LOW_STOCK_THRESHOLD", 5))
    PRODUCTS_PER_PAGE = 12
    ADMIN_PER_PAGE = 20

    # Mail (password reset). When unset, development prints the link to the console.
    MAIL_SERVER = os.environ.get("MAIL_SERVER")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "no-reply@nookandnest.local")
    PASSWORD_RESET_MAX_AGE = 60 * 60  # seconds

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SECRET_KEY = BaseConfig.SECRET_KEY or "dev-only-insecure-key-change-me"
    SQLALCHEMY_DATABASE_URI = normalise_database_url(
        os.environ.get("DATABASE_URL") or f"sqlite:///{INSTANCE_DIR / 'nook_and_nest.db'}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = (
        mysql_engine_options(SQLALCHEMY_DATABASE_URI)
        if SQLALCHEMY_DATABASE_URI.startswith("mysql") else {}
    )


class TestingConfig(BaseConfig):
    TESTING = True
    SECRET_KEY = "testing-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    ALLOW_LOCAL_UPLOADS = False
    SERVER_NAME = "localhost.test"


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    ALLOW_LOCAL_UPLOADS = _bool("ALLOW_LOCAL_UPLOADS", False)
    SQLALCHEMY_DATABASE_URI = normalise_database_url(os.environ.get("DATABASE_URL"))
    SQLALCHEMY_ENGINE_OPTIONS = mysql_engine_options(SQLALCHEMY_DATABASE_URI)

    @classmethod
    def validate(cls):
        problems = []
        if not cls.SECRET_KEY or len(cls.SECRET_KEY) < 32:
            problems.append("FLASK_SECRET_KEY must be set to a random value of at least 32 characters.")
        if not cls.SQLALCHEMY_DATABASE_URI:
            problems.append("DATABASE_URL must be set.")
        elif cls.SQLALCHEMY_DATABASE_URI.startswith("sqlite") and not _bool("ALLOW_SQLITE_IN_PRODUCTION"):
            problems.append("SQLite is not supported in production; point DATABASE_URL at TiDB/MySQL.")
        if problems:
            raise RuntimeError("Invalid production configuration:\n- " + "\n- ".join(problems))


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name=None):
    name = (name or os.environ.get("APP_ENV") or os.environ.get("FLASK_ENV") or "development").lower()
    return CONFIGS.get(name, DevelopmentConfig)
