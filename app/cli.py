"""Management commands: `flask seed`, `flask create-admin`, `flask import-legacy`, `flask cleanup-carts`.

All commands are idempotent and never delete or overwrite existing business data.
"""
import os
import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import click

from app.extensions import db
from app.models import (
    Cart, Category, Coupon, InventoryMovement, Order, OrderItem, OrderStatus, Product, ProductImage, Role, User,
    utcnow,
)
from app.utils.helpers import slugify, unique_slug

IMG = "https://images.unsplash.com/photo-{}?auto=format&fit=crop&w=1200&q=80"
# A zoomed crop of the same photo, used as a "detail" gallery shot of the same piece.
DETAIL = "+detail"


def image_url(spec):
    if spec.endswith(DETAIL):
        return IMG.format(spec[: -len(DETAIL)]) + "&h=1200&crop=focalpoint&fp-x=0.5&fp-y=0.6&fp-z=1.8"
    return IMG.format(spec)


CATEGORIES = [
    ("Living Room", "Sofas, lounge chairs and coffee tables for slow evenings.", "1618220179428-22790b461013"),
    ("Bedroom", "Beds, bedside tables and calm storage.", "1615874959474-d609969a20ed"),
    ("Dining", "Tables and chairs made for long conversations.", "1617806118233-18e1de247200"),
    ("Office", "Desks and seating for focused work at home.", "1497215842964-222b430dc094"),
    ("Lighting", "Lamps that add a warm ambient glow.", "1524758631624-e2822e304c36"),
    ("Storage", "Shelving and cabinets that keep things beautifully in place.", "1594026112284-02bb6f3352fe"),
]

