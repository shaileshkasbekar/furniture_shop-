"""Nook & Nest — application factory."""
import logging
import sys
import warnings

from dotenv import load_dotenv
from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

from app.config import INSTANCE_DIR, ProductionConfig, get_config  # noqa: E402
from app.extensions import csrf, db, limiter, login_manager, migrate  # noqa: E402

# SQLite stores Numeric as float internally; values are converted back to Decimal by SQLAlchemy.
warnings.filterwarnings("ignore", message=".*does \\*not\\* support Decimal objects natively.*")

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' https: data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def create_app(config_name=None):
    config_class = get_config(config_name)
    if config_class is ProductionConfig:
        config_class.validate()

    app = Flask(__name__, instance_path=str(INSTANCE_DIR), instance_relative_config=True)
    app.config.from_object(config_class)
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    _configure_logging(app)

    if not app.debug and not app.testing:
        # Render terminates TLS at its proxy; trust one hop of X-Forwarded-* headers.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)  # batch mode = SQLite-safe ALTERs
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from app import models  # noqa: F401  (register models)
    from app.utils.filters import register_filters
    register_filters(app)

    _register_blueprints(app)
    _register_context(app)
    _register_error_handlers(app)
    _register_security_headers(app)

    from app.cli import register_cli
    register_cli(app)

    @app.get("/healthz")
    @limiter.exempt
    def healthz():
        return {"status": "ok"}

    return app


def _configure_logging(app):
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        root.addHandler(handler)
    root.setLevel(app.config.get("LOG_LEVEL", "INFO"))


def _register_blueprints(app):
    from app.routes.account import bp as account_bp
    from app.routes.admin import bp as admin_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.cart import bp as cart_bp
    from app.routes.main import bp as main_bp
    from app.routes.orders import bp as orders_bp
    from app.routes.products import bp as products_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(cart_bp, url_prefix="/cart")
    app.register_blueprint(orders_bp, url_prefix="/orders")
    app.register_blueprint(account_bp, url_prefix="/account")
    app.register_blueprint(admin_bp, url_prefix="/admin")


def _register_context(app):
    from flask_login import current_user

    from app.models import utcnow
    from app.services import cart_service, catalog_service

    @app.context_processor
    def inject_globals():
        if request.blueprint == "admin" and request.endpoint != "admin.login":
            # The admin layout needs no storefront data; error pages fall back to safe defaults.
            return {"current_year": utcnow().year, "cart_count": 0, "nav_categories": [], "wishlist_ids": set()}
        try:
            wishlist_ids = set()
            if current_user.is_authenticated and current_user.wishlist:
                wishlist_ids = {item.product_id for item in current_user.wishlist.items}
            return {
                "cart_count": cart_service.cart_item_count(),
                "nav_categories": catalog_service.active_categories(),
                "wishlist_ids": wishlist_ids,
                "current_year": utcnow().year,
            }
        except SQLAlchemyError:
            # Database unavailable: still render pages such as the 500 error page.
            db.session.rollback()
            logging.getLogger(__name__).exception("Template context unavailable (database error)")
            return {"cart_count": 0, "nav_categories": [], "wishlist_ids": set(), "current_year": utcnow().year}


def _register_error_handlers(app):
    def render_error(code, title, message):
        template = f"errors/{code}.html" if code in (404, 500) else "errors/error.html"
        return render_template(template, code=code, title=title, message=message), code

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return render_error(400, "Session expired", "Your form expired. Please go back, refresh the page and try again.")

    @app.errorhandler(400)
    def bad_request(_e):
        return render_error(400, "Bad request", "We could not understand that request.")

    @app.errorhandler(403)
    def forbidden(_e):
        return render_error(403, "Access denied", "You do not have permission to view this page.")

    @app.errorhandler(404)
    def not_found(_e):
        return render_error(404, "Page not found", "The page you were looking for has moved or never existed.")

    @app.errorhandler(413)
    def too_large(_e):
        return render_error(413, "File too large", "Uploads must be smaller than 4 MB.")

    @app.errorhandler(429)
    def too_many(_e):
        return render_error(429, "Slow down", "Too many attempts. Please wait a minute and try again.")

    @app.errorhandler(500)
    def server_error(_e):
        db.session.rollback()
        return render_error(500, "Something went wrong", "An unexpected error occurred. Our team has been notified.")


def _register_security_headers(app):
    @app.after_request
    def set_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.blueprint in ("admin", "account", "orders", "auth"):
            response.headers["Cache-Control"] = "no-store"
        return response
