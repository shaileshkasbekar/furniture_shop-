import logging

from flask import abort, current_app, flash, make_response, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import (
    Category, ContactMessage, Coupon, InventoryMovement, Order, OrderItem, OrderStatus, Product, ProductImage,
    Role, User,
)
from app.routes.admin import bp
from app.routes.admin.forms import CategoryForm, CouponForm, OrderStatusForm, ProductForm, StockAdjustForm
from app.services import analytics_service, inventory_service, order_service
from app.services.invoice_service import build_invoice
from app.utils.decorators import admin_required
from app.utils.helpers import safe_int, unique_slug
from app.utils.uploads import UploadError, save_product_image

log = logging.getLogger(__name__)


@bp.before_request
def guard():
    """Every admin endpoint (except the login shortcut) requires an administrator."""
    if request.endpoint == "admin.login":
        return None
    return admin_required(lambda: None)()


def _page():
    return safe_int(request.args.get("page"), 1, minimum=1)


def _per_page():
    return current_app.config["ADMIN_PER_PAGE"]


@bp.route("/login")
def login():
    if current_user.is_authenticated and current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("auth.login", admin=1, next=url_for("admin.dashboard")))


# ------------------------------------------------------------------ dashboard
@bp.route("/")
def dashboard():
    threshold = current_app.config["LOW_STOCK_THRESHOLD"]
    return render_template(
        "admin/dashboard.html",
        stats=analytics_service.overview(),
        revenue=analytics_service.revenue_by_day(30),
        status_chart=analytics_service.orders_by_status(),
        top_products=analytics_service.top_products(),
        recent_orders=analytics_service.recent_orders(),
        low_stock=inventory_service.low_stock_products(threshold, limit=6),
        unread_messages=db.session.execute(
            db.select(db.func.count(ContactMessage.id)).where(ContactMessage.is_read.is_(False))).scalar_one(),
    )


# ------------------------------------------------------------------ products
def _category_choices():
    categories = db.session.execute(db.select(Category).order_by(Category.position, Category.name)).scalars().all()
    return [(c.id, c.name + ("" if c.is_active else " (hidden)")) for c in categories]


def _apply_images(product, form):
    urls = [u.strip() for u in (form.image_urls.data or "").splitlines() if u.strip()]
    if form.image_file.data:
        urls.append(save_product_image(form.image_file.data))  # may raise UploadError
    product.images.clear()
    db.session.flush()
    for position, url in enumerate(dict.fromkeys(urls)):  # de-duplicate, keep order
        product.images.append(ProductImage(url=url, alt_text=product.name, position=position, is_primary=position == 0))


def _sku_taken(sku, exclude_id=None):
    query = db.select(Product.id).where(Product.sku == sku)
    if exclude_id:
        query = query.where(Product.id != exclude_id)
    return db.session.execute(query).first() is not None


@bp.route("/products")
def products():
    q = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "")
    query = db.select(Product).join(Category)
    if q:
        like = f"%{q}%"
        query = query.where(db.or_(Product.name.ilike(like), Product.sku.ilike(like)))
    if status == "active":
        query = query.where(Product.is_active.is_(True))
    elif status == "archived":
        query = query.where(Product.is_active.is_(False))
    elif status == "low":
        query = query.where(Product.stock <= current_app.config["LOW_STOCK_THRESHOLD"])
    pagination = db.paginate(query.order_by(Product.created_at.desc()), page=_page(), per_page=_per_page(),
                             error_out=False)
    return render_template("admin/products.html", pagination=pagination, q=q, status=status)


