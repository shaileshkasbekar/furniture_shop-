"""Order placement, cancellation and status management — all in safe DB transactions."""
import logging
import secrets

from app.extensions import db
from app.models import (
    CouponUsage, InventoryMovement, Order, OrderItem, OrderStatus, PaymentStatus, utcnow,
)
from app.services import cart_service, coupon_service, inventory_service
from app.services.payment import get_provider

log = logging.getLogger(__name__)


class OrderError(ValueError):
    pass


def _new_order_number():
    return f"NN{utcnow():%y%m%d}-{secrets.token_hex(3).upper()}"


def place_order(user, cart, shipping, payment_method="cod", notes=None):
    """Create an order from the user's cart.

    `shipping` is a dict with full_name, phone, line1, line2, city, state, postal_code, country.
    Either the whole order is committed (stock reduced, coupon claimed, cart emptied) or
    nothing changes.
    """
    provider = get_provider(payment_method)
    summary = cart_service.summarize(cart, user)
    if summary.is_empty:
        raise OrderError("Your bag is empty.")
    if summary.has_problems:
        raise OrderError("Some items in your bag are no longer available in that quantity. Please review your bag.")
    if summary.coupon_error:
        raise OrderError(summary.coupon_error)

    try:
        order = Order(
            order_number=_new_order_number(), user_id=user.id,
            customer_name=shipping["full_name"], email=user.email, phone=shipping["phone"],
            ship_line1=shipping["line1"], ship_line2=shipping.get("line2") or None,
            ship_city=shipping["city"], ship_state=shipping["state"],
            ship_postal_code=shipping["postal_code"], ship_country=shipping.get("country") or "India",
            subtotal=summary.subtotal, discount_amount=summary.discount,
            shipping_fee=summary.shipping, total_amount=summary.total,
            status=OrderStatus.PENDING, payment_method=provider.code, notes=notes or None,
        )
        db.session.add(order)

        for line in summary.lines:
            inventory_service.change_stock(line.product.id, -line.quantity, InventoryMovement.ORDER,
                                           reference=order.order_number, user_id=user.id, count_sale=True)
            order.items.append(OrderItem(
                product_id=line.product.id, product_name=line.product.name, sku=line.product.sku,
                image_url=line.product.primary_image, unit_price=line.unit_price,
                quantity=line.quantity, line_total=line.line_total))

        if summary.coupon is not None:
            if not coupon_service.claim_coupon(summary.coupon):
                raise OrderError("That coupon has just reached its usage limit.")
            order.coupon_id = summary.coupon.id
            order.coupon_code = summary.coupon.code

        order.add_history(OrderStatus.PENDING, "Order placed by customer", user.id)
        provider.initiate(order)
        db.session.flush()  # assigns order.id

        if summary.coupon is not None:
            db.session.add(CouponUsage(coupon_id=summary.coupon.id, user_id=user.id,
                                       order_id=order.id, discount_amount=summary.discount))

        cart_service.clear(cart)
        db.session.commit()
    except inventory_service.StockError:
        db.session.rollback()
        raise OrderError("Another customer just bought the last units of an item in your bag. Please review your bag.")
    except OrderError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        log.exception("Order placement failed")
        raise OrderError("We could not place your order. Nothing was charged — please try again.")

    log.info("Order %s placed (items=%d)", order.order_number, order.item_count)
    return order


def cancel_order(order, actor, reason=None, by_admin=False):
    if order.status == OrderStatus.CANCELLED:
        raise OrderError("This order is already cancelled.")
    if not by_admin and not order.can_customer_cancel:
        raise OrderError("This order is already being prepared and can no longer be cancelled online.")
    if by_admin and OrderStatus.CANCELLED not in OrderStatus.TRANSITIONS.get(order.status, set()):
        raise OrderError("Shipped or delivered orders cannot be cancelled.")

    try:
        for item in order.items:
            if item.product_id:
                inventory_service.change_stock(item.product_id, item.quantity, InventoryMovement.CANCEL,
                                               reference=order.order_number, user_id=actor.id,
                                               count_sale=True)
        if order.coupon_id:
            usage = db.session.execute(
                db.select(CouponUsage).where(CouponUsage.order_id == order.id)).scalar_one_or_none()
            if usage:
                db.session.delete(usage)
                coupon_service.release_coupon(order.coupon_id)
        provider = get_provider(order.payment_method)
        for payment in order.payments:
            provider.cancel(payment)
        order.status = OrderStatus.CANCELLED
        order.cancelled_at = utcnow()
        order.cancel_reason = (reason or "").strip()[:255] or None
        who = "administrator" if by_admin else "customer"
        order.add_history(OrderStatus.CANCELLED, f"Cancelled by {who}" + (f": {order.cancel_reason}" if order.cancel_reason else ""), actor.id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        log.exception("Cancelling order %s failed", order.order_number)
        raise OrderError("The order could not be cancelled. Please try again.")
    return order


def update_status(order, new_status, admin, note=None):
    if new_status == OrderStatus.CANCELLED:
        return cancel_order(order, admin, note, by_admin=True)
    if new_status not in OrderStatus.TRANSITIONS.get(order.status, set()):
        raise OrderError(f"Cannot change status from {order.status_label} to {OrderStatus.label(new_status)}.")
    order.status = new_status
    if new_status == OrderStatus.DELIVERED and order.payment_status == PaymentStatus.PENDING:
        provider = get_provider(order.payment_method)
        for payment in order.payments:
            if payment.status == PaymentStatus.PENDING:
                provider.mark_paid(payment, reference=f"COD-{order.order_number}")
    order.add_history(new_status, (note or "").strip()[:255] or None, admin.id)
    db.session.commit()
    return order


def user_has_purchased(user, product_id):
    return db.session.execute(
        db.select(OrderItem.id).join(Order)
        .where(Order.user_id == user.id, OrderItem.product_id == product_id,
               Order.status != OrderStatus.CANCELLED).limit(1)
    ).first() is not None
