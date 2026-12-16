from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager
from app.models.base import TimestampMixin, utcnow


class Role:
    CUSTOMER = "customer"
    ADMIN = "admin"
    ALL = (CUSTOMER, ADMIN)


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False, default="")
    phone = db.Column(db.String(20))
    role = db.Column(db.String(20), nullable=False, default=Role.CUSTOMER, index=True)
    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime)

    addresses = db.relationship("Address", back_populates="user", cascade="all, delete-orphan",
                                order_by="desc(Address.is_default), Address.id")
    orders = db.relationship("Order", back_populates="user", order_by="desc(Order.created_at)",
                             lazy="dynamic")
    reviews = db.relationship("Review", back_populates="user", lazy="dynamic")
    wishlist = db.relationship("Wishlist", back_populates="user", uselist=False,
                               cascade="all, delete-orphan")

    # --- password handling (PBKDF2/scrypt via Werkzeug; never stored in plain text) ---
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # --- Flask-Login ---
    @property
    def is_active(self):
        return self.is_active_account

    @property
    def is_admin(self):
        return self.role == Role.ADMIN

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def default_address(self):
        for address in self.addresses:
            if address.is_default:
                return address
        return self.addresses[0] if self.addresses else None

    def mark_login(self):
        self.last_login_at = utcnow()

    def __repr__(self):
        return f"<User {self.id} {self.role}>"


class Address(TimestampMixin, db.Model):
    __tablename__ = "addresses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(db.String(40), nullable=False, default="Home")
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    line1 = db.Column(db.String(200), nullable=False)
    line2 = db.Column(db.String(200))
    city = db.Column(db.String(80), nullable=False)
    state = db.Column(db.String(80), nullable=False)
    postal_code = db.Column(db.String(12), nullable=False)
    country = db.Column(db.String(60), nullable=False, default="India")
    is_default = db.Column(db.Boolean, nullable=False, default=False)

    user = db.relationship("User", back_populates="addresses")

    def one_line(self):
        parts = [self.line1, self.line2, self.city, self.state, self.postal_code, self.country]
        return ", ".join(p for p in parts if p)


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
