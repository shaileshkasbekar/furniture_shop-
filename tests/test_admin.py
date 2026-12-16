from decimal import Decimal

from app.models import Category, Coupon, InventoryMovement, Order, OrderStatus, Product
from tests.conftest import SHIPPING, login, product_by_slug


def _place_order(client, db, slug="arc-floor-lamp"):
    product = product_by_slug(slug)
    client.post(f"/cart/add/{product.id}")
    client.post("/orders/checkout", data=SHIPPING)
    return db.session.execute(db.select(Order).order_by(Order.id.desc())).scalars().first()


def test_dashboard_shows_metrics(admin_client, customer, db):
    admin_client.post("/auth/logout")
    login(admin_client)
    _place_order(admin_client, db)
    admin_client.post("/auth/logout")
    login(admin_client, "admin@example.com", "AdminPass123")
    resp = admin_client.get("/admin/")
    assert resp.status_code == 200
    assert "₹5,998".encode() in resp.data and b"revenue-data" in resp.data and b"Arc Floor Lamp" in resp.data


def test_product_crud(admin_client, db):
    cat = db.session.execute(db.select(Category)).scalars().first()
    resp = admin_client.post("/admin/products/new", data={
        "name": "Test Stool", "category_id": cat.id, "sku": "nn-stool-1", "description": "A small stool.",
        "price": "2499.00", "stock": 7, "is_active": "y",
        "image_urls": "https://images.unsplash.com/photo-1503602642458-232111445657"})
    assert resp.status_code == 302
    product = product_by_slug("test-stool")
    assert product.sku == "NN-STOOL-1" and product.stock == 7 and len(product.images) == 1
    assert db.session.execute(db.select(InventoryMovement).where(
        InventoryMovement.product_id == product.id)).scalar_one().reason == "initial"

    resp = admin_client.post(f"/admin/products/{product.id}/edit", data={
        "name": "Test Stool Deluxe", "category_id": cat.id, "sku": "NN-STOOL-1", "description": "Better.",
        "price": "2999", "compare_at_price": "3499", "is_active": "y", "image_urls": ""})
    assert resp.status_code == 302
    db.session.refresh(product)
    assert product.slug == "test-stool-deluxe" and product.price == Decimal("2999.00") and product.on_sale

    admin_client.post(f"/admin/products/{product.id}/delete")
    assert db.session.get(Product, product.id) is None


def test_product_form_validation(admin_client, db):
    cat = db.session.execute(db.select(Category)).scalars().first()
    resp = admin_client.post("/admin/products/new", data={
        "name": "Bad", "category_id": cat.id, "sku": "bad sku!", "description": "x", "price": "100",
        "compare_at_price": "50", "image_urls": "javascript:alert(1)"})
    assert resp.status_code == 200
    assert b"letters, numbers and dashes" in resp.data
    assert b"must be higher" in resp.data
    assert b"must start with https://" in resp.data


def test_ordered_product_is_archived_not_deleted(admin_client, customer, db):
    admin_client.post("/auth/logout")
    login(admin_client)
    order = _place_order(admin_client, db)
    admin_client.post("/auth/logout")
    login(admin_client, "admin@example.com", "AdminPass123")
    pid = order.items[0].product_id
    admin_client.post(f"/admin/products/{pid}/delete")
    product = db.session.get(Product, pid)
    assert product is not None and product.is_active is False


def test_category_crud(admin_client, db):
    admin_client.post("/admin/categories/new", data={"name": "Outdoor", "position": 3, "is_active": "y"})
    cat = db.session.execute(db.select(Category).where(Category.slug == "outdoor")).scalar_one()
    admin_client.post(f"/admin/categories/{cat.id}/edit", data={"name": "Outdoor & Garden", "position": 1})
    db.session.refresh(cat)
    assert cat.slug == "outdoor-garden" and cat.is_active is False
    admin_client.post(f"/admin/categories/{cat.id}/delete")
    assert db.session.get(Category, cat.id) is None
    # Category with products cannot be deleted
    living = db.session.execute(db.select(Category).where(Category.slug == "living-room")).scalar_one()
    admin_client.post(f"/admin/categories/{living.id}/delete")
    assert db.session.get(Category, living.id) is not None


