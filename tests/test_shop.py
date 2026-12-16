"""Catalogue, cart, checkout, stock and order lifecycle."""
from decimal import Decimal

from app.models import Coupon, CouponUsage, InventoryMovement, Order, OrderStatus, Product
from app.services import coupon_service
from tests.conftest import SHIPPING, login, make_user, product_by_slug


# ---------------------------------------------------------------- catalogue
def test_shop_filters_search_sort_and_paginate(client):
    assert b"Cloud Comfort Sofa" in client.get("/shop?q=sofa").data
    resp = client.get("/shop?category=lighting")
    assert b"Arc Floor Lamp" in resp.data and b"Cloud Comfort Sofa" not in resp.data
    resp = client.get("/shop?min_price=30000&sort=price_asc")
    assert b"Haven Platform Bed" in resp.data and b"Studio Bar Stool" not in resp.data
    assert resp.data.index(b"Haven Platform Bed") < resp.data.index(b"Cloud Comfort Sofa")
    assert client.get("/shop?page=2").status_code == 200
    assert client.get("/shop?min_price=abc&sort=bogus&page=-4").status_code == 200  # bad input tolerated


def test_product_detail_related_and_recently_viewed(client):
    sofa = product_by_slug("cloud-comfort-sofa")
    resp = client.get(f"/products/{sofa.slug}")
    assert resp.status_code == 200 and b"You may also" in resp.data
    resp = client.get("/products/arc-floor-lamp")
    assert b"Recently" in resp.data and b"Cloud Comfort Sofa" in resp.data


def test_legacy_product_url_redirects(client):
    sofa = product_by_slug("cloud-comfort-sofa")
    resp = client.get(f"/product/{sofa.id}")
    assert resp.status_code == 301 and resp.headers["Location"].endswith("/products/cloud-comfort-sofa")


def test_unknown_product_404(client):
    resp = client.get("/products/does-not-exist")
    assert resp.status_code == 404 and b"This nook is" in resp.data


# ---------------------------------------------------------------- cart
def test_guest_cart_add_update_remove(client):
    lamp = product_by_slug("arc-floor-lamp")
    client.post(f"/cart/add/{lamp.id}", data={"quantity": 2})
    resp = client.get("/cart/")
    assert b"Arc Floor Lamp" in resp.data and "₹10,998".encode() in resp.data
    client.post("/cart/update", data={f"qty_{lamp.id}": 3})
    assert "₹16,497".encode() in client.get("/cart/").data
    client.post(f"/cart/remove/{lamp.id}")
    assert b"taking a little break" in client.get("/cart/").data


def test_cart_caps_quantity_at_stock_and_rejects_bad_input(client):
    bed = product_by_slug("haven-platform-bed")  # stock 3
    client.post(f"/cart/add/{bed.id}", data={"quantity": "abc"})
    client.post(f"/cart/add/{bed.id}", data={"quantity": 99})
    resp = client.get("/cart/")
    assert f'name="qty_{bed.id}" value="3"'.encode() in resp.data


def test_out_of_stock_cannot_be_added(client):
    bed = product_by_slug("willow-upholstered-bed")
    resp = client.post(f"/cart/add/{bed.id}", follow_redirects=True)
    assert b"out of stock" in resp.data


def test_guest_cart_merges_on_login(client, customer):
    lamp = product_by_slug("arc-floor-lamp")
    client.post(f"/cart/add/{lamp.id}", data={"quantity": 1})
    login(client)
    assert b"Arc Floor Lamp" in client.get("/cart/").data


# ---------------------------------------------------------------- coupons
def test_coupon_discount_calculation(app):
    coupon = coupon_service.find_coupon("WELCOME10")
    assert coupon_service.calculate_discount(coupon, Decimal("20000")) == Decimal("2000.00")
    assert coupon_service.calculate_discount(coupon, Decimal("90000")) == Decimal("5000.00")  # capped


def test_coupon_min_order_enforced(logged_in):
    lamp = product_by_slug("arc-floor-lamp")
    logged_in.post(f"/cart/add/{lamp.id}")
    resp = logged_in.post("/cart/coupon", data={"code": "nest2000"}, follow_redirects=True)
    assert b"minimum order" in resp.data


# ---------------------------------------------------------------- checkout
def _checkout(client, product, qty=1, coupon=None):
    client.post(f"/cart/add/{product.id}", data={"quantity": qty})
    if coupon:
        client.post("/cart/coupon", data={"code": coupon})
    return client.post("/orders/checkout", data=SHIPPING)


def test_checkout_requires_login(client):
    lamp = product_by_slug("arc-floor-lamp")
    client.post(f"/cart/add/{lamp.id}")
    resp = client.get("/orders/checkout")
    assert resp.status_code == 302 and "/auth/login" in resp.headers["Location"]


