from decimal import Decimal

from flask import session

from app.extensions import db
from app.models import Category, Product, Review

SORT_OPTIONS = {
    "newest": ("Newest", lambda: Product.created_at.desc()),
    "popular": ("Most popular", lambda: Product.sold_count.desc()),
    "rating": ("Top rated", lambda: Product.rating_avg.desc()),
    "price_asc": ("Price: low to high", lambda: Product.price.asc()),
    "price_desc": ("Price: high to low", lambda: Product.price.desc()),
    "name": ("Name A–Z", lambda: Product.name.asc()),
}
RECENT_KEY = "recently_viewed"


def active_categories():
    return db.session.execute(
        db.select(Category).where(Category.is_active.is_(True)).order_by(Category.position, Category.name)
    ).scalars().all()


def product_query(q=None, category=None, min_price=None, max_price=None, in_stock=False, sort="newest"):
    query = (db.select(Product).join(Category)
             .where(Product.is_active.is_(True), Category.is_active.is_(True)))
    if q:
        like = f"%{q.strip()[:100]}%"
        query = query.where(db.or_(Product.name.ilike(like), Product.description.ilike(like),
                                   Product.material.ilike(like), Category.name.ilike(like)))
    if category:
        query = query.where(Category.slug == category)
    if min_price is not None:
        query = query.where(Product.price >= min_price)
    if max_price is not None:
        query = query.where(Product.price <= max_price)
    if in_stock:
        query = query.where(Product.stock > 0)
    order = SORT_OPTIONS.get(sort, SORT_OPTIONS["newest"])[1]()
    return query.order_by(order, Product.id.desc())


def get_active_product(slug):
    return db.session.execute(
        db.select(Product).join(Category)
        .where(Product.slug == slug, Product.is_active.is_(True), Category.is_active.is_(True))
    ).scalar_one_or_none()


def related_products(product, limit=4):
    same_category = db.session.execute(
        db.select(Product).where(Product.category_id == product.category_id, Product.id != product.id,
                                 Product.is_active.is_(True))
        .order_by(Product.sold_count.desc(), Product.created_at.desc()).limit(limit)
    ).scalars().all()
    if len(same_category) >= limit:
        return same_category
    # Top up with popular products in a similar price band
    exclude = [product.id] + [p.id for p in same_category]
    price = Decimal(product.price)
    others = db.session.execute(
        db.select(Product).where(Product.id.not_in(exclude), Product.is_active.is_(True),
                                 Product.price.between(price * Decimal("0.4"), price * Decimal("2.5")))
        .order_by(Product.sold_count.desc()).limit(limit - len(same_category))
    ).scalars().all()
    return same_category + others


def remember_viewed(product_id, max_items=8):
    ids = [pid for pid in session.get(RECENT_KEY, []) if pid != product_id]
    session[RECENT_KEY] = [product_id] + ids[: max_items - 1]


def recently_viewed(exclude_id=None, limit=4):
    ids = [pid for pid in session.get(RECENT_KEY, []) if pid != exclude_id][:limit]
    if not ids:
        return []
    products = db.session.execute(
        db.select(Product).where(Product.id.in_(ids), Product.is_active.is_(True))
    ).scalars().all()
    by_id = {p.id: p for p in products}
    return [by_id[i] for i in ids if i in by_id]


def refresh_rating(product):
    avg, count = db.session.execute(
        db.select(db.func.avg(Review.rating), db.func.count(Review.id))
        .where(Review.product_id == product.id, Review.is_approved.is_(True))
    ).one()
    product.rating_avg = Decimal(str(round(avg or 0, 2)))
    product.rating_count = count or 0


def price_bounds():
    low, high = db.session.execute(
        db.select(db.func.min(Product.price), db.func.max(Product.price)).where(Product.is_active.is_(True))
    ).one()
    return (int(low or 0), int(high or 0))