# name, category, price, compare_at, stock, featured, material, dimensions, color, short, description, images
# The first six products are the original store's catalogue (kept so legacy data maps onto them).
PRODUCTS = [
    ("Nordic Lounge Chair", "Living Room", 12999, 15999, 8, True, "Beech, boucle", "72 × 78 × 80 cm", "Ivory",
     "A comfortable accent chair with a clean, timeless silhouette.",
     "A comfortable accent chair with a clean, timeless silhouette. Turned beech legs support a deep, "
     "button-tufted seat upholstered in soft boucle — ideal for a reading corner.",
     ["1567538096630-e0c55bd6374c", "1567538096630-e0c55bd6374c" + DETAIL]),
    ("Oakwood Dining Table", "Dining", 24999, None, 5, True, "Engineered oak", "180 × 90 × 75 cm", "Natural oak",
     "Solid-wood inspired dining table for everyday gatherings.",
     "Solid-wood inspired dining table for everyday gatherings. Seats six comfortably, with a matte lacquer "
     "finish that resists everyday spills.",
     ["1617806118233-18e1de247200"]),
    ("Cloud Comfort Sofa", "Living Room", 45999, 52999, 4, True, "Velvet, hardwood frame", "220 × 95 × 82 cm",
     "Forest green", "A spacious, soft three-seater designed for relaxed evenings.",
     "A spacious, soft three-seater designed for relaxed evenings. Plush velvet, feather-wrapped cushions and "
     "tapered oak legs make it as practical as it is inviting.",
     ["1555041469-a586c61ea9bc", "1555041469-a586c61ea9bc" + DETAIL]),
    ("Minimal Bedside Table", "Bedroom", 6999, None, 12, False, "Lacquered MDF, beech legs", "45 × 45 × 55 cm",
     "White / beech", "Compact bedside table with a warm modern finish.",
     "Compact round bedside table with a warm modern finish — just enough room for a lamp, a book and an alarm clock.",
     ["1499933374294-4584851497cc"]),
    ("Modern Work Desk", "Office", 11999, None, 7, False, "Oak veneer, steel", "120 × 60 × 75 cm",
     "Oak / black", "A practical desk with generous space for focused work.",
     "A practical writing desk with generous space for focused work, a slim profile and a sturdy steel frame.",
     ["1611269154421-4e27233ac5c7", "1611269154421-4e27233ac5c7" + DETAIL]),
    ("Arc Floor Lamp", "Lighting", 5499, 6499, 10, True, "Powder-coated steel", "Height 165 cm", "Graphite",
     "A sculptural floor lamp that adds a warm ambient glow.",
     "A sculptural floor lamp with an adjustable shade that directs warm light exactly where you need it.",
     ["1507473885765-e6ed057f782c"]),
    ("Haven Platform Bed", "Bedroom", 38999, 44999, 3, True, "Upholstered headboard, mango wood", "Queen, 160 × 200 cm",
     "Oatmeal", "A bed with a deep-buttoned upholstered headboard.",
     "A queen bed with a deep-buttoned upholstered headboard and a solid mango wood frame. No box spring needed.",
     ["1505693416388-ac5ce068fe85", "1505693416388-ac5ce068fe85" + DETAIL]),
    ("Linen Weekend Armchair", "Living Room", 15499, None, 6, False, "Linen, oak", "68 × 70 × 98 cm", "Dove grey",
     "A wing-back armchair with slim oak legs.",
     "A relaxed wing-back armchair in soft dove-grey linen with slim oak legs — made for lazy weekend mornings.",
     ["1598300042247-d088f8ab3a91"]),
    ("Terra Side Table", "Living Room", 7499, None, 9, False, "Reclaimed wood", "60 × 35 × 45 cm", "Weathered",
     "A low side table with an open shelf.",
     "A low side table in reclaimed wood with an open shelf for books and magazines. Every piece is slightly unique.",
     ["1532372320572-cda25653a26d"]),
    ("Atelier Dining Chair", "Dining", 4499, 5499, 15, False, "Moulded polypropylene, beech", "47 × 53 × 81 cm",
     "Black / beech", "A moulded shell chair with beech legs.",
     "A comfortable moulded shell dining chair with a padded seat and solid beech legs.",
     ["1592078615290-033ee584e267"]),
    ("Grove Bookshelf", "Storage", 13499, None, 5, True, "Oak-effect laminate", "45 × 30 × 190 cm", "Light oak",
     "A tall shelving unit with eight compartments.",
     "A tall, slim shelving unit with eight open compartments. Wall anchoring hardware included.",
     ["1595428774223-ef52624120d2"]),
    ("Float Wall Storage Set", "Storage", 17999, 21999, 2, False, "Walnut veneer, white lacquer",
     "Media unit 180 cm + 3 shelves", "Walnut / white", "Floating wall shelves with a matching media unit.",
     "A floating storage set: a long, low wall-mounted media unit and three matching cubes. Keeps floors clear.",
     ["1594026112284-02bb6f3352fe"]),
    ("Studio Bar Stool", "Dining", 3299, None, 20, False, "Polypropylene, beech, steel", "Seat height 75 cm",
     "Black", "A counter stool with a moulded seat and footrest.",
     "A counter-height stool with a moulded seat, beech legs and a steel footrest ring.",
     ["1581539250439-c96689b516dd"]),
    ("Willow Upholstered Bed", "Bedroom", 34999, None, 0, False, "Linen, pine frame", "Queen, 160 × 200 cm",
     "Sage", "A soft upholstered bed with a low headboard.",
     "A soft upholstered bed in sage linen with a low, relaxed headboard. Currently out of stock.",
     ["1615874959474-d609969a20ed"]),
    ("Harbour Sectional Sofa", "Living Room", 68999, 76999, 2, False, "Performance fabric", "280 × 180 × 80 cm",
     "Charcoal", "A modular L-shaped sectional.",
     "A modular L-shaped sectional with stain-resistant performance fabric — reconfigure it as your room changes.",
     ["1550581190-9c1c48d21d6c", "1550581190-9c1c48d21d6c" + DETAIL]),
    ("Saffron Accent Chair", "Living Room", 10999, None, 6, False, "Velvet, brass-capped legs", "70 × 72 × 78 cm",
     "Mustard", "A bright accent chair that lifts any corner.",
     "A compact accent chair in mustard velvet with brass-capped legs — a cheerful pop of colour.",
     ["1586023492125-27b2c045efd7"]),
    ("Cognac Leather Sofa", "Living Room", 54999, None, 3, True, "Top-grain leather, oak", "214 × 92 × 80 cm",
     "Cognac", "A three-seater in leather that ages beautifully.",
     "A classic three-seater in top-grain cognac leather that develops a rich patina over the years.",
     ["1540574163026-643ea20ade25", "1540574163026-643ea20ade25" + DETAIL]),
    ("Mid-Century Lounge Chair", "Living Room", 13999, 16499, 5, False, "Fabric, powder-coated steel",
     "66 × 78 × 80 cm", "Taupe", "A low lounge chair with a slim steel frame.",
     "A low-slung lounge chair with a slim steel frame, padded arms and a reclined back.",
     ["1501045661006-fcebe0257c3f"]),
    ("Trestle Work Table", "Office", 15999, None, 4, False, "Solid ash", "160 × 80 × 75 cm", "Natural ash",
     "A light trestle table for studio or study.",
     "A light, airy trestle table in solid ash — a generous work surface for a studio or study.",
     ["1565791380713-1756b9a05343"]),
    ("Heron Reading Lamp", "Lighting", 7999, None, 8, False, "Steel, brass joints", "Height 150–190 cm", "Black",
     "An adjustable arched lamp for reading nooks.",
     "An adjustable arched floor lamp with brass joints that reaches over chairs and sofas.",
     ["1524758631624-e2822e304c36"]),
]

