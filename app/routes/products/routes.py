from flask import abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length

from app.extensions import db, limiter
from app.models import Product, Review
from app.routes.products import bp
from app.services import catalog_service
from app.services.order_service import user_has_purchased
from app.utils.helpers import safe_decimal, safe_int
from app.utils.validators import strip_filter


class ReviewForm(FlaskForm):
    rating = SelectField("Rating", coerce=int, choices=[(5, "5 — Love it"), (4, "4 — Very good"),
                                                        (3, "3 — Good"), (2, "2 — Fair"), (1, "1 — Poor")],
                         validators=[DataRequired()])
    title = StringField("Headline", filters=[strip_filter], validators=[DataRequired(), Length(max=120)])
    body = TextAreaField("Your review", filters=[strip_filter], validators=[DataRequired(), Length(min=10, max=2000)])
    submit = SubmitField("Submit review")


@bp.route("/shop")
def shop():
    args = request.args
    q = args.get("q", "").strip()[:100]
    category = args.get("category", "").strip()[:90]
    min_price = safe_decimal(args.get("min_price"))
    max_price = safe_decimal(args.get("max_price"))
    sort = args.get("sort", "newest")
    if sort not in catalog_service.SORT_OPTIONS:
        sort = "newest"
    in_stock = args.get("in_stock") == "1"
    page = safe_int(args.get("page"), 1, minimum=1)

    query = catalog_service.product_query(q=q, category=category, min_price=min_price, max_price=max_price,
                                          in_stock=in_stock, sort=sort)
    pagination = db.paginate(query, page=page, per_page=current_app.config["PRODUCTS_PER_PAGE"], error_out=False)
    categories = catalog_service.active_categories()
    current_category = next((c for c in categories if c.slug == category), None)
    return render_template(
        "products/shop.html", pagination=pagination, products=pagination.items, categories=categories,
        current_category=current_category,
        filters={"q": q, "category": category, "min_price": args.get("min_price", ""),
                 "max_price": args.get("max_price", ""), "sort": sort, "in_stock": in_stock},
        sort_options=catalog_service.SORT_OPTIONS, price_bounds=catalog_service.price_bounds(),
    )


@bp.get("/api/search")
@limiter.limit("60 per minute")
def search_suggestions():
    """Live-search suggestions for the header search box (JSON)."""
    q = request.args.get("q", "").strip()[:100]
    if len(q) < 2:
        return jsonify(results=[])
    products = db.session.execute(catalog_service.product_query(q=q, sort="popular").limit(6)).scalars().all()
    from app.utils.filters import inr
    return jsonify(results=[{
        "name": p.name, "category": p.category.name, "price": inr(p.price),
        "url": url_for("products.detail", slug=p.slug),
        "image": p.primary_image or url_for("static", filename="img/placeholder.svg"),
    } for p in products], all_url=url_for("products.shop", q=q))


@bp.route("/product/<int:product_id>")
def legacy_detail(product_id):
    """Old URLs from the original site (/product/<id>) keep working."""
    product = db.session.get(Product, product_id)
    if product is None or not product.is_active:
        abort(404)
    return redirect(url_for("products.detail", slug=product.slug), code=301)


@bp.route("/products/<slug>")
def detail(slug):
    product = catalog_service.get_active_product(slug)
    if product is None:
        abort(404)
    page = safe_int(request.args.get("reviews"), 1, minimum=1)
    reviews = (product.reviews.filter(Review.is_approved.is_(True))
               .order_by(Review.created_at.desc())
               .paginate(page=page, per_page=5, error_out=False))

    user_review = None
    can_review = False
    if current_user.is_authenticated:
        user_review = product.reviews.filter(Review.user_id == current_user.id).first()
        can_review = user_review is None

    recent = catalog_service.recently_viewed(exclude_id=product.id)
    catalog_service.remember_viewed(product.id)
    return render_template("products/detail.html", product=product, reviews=reviews,
                           review_form=ReviewForm(), can_review=can_review, user_review=user_review,
                           related=catalog_service.related_products(product), recently_viewed=recent)


@bp.post("/products/<slug>/reviews")
@login_required
@limiter.limit("10 per hour")
def add_review(slug):
    product = catalog_service.get_active_product(slug)
    if product is None:
        abort(404)
    form = ReviewForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
        return redirect(url_for("products.detail", slug=slug, _anchor="reviews"))
    if product.reviews.filter(Review.user_id == current_user.id).first():
        flash("You have already reviewed this product.", "info")
        return redirect(url_for("products.detail", slug=slug, _anchor="reviews"))

    db.session.add(Review(user_id=current_user.id, product_id=product.id, rating=form.rating.data,
                          title=form.title.data, body=form.body.data,
                          is_verified_purchase=user_has_purchased(current_user, product.id)))
    db.session.flush()
    catalog_service.refresh_rating(product)
    db.session.commit()
    flash("Thank you for your review!", "success")
    return redirect(url_for("products.detail", slug=slug, _anchor="reviews"))


@bp.post("/products/<slug>/reviews/delete")
@login_required
def delete_review(slug):
    product = catalog_service.get_active_product(slug)
    if product is None:
        abort(404)
    review = product.reviews.filter(Review.user_id == current_user.id).first()
    if review:
        db.session.delete(review)
        db.session.flush()
        catalog_service.refresh_rating(product)
        db.session.commit()
        flash("Your review was removed.", "info")
    return redirect(url_for("products.detail", slug=slug, _anchor="reviews"))