@bp.route("/products/new", methods=["GET", "POST"])
def new_product():
    form = ProductForm()
    form.category_id.choices = _category_choices()
    if not form.category_id.choices:
        flash("Create a category first.", "warning")
        return redirect(url_for("admin.new_category"))
    if form.validate_on_submit():
        if _sku_taken(form.sku.data):
            form.sku.errors.append("This SKU is already used.")
        else:
            product = Product(
                name=form.name.data, slug=unique_slug(Product, form.name.data), sku=form.sku.data,
                category_id=form.category_id.data, short_description=form.short_description.data or "",
                description=form.description.data, price=form.price.data,
                compare_at_price=form.compare_at_price.data, stock=0, material=form.material.data or None,
                dimensions=form.dimensions.data or None, color=form.color.data or None,
                is_active=form.is_active.data, is_featured=form.is_featured.data)
            db.session.add(product)
            try:
                _apply_images(product, form)
                db.session.flush()
                if form.stock.data:
                    inventory_service.change_stock(product.id, form.stock.data, InventoryMovement.INITIAL,
                                                   note="Opening stock", user_id=current_user.id)
                db.session.commit()
            except UploadError as exc:
                db.session.rollback()
                form.image_file.errors.append(str(exc))
                return render_template("admin/product_form.html", form=form, product=None)
            log.info("Admin %s created product %s", current_user.id, product.id)
            flash(f"“{product.name}” created.", "success")
            return redirect(url_for("admin.products"))
    return render_template("admin/product_form.html", form=form, product=None)


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def edit_product(product_id):
    product = db.session.get(Product, product_id) or abort(404)
    form = ProductForm(obj=product)
    form.category_id.choices = _category_choices()
    if request.method == "GET":
        form.image_urls.data = "\n".join(img.url for img in product.images)
    if form.validate_on_submit():
        if _sku_taken(form.sku.data, exclude_id=product.id):
            form.sku.errors.append("This SKU is already used.")
        else:
            if form.name.data != product.name:
                product.slug = unique_slug(Product, form.name.data, exclude_id=product.id)
            for field in ("name", "sku", "category_id", "description", "price", "compare_at_price",
                          "is_active", "is_featured"):
                setattr(product, field, getattr(form, field).data)
            product.short_description = form.short_description.data or ""
            for field in ("material", "dimensions", "color"):
                setattr(product, field, getattr(form, field).data or None)
            try:
                _apply_images(product, form)
                db.session.commit()
            except UploadError as exc:
                db.session.rollback()
                form.image_file.errors.append(str(exc))
                return render_template("admin/product_form.html", form=form, product=product)
            flash("Product updated.", "success")
            return redirect(url_for("admin.products"))
    return render_template("admin/product_form.html", form=form, product=product)


@bp.post("/products/<int:product_id>/toggle")
def toggle_product(product_id):
    product = db.session.get(Product, product_id) or abort(404)
    product.is_active = not product.is_active
    db.session.commit()
    flash(f"“{product.name}” is now {'visible' if product.is_active else 'archived'}.", "success")
    return redirect(request.referrer or url_for("admin.products"))


@bp.post("/products/<int:product_id>/delete")
def delete_product(product_id):
    product = db.session.get(Product, product_id) or abort(404)
    ordered = db.session.execute(db.select(OrderItem.id).where(OrderItem.product_id == product.id).limit(1)).first()
    if ordered:
        product.is_active = False
        db.session.commit()
        flash("This product appears in past orders, so it was archived instead of deleted.", "warning")
    else:
        db.session.delete(product)
        db.session.commit()
        flash("Product deleted.", "success")
    return redirect(url_for("admin.products"))


# ------------------------------------------------------------------ categories
@bp.route("/categories")
def categories():
    rows = db.session.execute(
        db.select(Category, db.func.count(Product.id))
        .outerjoin(Product).group_by(Category.id).order_by(Category.position, Category.name)
    ).all()
    return render_template("admin/categories.html", rows=rows)


def _category_name_taken(name, exclude_id=None):
    query = db.select(Category.id).where(db.func.lower(Category.name) == name.lower())
    if exclude_id:
        query = query.where(Category.id != exclude_id)
    return db.session.execute(query).first() is not None


@bp.route("/categories/new", methods=["GET", "POST"])
def new_category():
    form = CategoryForm()
    if form.validate_on_submit():
        if _category_name_taken(form.name.data):
            form.name.errors.append("A category with this name already exists.")
        else:
            db.session.add(Category(name=form.name.data, slug=unique_slug(Category, form.name.data),
                                    description=form.description.data or None, image_url=form.image_url.data or None,
                                    position=form.position.data or 0, is_active=form.is_active.data))
            db.session.commit()
            flash("Category created.", "success")
            return redirect(url_for("admin.categories"))
    return render_template("admin/category_form.html", form=form, category=None)


@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
def edit_category(category_id):
    category = db.session.get(Category, category_id) or abort(404)
    form = CategoryForm(obj=category)
    if form.validate_on_submit():
        if _category_name_taken(form.name.data, exclude_id=category.id):
            form.name.errors.append("A category with this name already exists.")
        else:
            if form.name.data != category.name:
                category.slug = unique_slug(Category, form.name.data, exclude_id=category.id)
            category.name = form.name.data
            category.description = form.description.data or None
            category.image_url = form.image_url.data or None
            category.position = form.position.data or 0
            category.is_active = form.is_active.data
            db.session.commit()
            flash("Category updated.", "success")
            return redirect(url_for("admin.categories"))
    return render_template("admin/category_form.html", form=form, category=category)


