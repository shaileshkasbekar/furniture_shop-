from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db, limiter
from app.models import Address, Order, OrderStatus, Product, Wishlist, WishlistItem
from app.routes.account import bp
from app.routes.account.forms import AddressForm, ChangePasswordForm, ProfileForm
from app.utils.helpers import is_safe_redirect

ADDRESS_FIELDS = ("label", "full_name", "phone", "line1", "line2", "city", "state", "postal_code", "country")


@bp.before_request
@login_required
def require_login():
    """Every account page needs a signed-in user."""


@bp.route("/")
def dashboard():
    orders = current_user.orders.limit(3).all()
    counts = {
        "orders": current_user.orders.count(),
        "active": current_user.orders.filter(Order.status.notin_(
            [OrderStatus.DELIVERED, OrderStatus.CANCELLED])).count(),
        "wishlist": len(current_user.wishlist.items) if current_user.wishlist else 0,
        "addresses": len(current_user.addresses),
    }
    return render_template("account/dashboard.html", orders=orders, counts=counts)


@bp.route("/profile", methods=["GET", "POST"])
def profile():
    form = ProfileForm(obj=current_user)
    password_form = ChangePasswordForm(prefix="pw")
    if form.submit.data and form.validate_on_submit():
        current_user.first_name = form.first_name.data
        current_user.last_name = form.last_name.data or ""
        current_user.phone = form.phone.data or None
        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("account.profile"))
    return render_template("account/profile.html", form=form, password_form=password_form)


@bp.post("/password")
@limiter.limit("5 per minute")
def change_password():
    form = ProfileForm(obj=current_user)
    password_form = ChangePasswordForm(prefix="pw")
    if password_form.validate_on_submit():
        if not current_user.check_password(password_form.current_password.data):
            password_form.current_password.errors.append("Current password is incorrect.")
        else:
            current_user.set_password(password_form.password.data)
            db.session.commit()
            flash("Password changed.", "success")
            return redirect(url_for("account.profile"))
    return render_template("account/profile.html", form=form, password_form=password_form), 400


# ------------------------------------------------------------------ addresses
def _own_address(address_id):
    address = db.session.get(Address, address_id)
    if address is None or address.user_id != current_user.id:
        abort(404)
    return address


def _set_default(address):
    for other in current_user.addresses:
        other.is_default = other.id == address.id


@bp.route("/addresses")
def addresses():
    return render_template("account/addresses.html", addresses=current_user.addresses)


@bp.route("/addresses/new", methods=["GET", "POST"])
def new_address():
    form = AddressForm()
    if request.method == "GET":
        form.full_name.data = current_user.full_name
        form.phone.data = current_user.phone
    if form.validate_on_submit():
        address = Address(user_id=current_user.id, **{f: getattr(form, f).data or None for f in ADDRESS_FIELDS})
        db.session.add(address)
        db.session.flush()
        if form.is_default.data or len(current_user.addresses) == 1:
            _set_default(address)
        db.session.commit()
        flash("Address saved.", "success")
        return redirect(url_for("account.addresses"))
    return render_template("account/address_form.html", form=form, title="Add an address")


@bp.route("/addresses/<int:address_id>/edit", methods=["GET", "POST"])
def edit_address(address_id):
    address = _own_address(address_id)
    form = AddressForm(obj=address)
    if form.validate_on_submit():
        for field in ADDRESS_FIELDS:
            setattr(address, field, getattr(form, field).data or None)
        if form.is_default.data:
            _set_default(address)
        db.session.commit()
        flash("Address updated.", "success")
        return redirect(url_for("account.addresses"))
    return render_template("account/address_form.html", form=form, title="Edit address")


@bp.post("/addresses/<int:address_id>/default")
def default_address(address_id):
    _set_default(_own_address(address_id))
    db.session.commit()
    flash("Default address updated.", "success")
    return redirect(url_for("account.addresses"))


@bp.post("/addresses/<int:address_id>/delete")
def delete_address(address_id):
    address = _own_address(address_id)
    was_default = address.is_default
    db.session.delete(address)
    db.session.flush()
    db.session.expire(current_user, ["addresses"])
    if was_default and current_user.addresses:
        current_user.addresses[0].is_default = True
    db.session.commit()
    flash("Address removed.", "info")
    return redirect(url_for("account.addresses"))


# ------------------------------------------------------------------ wishlist
@bp.route("/wishlist")
def wishlist():
    items = current_user.wishlist.items if current_user.wishlist else []
    return render_template("account/wishlist.html", items=items)


@bp.post("/wishlist/<int:product_id>")
def toggle_wishlist(product_id):
    product = db.session.get(Product, product_id)
    if product is None or not product.is_active:
        abort(404)
    wishlist = current_user.wishlist
    if wishlist is None:
        wishlist = Wishlist(user_id=current_user.id)
        db.session.add(wishlist)
        db.session.flush()
    existing = next((i for i in wishlist.items if i.product_id == product_id), None)
    if existing:
        wishlist.items.remove(existing)
        message, saved = f"{product.name} removed from your wishlist.", False
    else:
        wishlist.items.append(WishlistItem(product_id=product_id))
        message, saved = f"{product.name} saved to your wishlist.", True
    db.session.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=True, saved=saved, message=message, count=len(wishlist.items))
    flash(message, "success" if saved else "info")
    target = request.form.get("next") or request.referrer
    return redirect(target if target and is_safe_redirect(target) else url_for("account.wishlist"))