def test_inventory_adjustment(admin_client, db):
    lamp = product_by_slug("arc-floor-lamp")
    admin_client.post(f"/admin/inventory/{lamp.id}/adjust", data={"change": 5, "reason": "restock", "note": "Delivery"})
    db.session.refresh(lamp)
    assert lamp.stock == 15
    resp = admin_client.post(f"/admin/inventory/{lamp.id}/adjust", data={"change": -100, "reason": "adjustment"},
                             follow_redirects=True)
    assert b"below zero" in resp.data
    db.session.refresh(lamp)
    assert lamp.stock == 15


def test_order_status_workflow(admin_client, customer, db):
    admin_client.post("/auth/logout")
    login(admin_client)
    order = _place_order(admin_client, db)
    admin_client.post("/auth/logout")
    login(admin_client, "admin@example.com", "AdminPass123")
    url = f"/admin/orders/{order.order_number}/status"

    # Invalid jump (pending -> delivered) is rejected
    admin_client.post(url, data={"status": "delivered"})
    db.session.refresh(order)
    assert order.status == OrderStatus.PENDING

    for status in ["confirmed", "processing", "shipped", "out_for_delivery", "delivered"]:
        admin_client.post(url, data={"status": status, "note": f"-> {status}"})
        db.session.refresh(order)
        assert order.status == status
    assert order.payment_status == "paid" and order.payments[0].status == "paid"
    assert len(order.history) == 6
    assert admin_client.get(f"/admin/orders/{order.order_number}/invoice.pdf").data.startswith(b"%PDF")


def test_admin_cancel_restores_stock(admin_client, customer, db):
    admin_client.post("/auth/logout")
    login(admin_client)
    order = _place_order(admin_client, db)
    admin_client.post("/auth/logout")
    login(admin_client, "admin@example.com", "AdminPass123")
    admin_client.post(f"/admin/orders/{order.order_number}/status", data={"status": "cancelled", "note": "Out of area"})
    db.session.refresh(order)
    assert order.status == OrderStatus.CANCELLED
    assert product_by_slug("arc-floor-lamp").stock == 10


def test_coupon_crud(admin_client, db):
    admin_client.post("/admin/coupons/new", data={
        "code": "summer15", "discount_type": "percent", "value": "15", "min_order_amount": "0",
        "per_user_limit": 2, "is_active": "y"})
    coupon = db.session.execute(db.select(Coupon).where(Coupon.code == "SUMMER15")).scalar_one()
    assert coupon.value == Decimal("15.00")
    resp = admin_client.post("/admin/coupons/new", data={
        "code": "TOOMUCH", "discount_type": "percent", "value": "95", "per_user_limit": 1})
    assert b"cannot exceed 90%" in resp.data
    admin_client.post(f"/admin/coupons/{coupon.id}/delete")
    assert db.session.get(Coupon, coupon.id) is None


def test_admin_customer_management(admin_client, customer, admin, db):
    admin_client.post(f"/admin/customers/{customer.id}/toggle-active")
    db.session.refresh(customer)
    assert customer.is_active_account is False
    # Admin cannot disable or demote themselves
    admin_client.post(f"/admin/customers/{admin.id}/toggle-active")
    admin_client.post(f"/admin/customers/{admin.id}/toggle-admin")
    db.session.refresh(admin)
    assert admin.is_active_account and admin.is_admin
    assert admin_client.get(f"/admin/customers/{customer.id}").status_code == 200


def test_contact_message_reaches_admin(client, admin, db):
    client.post("/contact", data={"name": "Dev", "email": "dev@example.com", "subject": "Sofa sizes",
                                  "message": "Do you have a smaller sofa?"})
    login(client, "admin@example.com", "AdminPass123")
    assert b"Sofa sizes" in client.get("/admin/messages").data
