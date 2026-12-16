"""Every public page renders; small unit tests for helpers, seeding and legacy import."""
import sqlite3

import pytest

from app.models import Order, Product
from app.utils.filters import inr
from app.utils.helpers import safe_decimal, safe_int, slugify


@pytest.mark.parametrize("path", ["/", "/shop", "/about", "/contact", "/cart/", "/auth/login", "/auth/register",
                                  "/auth/forgot-password", "/products/cloud-comfort-sofa", "/healthz"])
def test_public_pages_render(client, path):
    assert client.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/account/", "/account/profile", "/account/addresses", "/account/addresses/new",
                                  "/account/wishlist", "/orders/"])
def test_account_pages_render(logged_in, path):
    assert logged_in.get(path).status_code == 200


def test_address_crud(logged_in, customer, db):
    data = {"label": "Home", "full_name": "Alice", "phone": "9876543210", "line1": "1 Road", "city": "Pune",
            "state": "MH", "postal_code": "411001", "country": "India"}
    logged_in.post("/account/addresses/new", data=data)
    logged_in.post("/account/addresses/new", data=dict(data, label="Office", is_default="y"))
    db.session.refresh(customer)
    assert [a.label for a in customer.addresses if a.is_default] == ["Office"]
    office = next(a for a in customer.addresses if a.label == "Office")
    logged_in.post(f"/account/addresses/{office.id}/delete")
    db.session.expire_all()
    assert len(customer.addresses) == 1 and customer.addresses[0].is_default


def test_inr_formatting():
    assert inr(1234567) == "₹12,34,567"
    assert inr(499) == "₹499"
    assert inr("5998.50") == "₹5,998.50"
    assert inr(None) == "₹0"


def test_input_helpers():
    assert slugify("Atelier Dining Chair (Set of 2)") == "atelier-dining-chair-set-of-2"
    assert safe_int("x", 1) == 1 and safe_int("-3", 1, minimum=1) == 1 and safe_int("50", maximum=20) == 20
    assert safe_decimal("-5") is None and safe_decimal("NaN") is None and str(safe_decimal("10.5")) == "10.5"


def test_seed_is_idempotent(app, db):
    from app.cli import seed_data
    before = db.session.execute(db.select(db.func.count(Product.id))).scalar_one()
    assert seed_data()[0] == 0
    assert db.session.execute(db.select(db.func.count(Product.id))).scalar_one() == before


def test_import_legacy_is_idempotent(app, db, tmp_path):
    legacy = tmp_path / "old.db"
    con = sqlite3.connect(legacy)
    con.executescript("""
        CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, category TEXT, description TEXT, price INTEGER,
                               image_url TEXT, stock INTEGER, is_active INTEGER, created_at TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_name TEXT, email TEXT, phone TEXT,
                             shipping_address TEXT, total_amount INTEGER, status TEXT, created_at TEXT);
        CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, product_name TEXT,
                                  quantity INTEGER, unit_price INTEGER);
        INSERT INTO products VALUES (1, 'Nordic Lounge Chair', 'Living Room', 'Existing', 12999, NULL, 8, 1, '2026-01-01 10:00:00');
        INSERT INTO products VALUES (2, 'Retro Stool', 'Kids', 'New one', 1999, 'https://example.com/s.jpg', 4, 1, '2026-01-01 10:00:00');
        INSERT INTO orders VALUES (1, 'Old Buyer', 'old@example.com', '99999', 'Somewhere', 3998, 'Placed', '2026-02-01 12:00:00');
        INSERT INTO order_items VALUES (1, 1, 2, 'Retro Stool', 2, 1999);
    """)
    con.commit()
    con.close()
    runner = app.test_cli_runner()
    result = runner.invoke(args=["import-legacy", str(legacy)])
    assert "1 products, 1 orders" in result.output, result.output
    result = runner.invoke(args=["import-legacy", str(legacy)])
    assert "0 products, 0 orders" in result.output
    order = db.session.execute(db.select(Order).where(Order.order_number == "LEGACY-1")).scalar_one()
    assert order.items[0].product.name == "Retro Stool" and order.user_id is None


def test_pages_still_render_when_navigation_query_fails(client, monkeypatch):
    """A database error in the shared template context must not take down every page."""
    from sqlalchemy.exc import OperationalError

    from app.services import catalog_service

    def broken():
        raise OperationalError("SELECT 1", {}, Exception("database unavailable"))

    monkeypatch.setattr(catalog_service, "active_categories", broken)
    resp = client.get("/about")
    assert resp.status_code == 200 and b"Home is not a place" in resp.data
