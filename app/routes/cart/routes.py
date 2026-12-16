from flask import flash, jsonify, redirect, render_template, request, url_for

from app.routes.cart import bp
from app.services import cart_service
from app.services.coupon_service import CouponError, validate_coupon
from app.utils.helpers import is_safe_redirect, safe_int


def _back(default="cart.view"):
    target = request.form.get("next") or request.referrer
    return redirect(target if target and is_safe_redirect(target) else url_for(default))


@bp.route("/")
def view():
    summary = cart_service.summarize()
    return render_template("cart/cart.html", summary=summary)


@bp.post("/add/<int:product_id>")
def add(product_id):
    quantity = safe_int(request.form.get("quantity"), 1, minimum=1, maximum=cart_service.MAX_QTY_PER_LINE)
    ok, message = cart_service.add_item(product_id, quantity)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=ok, message=message, count=cart_service.cart_item_count())
    flash(message, "success" if ok else "warning")
    if request.form.get("buy_now") and ok:
        return redirect(url_for("cart.view"))
    return _back()


@bp.post("/update")
def update():
    quantities = {}
    for key, value in request.form.items():
        if key.startswith("qty_"):
            product_id = safe_int(key[4:])
            if product_id is not None:
                quantities[product_id] = safe_int(value, None, minimum=0, maximum=cart_service.MAX_QTY_PER_LINE)
    notices = cart_service.update_quantities(quantities)
    for notice in notices:
        flash(notice, "warning")
    if not notices:
        flash("Your bag has been updated.", "success")
    return redirect(url_for("cart.view"))


@bp.post("/remove/<int:product_id>")
def remove(product_id):
    if cart_service.remove_item(product_id):
        flash("Item removed from your bag.", "info")
    return redirect(url_for("cart.view"))


@bp.post("/coupon")
def apply_coupon():
    code = (request.form.get("code") or "").strip().upper()[:40]
    if not code:
        flash("Enter a coupon code.", "warning")
        return redirect(url_for("cart.view"))
    summary = cart_service.summarize()
    try:
        coupon, discount = validate_coupon(code, None, summary.subtotal)
    except CouponError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("cart.view"))
    cart_service.set_coupon(coupon.code)
    flash(f"Coupon {coupon.code} applied — you save ₹{discount:,.0f}.", "success")
    return _back()


@bp.post("/coupon/remove")
def remove_coupon():
    cart_service.set_coupon(None)
    flash("Coupon removed.", "info")
    return _back()
