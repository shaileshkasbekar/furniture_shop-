from app.extensions import db
from app.models.base import Money, TimestampMixin, utcnow


class Coupon(TimestampMixin, db.Model):
    __tablename__ = "coupons"
    __table_args__ = (
        db.CheckConstraint("value > 0", name="value_positive"),
    )

    PERCENT = "percent"
    FIXED = "fixed"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True, index=True)
    description = db.Column(db.String(200))
    discount_type = db.Column(db.String(10), nullable=False, default=PERCENT)
    value = db.Column(Money, nullable=False)
    min_order_amount = db.Column(Money, nullable=False, default=0)
    max_discount_amount = db.Column(Money)          # cap for percent coupons
    usage_limit = db.Column(db.Integer)             # total uses across all customers
    per_user_limit = db.Column(db.Integer, nullable=False, default=1)
    used_count = db.Column(db.Integer, nullable=False, default=0)
    starts_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    usages = db.relationship("CouponUsage", back_populates="coupon", cascade="all, delete-orphan",
                             lazy="dynamic")

    @property
    def display_value(self):
        if self.discount_type == self.PERCENT:
            return f"{self.value.normalize():f}% off"
        return f"₹{self.value:,.0f} off"


class CouponUsage(db.Model):
    __tablename__ = "coupon_usages"

    id = db.Column(db.Integer, primary_key=True)
    coupon_id = db.Column(db.Integer, db.ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, unique=True)
    discount_amount = db.Column(Money, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    coupon = db.relationship("Coupon", back_populates="usages")


class InventoryMovement(db.Model):
    """Audit trail for every stock change."""
    __tablename__ = "inventory_movements"

    ORDER = "order"
    CANCEL = "cancel"
    RESTOCK = "restock"
    ADJUSTMENT = "adjustment"
    INITIAL = "initial"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    change = db.Column(db.Integer, nullable=False)
    stock_after = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(20), nullable=False)
    reference = db.Column(db.String(64))
    note = db.Column(db.String(255))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    product = db.relationship("Product")
    created_by = db.relationship("User")


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
