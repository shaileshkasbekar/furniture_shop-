"""Database-backed cart for guests (keyed by a random session token) and signed-in users."""
import secrets
from dataclasses import dataclass, field
from decimal import Decimal

from flask import current_app, session
from flask_login import current_user

from app.extensions import db
from app.models import Cart, CartItem, Product
from app.services.coupon_service import CouponError, validate_coupon
from app.utils.helpers import to_money

SESSION_KEY = "cart_key"
MAX_QTY_PER_LINE = 20


@dataclass
class CartLine:
    item: CartItem
    product: Product
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    problem: str | None = None  # e.g. "Only 2 left" — blocks checkout


@dataclass
class CartSummary:
    cart: Cart | None
    lines: list = field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    discount: Decimal = Decimal("0.00")
    shipping: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    coupon: object = None
    coupon_error: str | None = None

    @property
    def item_count(self):
        return sum(line.quantity for line in self.lines)

    @property
    def is_empty(self):
        return not self.lines

    @property
    def has_problems(self):
        return any(line.problem for line in self.lines)


# ----------------------------------------------------------------- lookup
def _user_cart(user, create):
    cart = db.session.execute(db.select(Cart).where(Cart.user_id == user.id)).scalar_one_or_none()
    if cart is None and create:
        cart = Cart(user_id=user.id)
        db.session.add(cart)
        db.session.flush()
    return cart


def _session_cart(create):
    key = session.get(SESSION_KEY)
    cart = None
    if key:
        cart = db.session.execute(db.select(Cart).where(Cart.session_key == key)).scalar_one_or_none()
    if cart is None and create:
        key = secrets.token_urlsafe(32)
        session[SESSION_KEY] = key
        cart = Cart(session_key=key)
        db.session.add(cart)
        db.session.flush()
    return cart


def get_cart(create=False):
    if current_user.is_authenticated:
        return _user_cart(current_user, create)
    return _session_cart(create)


# ----------------------------------------------------------------- mutations
def add_item(product_id, quantity=1):
    """Add a product. Returns (ok: bool, message: str)."""
    product = db.session.get(Product, product_id)
    if product is None or not product.is_active:
        return False, "That product is unavailable."
    if product.stock < 1:
        return False, "Sorry, this piece is currently out of stock."
    quantity = max(1, min(int(quantity), MAX_QTY_PER_LINE))

    cart = get_cart(create=True)
    item = next((i for i in cart.items if i.product_id == product.id), None)
    current = item.quantity if item else 0
    new_qty = min(current + quantity, product.stock, MAX_QTY_PER_LINE)
    if new_qty == current:
        return False, f"You already have the maximum available quantity ({current}) in your bag."
    if item:
        item.quantity = new_qty
    else:
        cart.items.append(CartItem(product_id=product.id, quantity=new_qty))
    db.session.commit()
    if new_qty < current + quantity:
        return True, f"Only {product.stock} available — your bag now has {new_qty}."
    return True, f"{product.name} added to your bag."


def update_quantities(quantities):
    """quantities: {product_id: qty}. qty <= 0 removes the line. Returns list of notices."""
    cart = get_cart()
    notices = []
    if cart is None:
        return notices
    for item in list(cart.items):
        if item.product_id not in quantities:
            continue
        qty = quantities[item.product_id]
        if qty is None:
            continue
        if qty <= 0:
            cart.items.remove(item)
            continue
        limit = min(item.product.stock, MAX_QTY_PER_LINE)
        if limit <= 0:
            cart.items.remove(item)
            notices.append(f"{item.product.name} is out of stock and was removed.")
            continue
        if qty > limit:
            notices.append(f"Only {limit} of {item.product.name} available.")
            qty = limit
        item.quantity = qty
    db.session.commit()
    return notices


def remove_item(product_id):
    cart = get_cart()
    if cart is None:
        return False
    for item in list(cart.items):
        if item.product_id == product_id:
            cart.items.remove(item)
            db.session.commit()
            return True
    return False


def set_coupon(code):
    cart = get_cart(create=True)
    cart.coupon_code = code.strip().upper() if code else None
    db.session.commit()


def clear(cart):
    cart.items.clear()
    cart.coupon_code = None


def merge_guest_cart_into_user(user):
    """Called right after login/registration."""
    key = session.pop(SESSION_KEY, None)
    if not key:
        return
    guest = db.session.execute(db.select(Cart).where(Cart.session_key == key)).scalar_one_or_none()
    if guest is None:
        return
    target = _user_cart(user, create=True)
    existing = {i.product_id: i for i in target.items}
    for item in guest.items:
        cap = min(item.product.stock, MAX_QTY_PER_LINE)
        if item.product_id in existing:
            existing[item.product_id].quantity = max(1, min(existing[item.product_id].quantity + item.quantity, cap))
        elif cap > 0:
            target.items.append(CartItem(product_id=item.product_id, quantity=min(item.quantity, cap)))
    if guest.coupon_code and not target.coupon_code:
        target.coupon_code = guest.coupon_code
    db.session.delete(guest)
    db.session.commit()


# ----------------------------------------------------------------- pricing
def shipping_for(subtotal):
    if subtotal <= 0:
        return Decimal("0.00")
    threshold = to_money(current_app.config["FREE_SHIPPING_THRESHOLD"])
    return Decimal("0.00") if subtotal >= threshold else to_money(current_app.config["SHIPPING_FEE"])


def summarize(cart=None, user=None):
    if cart is None:
        cart = get_cart()
    summary = CartSummary(cart=cart)
    if cart is None:
        return summary

    subtotal = Decimal("0.00")
    for item in cart.items:
        product = item.product
        problem = None
        if not product.is_active:
            problem = "No longer available"
        elif product.stock <= 0:
            problem = "Out of stock"
        elif item.quantity > product.stock:
            problem = f"Only {product.stock} left"
        unit = to_money(product.price)
        line_total = to_money(unit * item.quantity)
        subtotal += line_total
        summary.lines.append(CartLine(item=item, product=product, quantity=item.quantity,
                                      unit_price=unit, line_total=line_total, problem=problem))
    summary.subtotal = to_money(subtotal)

    if cart.coupon_code:
        try:
            coupon, discount = validate_coupon(cart.coupon_code, user or current_user, summary.subtotal)
            summary.coupon, summary.discount = coupon, discount
        except CouponError as exc:
            summary.coupon_error = str(exc)

    after_discount = summary.subtotal - summary.discount
    summary.shipping = shipping_for(after_discount)
    summary.total = to_money(after_discount + summary.shipping)
    return summary


def cart_item_count():
    cart = get_cart()
    if cart is None:
        return 0
    return sum(i.quantity for i in cart.items)