def test_checkout_creates_order_reduces_stock_and_records_everything(logged_in, db, customer):
    sofa = product_by_slug("cloud-comfort-sofa")  # 45,999, stock 4
    resp = _checkout(logged_in, sofa, qty=2, coupon="WELCOME10")
    assert resp.status_code == 302 and "/orders/success/" in resp.headers["Location"]

    order = db.session.execute(db.select(Order)).scalar_one()
    assert order.user_id == customer.id
    assert order.subtotal == Decimal("91998.00")
    assert order.discount_amount == Decimal("5000.00")         # 10% capped at 5,000
    assert order.shipping_fee == Decimal("0.00")               # above free-shipping threshold
    assert order.total_amount == Decimal("86998.00")
    assert order.status == OrderStatus.PENDING and len(order.history) == 1
    assert order.payments[0].provider == "cod"

    db.session.refresh(sofa)
    assert sofa.stock == 2 and sofa.sold_count == 2
    assert db.session.execute(db.select(InventoryMovement).where(
        InventoryMovement.reason == "order", InventoryMovement.product_id == sofa.id)).scalar_one().change == -2
    assert db.session.execute(db.select(Coupon).where(Coupon.code == "WELCOME10")).scalar_one().used_count == 1
    assert db.session.execute(db.select(CouponUsage)).scalar_one().order_id == order.id
    assert b"taking a little break" in logged_in.get("/cart/").data   # cart emptied
    assert len(customer.addresses) == 1                                 # address saved

    # Coupon is single-use per customer
    lamp = product_by_slug("arc-floor-lamp")
    logged_in.post(f"/cart/add/{lamp.id}")
    resp = logged_in.post("/cart/coupon", data={"code": "WELCOME10"}, follow_redirects=True)
    assert b"already used" in resp.data


def test_shipping_fee_below_threshold(logged_in, db):
    lamp = product_by_slug("arc-floor-lamp")  # 5,499
    _checkout(logged_in, lamp)
    order = db.session.execute(db.select(Order)).scalar_one()
    assert order.shipping_fee == Decimal("499.00") and order.total_amount == Decimal("5998.00")


def test_checkout_validates_address(logged_in, db):
    lamp = product_by_slug("arc-floor-lamp")
    logged_in.post(f"/cart/add/{lamp.id}")
    bad = dict(SHIPPING, phone="call me", postal_code="", line1="")
    resp = logged_in.post("/orders/checkout", data=bad)
    assert resp.status_code == 200 and b"valid phone" in resp.data
    assert db.session.execute(db.select(Order)).first() is None


def test_oversell_is_prevented_and_rolled_back(logged_in, db):
    """Stock drops after the item was put in the cart: no order, no stock change."""
    bed = product_by_slug("haven-platform-bed")  # stock 3
    logged_in.post(f"/cart/add/{bed.id}", data={"quantity": 3})
    bed.stock = 1  # another customer bought 2 meanwhile
    db.session.commit()
    resp = logged_in.post("/orders/checkout", data=SHIPPING)
    assert resp.status_code == 302 and "/cart" in resp.headers["Location"]
    assert db.session.execute(db.select(Order)).first() is None
    db.session.refresh(bed)
    assert bed.stock == 1


def test_atomic_stock_update_blocks_concurrent_oversell(app, db):
    """The conditional UPDATE refuses to go below zero even if the in-memory object is stale."""
    from app.services.inventory_service import StockError, change_stock
    lamp = product_by_slug("studio-bar-stool")  # stock 20
    change_stock(lamp.id, -15, "order")
    try:
        change_stock(lamp.id, -10, "order")
        raised = False
    except StockError:
        raised = True
    db.session.commit()
    assert raised
    assert db.session.get(Product, lamp.id).stock == 5


# ---------------------------------------------------------------- order lifecycle
def test_customer_cancel_restores_stock_and_coupon(logged_in, db):
    sofa = product_by_slug("cloud-comfort-sofa")
    _checkout(logged_in, sofa, qty=1, coupon="WELCOME10")
    order = db.session.execute(db.select(Order)).scalar_one()
    resp = logged_in.post(f"/orders/{order.order_number}/cancel", data={"reason": "Changed my mind"})
    assert resp.status_code == 302
    db.session.refresh(order)
    db.session.refresh(sofa)
    assert order.status == OrderStatus.CANCELLED and order.payment_status == "cancelled"
    assert sofa.stock == 4 and sofa.sold_count == 0
    assert db.session.execute(db.select(Coupon).where(Coupon.code == "WELCOME10")).scalar_one().used_count == 0
    assert db.session.execute(db.select(CouponUsage)).first() is None


