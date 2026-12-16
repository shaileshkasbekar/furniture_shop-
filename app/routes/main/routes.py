from flask import flash, redirect, render_template, url_for
from flask_login import current_user
from flask_wtf import FlaskForm
from wtforms import EmailField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, Length

from app.extensions import db, limiter
from app.models import Category, ContactMessage, Product
from app.routes.main import bp
from app.services import catalog_service
from app.utils.validators import lower_strip_filter, strip_filter


class ContactForm(FlaskForm):
    name = StringField("Your name", filters=[strip_filter], validators=[DataRequired(), Length(max=120)])
    email = EmailField("Email address", filters=[lower_strip_filter],
                       validators=[DataRequired(), Email(check_deliverability=False), Length(max=255)])
    subject = StringField("Subject", filters=[strip_filter], validators=[DataRequired(), Length(max=150)])
    message = TextAreaField("Message", filters=[strip_filter], validators=[DataRequired(), Length(min=10, max=3000)])
    submit = SubmitField("Send message")


def _products(order_by, limit=4, **filters):
    query = (db.select(Product).join(Category)
             .where(Product.is_active.is_(True), Category.is_active.is_(True)))
    if filters.get("featured"):
        query = query.where(Product.is_featured.is_(True))
    return db.session.execute(query.order_by(order_by, Product.id.desc()).limit(limit)).scalars().all()


@bp.route("/")
def index():
    return render_template(
        "main/index.html",
        featured=_products(Product.sold_count.desc(), limit=4, featured=True),
        new_arrivals=_products(Product.created_at.desc(), limit=8),
        best_sellers=_products(Product.sold_count.desc(), limit=4),
        categories=catalog_service.active_categories(),
        recently_viewed=catalog_service.recently_viewed(limit=4),
    )


@bp.route("/about")
def about():
    return render_template("main/about.html")


@bp.route("/contact", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def contact():
    form = ContactForm()
    if current_user.is_authenticated and not form.is_submitted():
        form.name.data = current_user.full_name
        form.email.data = current_user.email
    if form.validate_on_submit():
        db.session.add(ContactMessage(name=form.name.data, email=form.email.data,
                                      subject=form.subject.data, message=form.message.data))
        db.session.commit()
        flash("Thank you — your message has been received. We usually reply within one working day.", "success")
        return redirect(url_for("main.contact"))
    return render_template("main/contact.html", form=form)