COUPONS = [
    ("WELCOME10", "10% off your first order", Coupon.PERCENT, 10, 0, 5000, None, 1),
    ("NEST2000", "₹2,000 off orders above ₹30,000", Coupon.FIXED, 2000, 30000, None, 500, 1),
]


def _get_or_create_category(name, description, image_id):
    slug = slugify(name)
    category = db.session.execute(db.select(Category).where(Category.slug == slug)).scalar_one_or_none()
    if category is None:
        category = Category(name=name, slug=slug, description=description, image_url=IMG.format(image_id),
                            position=[c[0] for c in CATEGORIES].index(name) if name in [c[0] for c in CATEGORIES] else 99)
        db.session.add(category)
        db.session.flush()
    return category


def _ensure_admin_from_env():
    email = (os.environ.get("ADMIN_EMAIL") or "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD") or ""
    if not email or not password:
        return None
    user = db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        if len(password) < 10:
            raise click.ClickException("ADMIN_PASSWORD must be at least 10 characters.")
        user = User(email=email, first_name="Store", last_name="Admin", role=Role.ADMIN)
        user.set_password(password)
        db.session.add(user)
        return "created"
    return "exists"


def seed_data(with_products=True):
    for name, description, image_id in CATEGORIES:
        _get_or_create_category(name, description, image_id)

    created = 0
    if with_products:
        for (name, cat, price, compare, stock, featured, material, dims, color, short, desc, images) in PRODUCTS:
            slug = slugify(name)
            if db.session.execute(db.select(Product.id).where(Product.slug == slug)).first():
                continue
            category = db.session.execute(db.select(Category).where(Category.slug == slugify(cat))).scalar_one()
            product = Product(name=name, slug=slug, sku=f"NN-{slug[:24].upper()}", category=category,
                              price=Decimal(price), compare_at_price=Decimal(compare) if compare else None,
                              stock=stock, is_featured=featured, material=material, dimensions=dims, color=color,
                              short_description=short, description=desc)
            for position, image_id in enumerate(images):
                product.images.append(ProductImage(url=image_url(image_id), alt_text=name, position=position,
                                                   is_primary=position == 0))
            db.session.add(product)
            db.session.flush()
            if stock:
                db.session.add(InventoryMovement(product_id=product.id, change=stock, stock_after=stock,
                                                 reason=InventoryMovement.INITIAL, note="Seed data"))
            created += 1

    for code, desc, dtype, value, min_order, max_disc, limit, per_user in COUPONS:
        if not db.session.execute(db.select(Coupon.id).where(Coupon.code == code)).first():
            db.session.add(Coupon(code=code, description=desc, discount_type=dtype, value=Decimal(value),
                                  min_order_amount=Decimal(min_order),
                                  max_discount_amount=Decimal(max_disc) if max_disc else None,
                                  usage_limit=limit, per_user_limit=per_user))
    admin = _ensure_admin_from_env()
    db.session.commit()
    return created, admin


