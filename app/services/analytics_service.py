from datetime import timedelta
from decimal import Decimal

from app.extensions import db
from app.models import Order, OrderItem, OrderStatus, Product, Role, User, utcnow

COUNTED = Order.status != OrderStatus.CANCELLED


def overview():
    total_sales = db.session.execute(
        db.select(db.func.coalesce(db.func.sum(Order.total_amount), 0)).where(COUNTED)).scalar_one()
    total_orders = db.session.execute(db.select(db.func.count(Order.id))).scalar_one()
    pending_orders = db.session.execute(
        db.select(db.func.count(Order.id)).where(Order.status.in_(
            [OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.PROCESSING]))).scalar_one()
    customers = db.session.execute(
        db.select(db.func.count(User.id)).where(User.role == Role.CUSTOMER)).scalar_one()
    products = db.session.execute(
        db.select(db.func.count(Product.id)).where(Product.is_active.is_(True))).scalar_one()
    counted_orders = db.session.execute(db.select(db.func.count(Order.id)).where(COUNTED)).scalar_one()
    avg_order = Decimal(total_sales) / counted_orders if counted_orders else Decimal(0)
    return {
        "total_sales": Decimal(total_sales), "total_orders": total_orders,
        "pending_orders": pending_orders, "total_customers": customers,
        "total_products": products, "average_order": avg_order,
    }


def revenue_by_day(days=30):
    """Daily revenue for the last `days` days. Aggregated in Python for SQLite/TiDB portability."""
    start = (utcnow() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = db.session.execute(
        db.select(Order.created_at, Order.total_amount).where(COUNTED, Order.created_at >= start)
    ).all()
    buckets = {(start + timedelta(days=i)).date(): Decimal(0) for i in range(days)}
    counts = {day: 0 for day in buckets}
    for created_at, amount in rows:
        day = created_at.date()
        if day in buckets:
            buckets[day] += Decimal(amount)
            counts[day] += 1
    return {
        "labels": [d.strftime("%d %b") for d in buckets],
        "revenue": [float(v) for v in buckets.values()],
        "orders": list(counts.values()),
    }


def orders_by_status():
    rows = db.session.execute(
        db.select(Order.status, db.func.count(Order.id)).group_by(Order.status)).all()
    data = dict(rows)
    statuses = OrderStatus.FLOW + [OrderStatus.CANCELLED]
    return {"labels": [OrderStatus.label(s) for s in statuses], "values": [data.get(s, 0) for s in statuses]}


def top_products(limit=5):
    return db.session.execute(
        db.select(OrderItem.product_name,
                  db.func.sum(OrderItem.quantity).label("units"),
                  db.func.sum(OrderItem.line_total).label("revenue"))
        .join(Order).where(COUNTED)
        .group_by(OrderItem.product_name)
        .order_by(db.desc("units")).limit(limit)
    ).all()


def recent_orders(limit=8):
    return db.session.execute(db.select(Order).order_by(Order.created_at.desc()).limit(limit)).scalars().all()