@bp.post("/categories/<int:category_id>/delete")
def delete_category(category_id):
    category = db.session.get(Category, category_id) or abort(404)
    if category.products.count():
        flash("Move or delete this category's products first (or hide the category).", "warning")
    else:
        db.session.delete(category)
        db.session.commit()
        flash("Category deleted.", "success")
    return redirect(url_for("admin.categories"))


# ------------------------------------------------------------------ inventory
@bp.route("/inventory")
def inventory():
    threshold = current_app.config["LOW_STOCK_THRESHOLD"]
    only_low = request.args.get("low") == "1"
    q = request.args.get("q", "").strip()[:100]
    query = db.select(Product)
    if q:
        query = query.where(db.or_(Product.name.ilike(f"%{q}%"), Product.sku.ilike(f"%{q}%")))
    if only_low:
        query = query.where(Product.stock <= threshold)
    pagination = db.paginate(query.order_by(Product.stock, Product.name), page=_page(), per_page=_per_page(),
                             error_out=False)
    movements = db.session.execute(
        db.select(InventoryMovement).order_by(InventoryMovement.created_at.desc(), InventoryMovement.id.desc()).limit(15)
    ).scalars().all()
    return render_template("admin/inventory.html", pagination=pagination, threshold=threshold, only_low=only_low,
                           movements=movements, form=StockAdjustForm(), q=q)


@bp.post("/inventory/<int:product_id>/adjust")
def adjust_stock(product_id):
    product = db.session.get(Product, product_id) or abort(404)
    form = StockAdjustForm()
    if form.validate_on_submit():
        try:
            after = inventory_service.change_stock(product.id, form.change.data, form.reason.data,
                                                   note=form.note.data, user_id=current_user.id)
            db.session.commit()
            flash(f"Stock for “{product.name}” is now {after}.", "success")
        except inventory_service.StockError:
            db.session.rollback()
            flash("Stock cannot go below zero.", "danger")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
    return redirect(request.referrer or url_for("admin.inventory"))


# ------------------------------------------------------------------ customers
@bp.route("/customers")
def customers():
    q = request.args.get("q", "").strip()[:100]
    query = db.select(User)
    if q:
        like = f"%{q}%"
        query = query.where(db.or_(User.email.ilike(like), User.first_name.ilike(like), User.last_name.ilike(like)))
    pagination = db.paginate(query.order_by(User.created_at.desc()), page=_page(), per_page=_per_page(), error_out=False)
    ids = [u.id for u in pagination.items]
    stats = {}
    if ids:
        stats = {uid: (count, total) for uid, count, total in db.session.execute(
            db.select(Order.user_id, db.func.count(Order.id), db.func.coalesce(db.func.sum(Order.total_amount), 0))
            .where(Order.user_id.in_(ids), Order.status != OrderStatus.CANCELLED).group_by(Order.user_id)).all()}
    return render_template("admin/customers.html", pagination=pagination, q=q, stats=stats)


@bp.route("/customers/<int:user_id>")
def customer_detail(user_id):
    user = db.session.get(User, user_id) or abort(404)
    return render_template("admin/customer_detail.html", customer=user, orders=user.orders.limit(20).all())


