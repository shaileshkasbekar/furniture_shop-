from flask import abort, current_app, flash, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db, limiter
from app.models import Address, Order
from app.routes.orders import bp
from app.routes.orders.forms import NEW_ADDRESS, CancelOrderForm, CheckoutForm
from app.services import cart_service, order_service
from app.services.invoice_service import build_invoice
from app.services.payment import available_methods
from app.utils.helpers import safe_int


def _own_order_or_404(order_number):
    order = db.session.execute(
        db.select(Order).where(Order.order_number == order_number, Order.user_id == current_user.id)
    ).scalar_one_or_none()
    if order is None:  # 404 (not 403) so order numbers of other users are not revealed
        abort(404)
    return order


@bp.route("/checkout", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per minute", methods=["POST"])
def checkout():
    cart = cart_service.get_cart()
    summary = cart_service.summarize(cart)
    if summary.is_empty:
        flash("Your bag is empty.", "info")
        return redirect(url_for("products.shop"))
    if summary.has_problems:
        flash("Please review your bag — some items changed availability.", "warning")
        return redirect(url_for("cart.view"))

    form = CheckoutForm()
    addresses = current_user.addresses
    form.address_id.choices = [(a.id, f"{a.label}: {a.one_line()}") for a in addresses] + [(NEW_ADDRESS, "Use a new address")]
    methods = available_methods()
    form.payment_method.choices = [(code, label) for code, label, _ in methods]
    if request.method == "GET":
        default = current_user.default_address
        form.address_id.data = default.id if default else NEW_ADDRESS
        form.payment_method.data = methods[0][0]
        form.full_name.data = current_user.full_name
        form.phone.data = current_user.phone

    if form.validate_on_submit():
        if form.address_id.data and form.address_id.data != NEW_ADDRESS:
            address = next((a for a in addresses if a.id == form.address_id.data), None)
            if address is None:
                abort(400)
            shipping = {k: getattr(address, k) for k in
                        ("full_name", "phone", "line1", "line2", "city", "state", "postal_code", "country")}
        else:
            shipping = {k: getattr(form, k).data for k in
                        ("full_name", "phone", "line1", "line2", "city", "state", "postal_code", "country")}
            if form.save_address.data:
                db.session.add(Address(user_id=current_user.id, label="Home", is_default=not addresses, **shipping))
        try:
            order = order_service.place_order(current_user, cart, shipping, form.payment_method.data, form.notes.data)
        except order_service.OrderError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("cart.view"))
        return redirect(url_for("orders.success", order_number=order.order_number))

    return render_template("orders/checkout.html", form=form, summary=summary, methods=methods,
                           has_addresses=bool(addresses))


@bp.route("/success/<order_number>")
@login_required
def success(order_number):
    return render_template("orders/success.html", order=_own_order_or_404(order_number))


@bp.route("/")
@login_required
def history():
    page = safe_int(request.args.get("page"), 1, minimum=1)
    pagination = current_user.orders.paginate(page=page, per_page=10, error_out=False)
    return render_template("orders/history.html", pagination=pagination, orders=pagination.items)


@bp.route("/<order_number>")
@login_required
def detail(order_number):
    order = _own_order_or_404(order_number)
    return render_template("orders/detail.html", order=order, cancel_form=CancelOrderForm())


@bp.post("/<order_number>/cancel")
@login_required
def cancel(order_number):
    order = _own_order_or_404(order_number)
    form = CancelOrderForm()
    if form.validate_on_submit():
        try:
            order_service.cancel_order(order, current_user, form.reason.data)
            flash("Your order has been cancelled and any reserved stock released.", "success")
        except order_service.OrderError as exc:
            flash(str(exc), "danger")
    return redirect(url_for("orders.detail", order_number=order_number))


@bp.route("/<order_number>/invoice.pdf")
@login_required
def invoice(order_number):
    order = _own_order_or_404(order_number)
    response = make_response(build_invoice(order))
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="invoice-{order.order_number}.pdf"'
    current_app.logger.info("Invoice downloaded for order %s", order.order_number)
    return response
