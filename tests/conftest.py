import pytest

from app import create_app
from app.cli import seed_data
from app.extensions import db as _db
from app.models import Product, Role, User


@pytest.fixture()
def app():
    app = create_app("testing")

    # The fixture keeps one app context open (so tests can query the DB directly) and Flask
    # reuses it for every test request. Drop Flask-Login's per-request user cache so each
    # request identifies its user from its own cookies, exactly as in production.
    @app.before_request
    def _fresh_login_state():
        from flask import g
        g.pop("_login_user", None)

    with app.app_context():
        _db.create_all()
        seed_data(with_products=True)
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def db(app):
    return _db


def make_user(email="alice@example.com", password="Password123", role=Role.CUSTOMER, first_name="Alice"):
    user = User(email=email, first_name=first_name, last_name="Tester", role=role)
    user.set_password(password)
    _db.session.add(user)
    _db.session.commit()
    return user


@pytest.fixture()
def customer(app):
    return make_user()


@pytest.fixture()
def admin(app):
    return make_user(email="admin@example.com", password="AdminPass123", role=Role.ADMIN, first_name="Ada")


def login(client, email="alice@example.com", password="Password123"):
    return client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=False)


@pytest.fixture()
def logged_in(client, customer):
    login(client)
    return client


@pytest.fixture()
def admin_client(client, admin):
    login(client, "admin@example.com", "AdminPass123")
    return client


def product_by_slug(slug):
    return _db.session.execute(_db.select(Product).where(Product.slug == slug)).scalar_one()


SHIPPING = {
    "address_id": "0", "full_name": "Alice Tester", "phone": "9876543210", "line1": "12 MG Road",
    "line2": "", "city": "Pune", "state": "Maharashtra", "postal_code": "411001", "country": "India",
    "save_address": "y", "payment_method": "cod", "notes": "",
}
