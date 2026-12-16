from app.extensions import db
from app.models.base import Money, TimestampMixin, utcnow


class OrderStatus:
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

    LABELS = {
        PENDING: "Order placed",
        CONFIRMED: "Confirmed",
        PROCESSING: "Being prepared",
        SHIPPED: "Shipped",
        OUT_FOR_DELIVERY: "Out for delivery",
        DELIVERED: "Delivered",
        CANCELLED: "Cancelled",
    }
    # Linear tracking path shown to customers
    FLOW = [PENDING, CONFIRMED, PROCESSING, SHIPPED, OUT_FOR_DELIVERY, DELIVERED]

    # Allowed admin transitions
    TRANSITIONS = {
        PENDING: {CONFIRMED, CANCELLED},
        CONFIRMED: {PROCESSING, CANCELLED},
        PROCESSING: {SHIPPED, CANCELLED},
        SHIPPED: {OUT_FOR_DELIVERY, DELIVERED},
        OUT_FOR_DELIVERY: {DELIVERED},
        DELIVERED: set(),
        CANCELLED: set(),
    }
    # Customers may cancel only before the order is being prepared
    CUSTOMER_CANCELLABLE = {PENDING, CONFIRMED}

    @classmethod
    def label(cls, status):
        return cls.LABELS.get(status, status.replace("_", " ").title())


class PaymentStatus:
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


class Order(TimestampMixin, db.Model):
    __tablename__ = "orders"
    __table_args__ = (
        db.CheckConstraint("total_amount >= 0", name="total_non_negative"),
        db.Index("ix_orders_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(32), nullable=False, unique=True, index=True)
    # Nullable only so that orders imported from the legacy guest checkout can be kept.
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)

    customer_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    ship_line1 = db.Column(db.String(200), nullable=False)
    ship_line2 = db.Column(db.String(200))
    ship_city = db.Column(db.String(80), nullable=False, default="")
    ship_state = db.Column(db.String(80), nullable=False, default="")
    ship_postal_code = db.Column(db.String(12), nullable=False, default="")
    ship_country = db.Column(db.String(60), nullable=False, default="India")

    subtotal = db.Column(Money, nullable=False)
    discount_amount = db.Column(Money, nullable=False, default=0)
    shipping_fee = db.Column(Money, nullable=False, default=0)
    total_amount = db.Column(Money, nullable=False)

    coupon_id = db.Column(db.Integer, db.ForeignKey("coupons.id", ondelete="SET NULL"))
    coupon_code = db.Column(db.String(40))

    status = db.Column(db.String(30), nullable=False, default=OrderStatus.PENDING, index=True)
    payment_method = db.Column(db.String(30), nullable=False, default="cod")
    payment_status = db.Column(db.String(20), nullable=False, default=PaymentStatus.PENDING)
    notes = db.Column(db.String(500))
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.String(255))

    user = db.relationship("User", back_populates="orders")
    coupon = db.relationship("Coupon")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan",
                            order_by="OrderItem.id")
    history = db.relationship("OrderStatusHistory", back_populates="order", cascade="all, delete-orphan",
                              order_by="OrderStatusHistory.created_at, OrderStatusHistory.id")
    payments = db.relationship("Payment", back_populates="order", cascade="all, delete-orphan",
                               order_by="Payment.id")

    @property
    def status_label(self):
        return OrderStatus.label(self.status)

    @property
    def can_customer_cancel(self):
        return self.status in OrderStatus.CUSTOMER_CANCELLABLE

    @property
    def allowed_next_statuses(self):
        return sorted(OrderStatus.TRANSITIONS.get(self.status, set()),
                      key=lambda s: (OrderStatus.FLOW + [OrderStatus.CANCELLED]).index(s))

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items)

    @property
    def shipping_address(self):
        parts = [self.ship_line1, self.ship_line2, self.ship_city, self.ship_state,
                 self.ship_postal_code, self.ship_country]
        return ", ".join(p for p in parts if p)

    def add_history(self, status, note=None, user_id=None):
        self.history.append(OrderStatusHistory(status=status, note=note, created_by_id=user_id,
                                               created_at=utcnow()))


class OrderItem(db.Model):
    __tablename__ = "order_items"
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="quantity_positive"),
        db.CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    # Product snapshot is stored so order history survives product edits/deletion.
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), index=True)
    product_name = db.Column(db.String(150), nullable=False)
    sku = db.Column(db.String(40))
    image_url = db.Column(db.String(500))
    unit_price = db.Column(Money, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    line_total = db.Column(Money, nullable=False)

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product")


class OrderStatusHistory(db.Model):
    __tablename__ = "order_status_history"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False)
    note = db.Column(db.String(255))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    order = db.relationship("Order", back_populates="history")
    created_by = db.relationship("User")

    @property
    def label(self):
        return OrderStatus.label(self.status)


class Payment(TimestampMixin, db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = db.Column(db.String(30), nullable=False)
    provider_reference = db.Column(db.String(120), index=True)
    amount = db.Column(Money, nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="INR")
    status = db.Column(db.String(20), nullable=False, default=PaymentStatus.PENDING)

    order = db.relationship("Order", back_populates="payments")
