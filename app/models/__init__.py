"""Import every model so SQLAlchemy and Alembic can discover them."""
from app.models.base import utcnow  # noqa: F401
from app.models.catalog import Category, Product, ProductImage  # noqa: F401
from app.models.marketing import ContactMessage, Coupon, CouponUsage, InventoryMovement  # noqa: F401
from app.models.order import (  # noqa: F401
    Order, OrderItem, OrderStatus, OrderStatusHistory, Payment, PaymentStatus,
)
from app.models.shopping import Cart, CartItem, Review, Wishlist, WishlistItem  # noqa: F401
from app.models.user import Address, Role, User  # noqa: F401
