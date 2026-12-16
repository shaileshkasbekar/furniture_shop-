from decimal import Decimal

from app.extensions import db
from app.models import Coupon, CouponUsage, utcnow
from app.utils.helpers import to_money


class CouponError(ValueError):
    pass


def find_coupon(code):
    if not code:
        return None
    return db.session.execute(
        db.select(Coupon).where(Coupon.code == code.strip().upper())
    ).scalar_one_or_none()


def calculate_discount(coupon, subtotal):
    subtotal = to_money(subtotal)
    if coupon.discount_type == Coupon.PERCENT:
        discount = subtotal * Decimal(coupon.value) / Decimal(100)
        if coupon.max_discount_amount is not None:
            discount = min(discount, Decimal(coupon.max_discount_amount))
    else:
        discount = Decimal(coupon.value)
    return to_money(min(discount, subtotal))


def validate_coupon(code, user, subtotal):
    """Return (coupon, discount) or raise CouponError with a customer-friendly message."""
    coupon = find_coupon(code)
    if coupon is None or not coupon.is_active:
        raise CouponError("That coupon code is not valid.")
    now = utcnow()
    if coupon.starts_at and now < coupon.starts_at:
        raise CouponError("That coupon is not active yet.")
    if coupon.expires_at and now > coupon.expires_at:
        raise CouponError("That coupon has expired.")
    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        raise CouponError("That coupon has reached its usage limit.")
    if to_money(subtotal) < to_money(coupon.min_order_amount):
        raise CouponError(f"This coupon needs a minimum order of ₹{coupon.min_order_amount:,.0f}.")
    if user is not None and getattr(user, "is_authenticated", False):
        used_by_user = db.session.execute(
            db.select(db.func.count(CouponUsage.id)).where(
                CouponUsage.coupon_id == coupon.id, CouponUsage.user_id == user.id)
        ).scalar_one()
        if used_by_user >= coupon.per_user_limit:
            raise CouponError("You have already used this coupon.")
    return coupon, calculate_discount(coupon, subtotal)


def claim_coupon(coupon):
    """Atomically consume one use. Returns False if the global limit was reached concurrently."""
    result = db.session.execute(
        db.update(Coupon)
        .where(Coupon.id == coupon.id,
               db.or_(Coupon.usage_limit.is_(None), Coupon.used_count < Coupon.usage_limit))
        .values(used_count=Coupon.used_count + 1)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def release_coupon(coupon_id):
    db.session.execute(
        db.update(Coupon).where(Coupon.id == coupon_id, Coupon.used_count > 0)
        .values(used_count=Coupon.used_count - 1)
        .execution_options(synchronize_session=False)
    )
