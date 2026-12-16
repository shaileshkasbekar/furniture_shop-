from app.extensions import db
from app.models import InventoryMovement, Product


class StockError(ValueError):
    pass


def change_stock(product_id, change, reason, reference=None, note=None, user_id=None, count_sale=False):
    """Atomically change stock and record a movement.

    Uses a single conditional UPDATE (stock + change >= 0) so two concurrent checkouts can
    never oversell, on SQLite and TiDB/MySQL alike. Must run inside the caller's transaction.
    """
    values = {"stock": Product.stock + change}
    if count_sale:
        values["sold_count"] = Product.sold_count - change  # change is negative for sales
    result = db.session.execute(
        db.update(Product)
        .where(Product.id == product_id, Product.stock + change >= 0)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise StockError("Not enough stock available.")

    stock_after = db.session.execute(db.select(Product.stock).where(Product.id == product_id)).scalar_one()
    db.session.add(InventoryMovement(product_id=product_id, change=change, stock_after=stock_after,
                                     reason=reason, reference=reference, note=note,
                                     created_by_id=user_id))
    product = db.session.get(Product, product_id)
    if product is not None:
        db.session.expire(product, ["stock", "sold_count"])
    return stock_after


def low_stock_products(threshold, limit=None):
    query = (db.select(Product)
             .where(Product.is_active.is_(True), Product.stock <= threshold)
             .order_by(Product.stock, Product.name))
    if limit:
        query = query.limit(limit)
    return db.session.execute(query).scalars().all()
