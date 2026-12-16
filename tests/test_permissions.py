import pytest

ADMIN_PAGES = ["/admin/", "/admin/products", "/admin/products/new", "/admin/categories", "/admin/inventory",
               "/admin/customers", "/admin/orders", "/admin/coupons", "/admin/coupons/new", "/admin/messages"]


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_anonymous_redirected_to_login(client, path):
    resp = client.get(path)
    assert resp.status_code == 302 and "/auth/login" in resp.headers["Location"]


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_customer_forbidden(logged_in, path):
    assert logged_in.get(path).status_code == 403


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_admin_allowed(admin_client, path):
    assert admin_client.get(path).status_code == 200


def test_customer_cannot_post_admin_actions(logged_in):
    assert logged_in.post("/admin/products/1/toggle").status_code == 403


@pytest.mark.parametrize("path", ["/account/", "/account/wishlist", "/account/addresses", "/orders/", "/orders/checkout"])
def test_account_pages_require_login(client, path):
    resp = client.get(path)
    assert resp.status_code == 302 and "/auth/login" in resp.headers["Location"]


def test_security_headers(client):
    resp = client.get("/")
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_csrf_rejects_forms_without_token(app, client):
    app.config["WTF_CSRF_ENABLED"] = True  # disabled only for the rest of the test suite
    resp = client.post("/cart/add/1", data={"quantity": 1})
    assert resp.status_code == 400 and b"form expired" in resp.data


def test_production_config_requires_secrets(monkeypatch):
    from app.config import ProductionConfig
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", "sqlite:///x.db")
    with pytest.raises(RuntimeError) as exc:
        ProductionConfig.validate()
    assert "FLASK_SECRET_KEY" in str(exc.value) and "SQLite" in str(exc.value)


def test_sessions_are_isolated_between_clients(app, customer):
    from tests.conftest import login
    first = app.test_client()
    login(first)
    assert first.get("/account/").status_code == 200
    assert app.test_client().get("/account/").status_code == 302  # a different browser stays anonymous