def register_cli(app):
    @app.cli.command("seed")
    @click.option("--if-empty", is_flag=True, help="Only seed products when the catalogue has none.")
    @click.option("--no-products", is_flag=True, help="Seed categories/coupons/admin but no sample products.")
    def seed(if_empty, no_products):
        """Insert sample categories, products and coupons (safe to run repeatedly)."""
        with_products = not no_products
        if if_empty and db.session.execute(db.select(Product.id).limit(1)).first():
            with_products = False
        created, admin = seed_data(with_products=with_products)
        click.echo(f"Seed complete: {created} new products." + (f" Admin user {admin}." if admin else ""))

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--first-name", default="Store")
    @click.password_option()
    def create_admin(email, first_name, password):
        """Create an administrator, or promote an existing user to admin."""
        email = email.strip().lower()
        if len(password) < 10:
            raise click.ClickException("Use at least 10 characters for an admin password.")
        user = db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()
        if user:
            user.role = Role.ADMIN
            user.set_password(password)
            click.echo("Existing user promoted to admin and password updated.")
        else:
            user = User(email=email, first_name=first_name, last_name="", role=Role.ADMIN)
            user.set_password(password)
            db.session.add(user)
            click.echo("Admin user created.")
        db.session.commit()

    @app.cli.command("import-legacy")
    @click.argument("path", default="legacy/furniture_shop.db", type=click.Path(exists=True, dir_okay=False))
    def import_legacy(path):
        """Copy products and orders from the original SQLite database (idempotent)."""
        src = sqlite3.connect(Path(path))
        src.row_factory = sqlite3.Row
        products_added = orders_added = 0
        id_map = {}

        for row in src.execute("SELECT * FROM products"):
            slug = slugify(row["name"])
            existing = db.session.execute(db.select(Product).where(Product.slug == slug)).scalar_one_or_none()
            if existing:
                id_map[row["id"]] = existing.id
                continue
            cat_name = (row["category"] or "Uncategorised").strip()
            category = db.session.execute(
                db.select(Category).where(Category.slug == slugify(cat_name))).scalar_one_or_none()
            if category is None:
                category = Category(name=cat_name, slug=unique_slug(Category, cat_name), position=99)
                db.session.add(category)
                db.session.flush()
            product = Product(name=row["name"], slug=unique_slug(Product, row["name"]),
                              sku=f"LEG-{row['id']:05d}", category=category, description=row["description"],
                              short_description=(row["description"] or "")[:255], price=Decimal(row["price"]),
                              stock=row["stock"], is_active=bool(row["is_active"]))
            if row["image_url"]:
                product.images.append(ProductImage(url=row["image_url"], alt_text=row["name"], is_primary=True))
            db.session.add(product)
            db.session.flush()
            db.session.add(InventoryMovement(product_id=product.id, change=row["stock"], stock_after=row["stock"],
                                             reason=InventoryMovement.INITIAL, note="Imported from legacy database"))
            id_map[row["id"]] = product.id
            products_added += 1

        for row in src.execute("SELECT * FROM orders"):
            number = f"LEGACY-{row['id']}"
            if db.session.execute(db.select(Order.id).where(Order.order_number == number)).first():
                continue
            try:
                created_at = datetime.fromisoformat(row["created_at"])
            except (TypeError, ValueError):
                created_at = utcnow()
            total = Decimal(row["total_amount"])
            order = Order(order_number=number, user_id=None, customer_name=row["customer_name"],
                          email=row["email"], phone=row["phone"][:20], ship_line1=row["shipping_address"][:200],
                          subtotal=total, total_amount=total, discount_amount=0, shipping_fee=0,
                          status=OrderStatus.PENDING if row["status"] == "Placed" else OrderStatus.DELIVERED,
                          created_at=created_at, updated_at=created_at)
            for item in src.execute("SELECT * FROM order_items WHERE order_id = ?", (row["id"],)):
                unit = Decimal(item["unit_price"])
                order.items.append(OrderItem(product_id=id_map.get(item["product_id"]), product_name=item["product_name"],
                                             unit_price=unit, quantity=item["quantity"], line_total=unit * item["quantity"]))
            order.add_history(order.status, "Imported from legacy database")
            db.session.add(order)
            orders_added += 1

        db.session.commit()
        src.close()
        click.echo(f"Legacy import complete: {products_added} products, {orders_added} orders added.")

    @app.cli.command("cleanup-carts")
    @click.option("--days", default=30, show_default=True)
    def cleanup_carts(days):
        """Delete anonymous guest carts that have not changed for N days."""
        cutoff = utcnow() - timedelta(days=days)
        stale = db.session.execute(
            db.select(Cart).where(Cart.user_id.is_(None), Cart.updated_at < cutoff)).scalars().all()
        for cart in stale:
            db.session.delete(cart)
        db.session.commit()
        click.echo(f"Removed {len(stale)} stale guest carts.")