@bp.post("/customers/<int:user_id>/toggle-active")
def toggle_customer(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("You cannot disable your own account.", "danger")
    else:
        user.is_active_account = not user.is_active_account
        db.session.commit()
        log.info("Admin %s set user %s active=%s", current_user.id, user.id, user.is_active_account)
        flash(f"Account {'enabled' if user.is_active_account else 'disabled'}.", "success")
    return redirect(url_for("admin.customer_detail", user_id=user.id))


@bp.post("/customers/<int:user_id>/toggle-admin")
def toggle_admin(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("You cannot change your own role.", "danger")
    else:
        user.role = Role.CUSTOMER if user.is_admin else Role.ADMIN
        db.session.commit()
        log.info("Admin %s set user %s role=%s", current_user.id, user.id, user.role)
        flash(f"Role changed to {user.role}.", "success")
    return redirect(url_for("admin.customer_detail", user_id=user.id))


# ------------------------------------------------------------------ orders
@bp.route("/orders")
def orders():
    status = request.args.get("status", "")
    q = request.args.get("q", "").strip()[:100]
    query = db.select(Order)
    if status in OrderStatus.LABELS:
        query = query.where(Order.status == status)
    if q:
        like = f"%{q}%"
        query = query.where(db.or_(Order.order_number.ilike(like), Order.email.ilike(like),
                                   Order.customer_name.ilike(like)))
    pagination = db.paginate(query.order_by(Order.created_at.desc()), page=_page(), per_page=_per_page(),
                             error_out=False)
    return render_template("admin/orders.html", pagination=pagination, status=status, q=q,
                           statuses=OrderStatus.LABELS)


def _get_order(order_number):
    order = db.session.execute(db.select(Order).where(Order.order_number == order_number)).scalar_one_or_none()
    if order is None:
        abort(404)
    return order


@bp.route("/orders/<order_number>")
def order_detail(order_number):
    order = _get_order(order_number)
    form = OrderStatusForm()
    form.status.choices = [(s, OrderStatus.label(s)) for s in order.allowed_next_statuses]
    return render_template("admin/order_detail.html", order=order, form=form)


@bp.post("/orders/<order_number>/status")
def update_order_status(order_number):
    order = _get_order(order_number)
    form = OrderStatusForm()
    form.status.choices = [(s, OrderStatus.label(s)) for s in order.allowed_next_statuses]
    if form.validate_on_submit():
        try:
            order_service.update_status(order, form.status.data, current_user, form.note.data)
            flash(f"Order {order.order_number} is now “{order.status_label}”.", "success")
        except order_service.OrderError as exc:
            flash(str(exc), "danger")
    else:
        flash("Choose a valid next status.", "danger")
    return redirect(url_for("admin.order_detail", order_number=order_number))


@bp.route("/orders/<order_number>/invoice.pdf")
def order_invoice(order_number):
    order = _get_order(order_number)
    response = make_response(build_invoice(order))
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'inline; filename="invoice-{order.order_number}.pdf"'
    return response


# ------------------------------------------------------------------ coupons
@bp.route("/coupons")
def coupons():
    items = db.session.execute(db.select(Coupon).order_by(Coupon.created_at.desc())).scalars().all()
    return render_template("admin/coupons.html", coupons=items)


def _code_taken(code, exclude_id=None):
    query = db.select(Coupon.id).where(Coupon.code == code)
    if exclude_id:
        query = query.where(Coupon.id != exclude_id)
    return db.session.execute(query).first() is not None


COUPON_FIELDS = ("code", "description", "discount_type", "value", "min_order_amount", "max_discount_amount",
                 "usage_limit", "per_user_limit", "starts_at", "expires_at", "is_active")


def _fill_coupon(coupon, form):
    for field in COUPON_FIELDS:
        setattr(coupon, field, getattr(form, field).data)
    coupon.min_order_amount = form.min_order_amount.data or 0
    coupon.description = form.description.data or None


@bp.route("/coupons/new", methods=["GET", "POST"])
def new_coupon():
    form = CouponForm()
    if form.validate_on_submit():
        if _code_taken(form.code.data):
            form.code.errors.append("This code already exists.")
        else:
            coupon = Coupon()
            _fill_coupon(coupon, form)
            db.session.add(coupon)
            db.session.commit()
            flash(f"Coupon {coupon.code} created.", "success")
            return redirect(url_for("admin.coupons"))
    return render_template("admin/coupon_form.html", form=form, coupon=None)


@bp.route("/coupons/<int:coupon_id>/edit", methods=["GET", "POST"])
def edit_coupon(coupon_id):
    coupon = db.session.get(Coupon, coupon_id) or abort(404)
    form = CouponForm(obj=coupon)
    if form.validate_on_submit():
        if _code_taken(form.code.data, exclude_id=coupon.id):
            form.code.errors.append("This code already exists.")
        else:
            _fill_coupon(coupon, form)
            db.session.commit()
            flash("Coupon updated.", "success")
            return redirect(url_for("admin.coupons"))
    return render_template("admin/coupon_form.html", form=form, coupon=coupon)


@bp.post("/coupons/<int:coupon_id>/delete")
def delete_coupon(coupon_id):
    coupon = db.session.get(Coupon, coupon_id) or abort(404)
    if coupon.used_count or coupon.usages.count():
        coupon.is_active = False
        flash("This coupon has been used, so it was deactivated instead of deleted.", "warning")
    else:
        db.session.delete(coupon)
        flash("Coupon deleted.", "success")
    db.session.commit()
    return redirect(url_for("admin.coupons"))


# ------------------------------------------------------------------ messages
@bp.route("/messages")
def messages():
    pagination = db.paginate(db.select(ContactMessage).order_by(ContactMessage.created_at.desc()),
                             page=_page(), per_page=_per_page(), error_out=False)
    return render_template("admin/messages.html", pagination=pagination)


@bp.post("/messages/<int:message_id>/read")
def mark_message_read(message_id):
    message = db.session.get(ContactMessage, message_id) or abort(404)
    message.is_read = not message.is_read
    db.session.commit()
    return redirect(request.referrer or url_for("admin.messages"))
