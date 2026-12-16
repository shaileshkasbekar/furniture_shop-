from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField, DateTimeLocalField, DecimalField, IntegerField, SelectField, StringField, SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional, Regexp, URL, ValidationError

from app.models import Coupon, InventoryMovement
from app.utils.validators import strip_filter


def upper_strip(value):
    return value.strip().upper() if isinstance(value, str) else value


class ProductForm(FlaskForm):
    name = StringField("Product name", filters=[strip_filter], validators=[DataRequired(), Length(max=150)])
    category_id = SelectField("Category", coerce=int, validators=[DataRequired()])
    sku = StringField("SKU", filters=[upper_strip], validators=[
        DataRequired(), Length(max=40), Regexp(r"^[A-Z0-9-]+$", message="Use letters, numbers and dashes.")])
    short_description = StringField("Short description", filters=[strip_filter], validators=[Optional(), Length(max=255)])
    description = TextAreaField("Full description", filters=[strip_filter], validators=[DataRequired(), Length(max=10000)])
    price = DecimalField("Price (₹)", places=2, validators=[DataRequired(), NumberRange(min=0, max=10_000_000)])
    compare_at_price = DecimalField("Compare-at price (₹)", places=2,
                                    validators=[Optional(), NumberRange(min=0, max=10_000_000)])
    stock = IntegerField("Opening stock", default=0, validators=[Optional(), NumberRange(min=0, max=100_000)])
    material = StringField("Material", filters=[strip_filter], validators=[Optional(), Length(max=120)])
    dimensions = StringField("Dimensions", filters=[strip_filter], validators=[Optional(), Length(max=120)])
    color = StringField("Colour", filters=[strip_filter], validators=[Optional(), Length(max=60)])
    image_urls = TextAreaField("Image URLs (one per line, first is the main image)", filters=[strip_filter],
                               validators=[Optional(), Length(max=5000)])
    image_file = FileField("Or upload an image", validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only.")])
    is_active = BooleanField("Visible in store", default=True)
    is_featured = BooleanField("Featured on homepage")
    submit = SubmitField("Save product")

    def validate_compare_at_price(self, field):
        if field.data is not None and self.price.data is not None and field.data <= self.price.data:
            raise ValidationError("Compare-at price must be higher than the selling price (or leave it empty).")

    def validate_image_urls(self, field):
        for line in (field.data or "").splitlines():
            line = line.strip()
            if line and not (line.startswith("https://") or line.startswith("/static/")):
                raise ValidationError(f"Image URLs must start with https:// — check “{line[:60]}”.")
            if len(line) > 500:
                raise ValidationError("Each image URL must be under 500 characters.")


class CategoryForm(FlaskForm):
    name = StringField("Name", filters=[strip_filter], validators=[DataRequired(), Length(max=80)])
    description = StringField("Description", filters=[strip_filter], validators=[Optional(), Length(max=300)])
    image_url = StringField("Image URL", filters=[strip_filter],
                            validators=[Optional(), URL(require_tld=True), Length(max=500)])
    position = IntegerField("Display order", default=0, validators=[Optional(), NumberRange(min=0, max=999)])
    is_active = BooleanField("Visible in store", default=True)
    submit = SubmitField("Save category")


class StockAdjustForm(FlaskForm):
    change = IntegerField("Quantity change (+ to add, − to remove)",
                          validators=[DataRequired(message="Enter a non-zero number."), NumberRange(min=-100_000, max=100_000)])
    reason = SelectField("Reason", choices=[(InventoryMovement.RESTOCK, "Restock / delivery received"),
                                            (InventoryMovement.ADJUSTMENT, "Correction / damaged / lost")])
    note = StringField("Note", filters=[strip_filter], validators=[Optional(), Length(max=255)])
    submit = SubmitField("Apply")

    def validate_change(self, field):
        if field.data == 0:
            raise ValidationError("Enter a non-zero number.")


class OrderStatusForm(FlaskForm):
    status = SelectField("New status", validators=[DataRequired()])
    note = StringField("Note for the timeline (optional)", filters=[strip_filter], validators=[Optional(), Length(max=255)])
    submit = SubmitField("Update status")


class CouponForm(FlaskForm):
    code = StringField("Code", filters=[upper_strip], validators=[
        DataRequired(), Length(min=3, max=40), Regexp(r"^[A-Z0-9_-]+$", message="Use letters, numbers, - and _.")])
    description = StringField("Description", filters=[strip_filter], validators=[Optional(), Length(max=200)])
    discount_type = SelectField("Type", choices=[(Coupon.PERCENT, "Percentage"), (Coupon.FIXED, "Fixed amount (₹)")])
    value = DecimalField("Value", places=2, validators=[DataRequired(), NumberRange(min=0.01, max=1_000_000)])
    min_order_amount = DecimalField("Minimum order (₹)", places=2, default=0, validators=[Optional(), NumberRange(min=0)])
    max_discount_amount = DecimalField("Maximum discount (₹, percentage coupons)", places=2,
                                       validators=[Optional(), NumberRange(min=0)])
    usage_limit = IntegerField("Total usage limit", validators=[Optional(), NumberRange(min=1)])
    per_user_limit = IntegerField("Uses per customer", default=1, validators=[DataRequired(), NumberRange(min=1, max=100)])
    starts_at = DateTimeLocalField("Starts", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    expires_at = DateTimeLocalField("Expires", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    is_active = BooleanField("Active", default=True)
    submit = SubmitField("Save coupon")

    def validate_value(self, field):
        if self.discount_type.data == Coupon.PERCENT and field.data and field.data > 90:
            raise ValidationError("Percentage discounts cannot exceed 90%.")

    def validate_expires_at(self, field):
        if field.data and self.starts_at.data and field.data <= self.starts_at.data:
            raise ValidationError("Expiry must be after the start date.")