def test_customer_cannot_cancel_after_processing(logged_in, db, admin):
    lamp = product_by_slug("arc-floor-lamp")
    _checkout(logged_in, lamp)
    order = db.session.execute(db.select(Order)).scalar_one()
    order.status = OrderStatus.PROCESSING
    db.session.commit()
    resp = logged_in.post(f"/orders/{order.order_number}/cancel", data={}, follow_redirects=True)
    assert b"can no longer be cancelled" in resp.data
    db.session.refresh(order)
    assert order.status == OrderStatus.PROCESSING


def test_orders_are_private(client, db):
    make_user("bob@example.com", "Password123")
    make_user("carol@example.com", "Password123")
    login(client, "bob@example.com")
    _checkout(client, product_by_slug("arc-floor-lamp"))
    order = db.session.execute(db.select(Order)).scalar_one()
    client.post("/auth/logout")
    login(client, "carol@example.com")
    assert client.get(f"/orders/{order.order_number}").status_code == 404
    assert client.get(f"/orders/{order.order_number}/invoice.pdf").status_code == 404
    assert client.post(f"/orders/{order.order_number}/cancel").status_code == 404


def test_invoice_pdf(logged_in, db):
    _checkout(logged_in, product_by_slug("arc-floor-lamp"))
    order = db.session.execute(db.select(Order)).scalar_one()
    resp = logged_in.get(f"/orders/{order.order_number}/invoice.pdf")
    assert resp.status_code == 200 and resp.mimetype == "application/pdf" and resp.data.startswith(b"%PDF")


# ---------------------------------------------------------------- wishlist & reviews
def test_wishlist_toggle(logged_in):
    lamp = product_by_slug("arc-floor-lamp")
    logged_in.post(f"/account/wishlist/{lamp.id}")
    assert b"Arc Floor Lamp" in logged_in.get("/account/wishlist").data
    logged_in.post(f"/account/wishlist/{lamp.id}")
    assert b"Nothing saved yet" in logged_in.get("/account/wishlist").data


def test_review_updates_rating_and_is_unique(logged_in, db):
    lamp = product_by_slug("arc-floor-lamp")
    data = {"rating": 4, "title": "Lovely glow", "body": "Warm light and sturdy base."}
    logged_in.post(f"/products/{lamp.slug}/reviews", data=data)
    logged_in.post(f"/products/{lamp.slug}/reviews", data=dict(data, rating=1))
    db.session.refresh(lamp)
    assert lamp.rating_count == 1 and lamp.rating_avg == Decimal("4.00")
    assert b"Lovely glow" in logged_in.get(f"/products/{lamp.slug}").data


def test_review_body_is_escaped(logged_in):
    lamp = product_by_slug("arc-floor-lamp")
    logged_in.post(f"/products/{lamp.slug}/reviews",
                   data={"rating": 5, "title": "<script>alert(1)</script>", "body": "<img src=x onerror=alert(1)>"})
    page = logged_in.get(f"/products/{lamp.slug}").data
    assert b"<script>alert(1)</script>" not in page and b"&lt;script&gt;" in page


# ---------------------------------------------------------------- dynamic (AJAX) endpoints
AJAX = {"X-Requested-With": "fetch"}


def test_ajax_add_to_cart_returns_json(client):
    lamp = product_by_slug("arc-floor-lamp")
    data = client.post(f"/cart/add/{lamp.id}", data={"quantity": 2}, headers=AJAX).get_json()
    assert data["ok"] is True and data["count"] == 2 and "Arc Floor Lamp" in data["message"]
    sold_out = product_by_slug("willow-upholstered-bed")
    data = client.post(f"/cart/add/{sold_out.id}", headers=AJAX).get_json()
    assert data["ok"] is False and data["count"] == 2


def test_ajax_wishlist_toggle_returns_json(logged_in):
    lamp = product_by_slug("arc-floor-lamp")
    assert logged_in.post(f"/account/wishlist/{lamp.id}", headers=AJAX).get_json() == {
        "ok": True, "saved": True, "count": 1, "message": "Arc Floor Lamp saved to your wishlist."}
    assert logged_in.post(f"/account/wishlist/{lamp.id}", headers=AJAX).get_json()["saved"] is False


def test_live_search_suggestions(client):
    data = client.get("/api/search?q=sofa").get_json()
    names = [r["name"] for r in data["results"]]
    assert "Cloud Comfort Sofa" in names and len(names) <= 6
    assert data["results"][0]["price"].startswith("₹") and "/shop?q=sofa" in data["all_url"]
    assert client.get("/api/search?q=s").get_json() == {"results": []}
