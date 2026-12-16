from decimal import Decimal

from app.extensions import db
from app.models.base import Money, TimestampMixin


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    slug = db.Column(db.String(90), nullable=False, unique=True, index=True)
    description = db.Column(db.String(300))
    image_url = db.Column(db.String(500))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    position = db.Column(db.Integer, nullable=False, default=0)

    products = db.relationship("Product", back_populates="category", lazy="dynamic")

    def __repr__(self):
        return f"<Category {self.slug}>"


class Product(TimestampMixin, db.Model):
    __tablename__ = "products"
    __table_args__ = (
        db.CheckConstraint("price >= 0", name="price_non_negative"),
        db.CheckConstraint("stock >= 0", name="stock_non_negative"),
        db.Index("ix_products_active_category", "is_active", "category_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"),
                            nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    slug = db.Column(db.String(170), nullable=False, unique=True, index=True)
    sku = db.Column(db.String(40), nullable=False, unique=True)
    short_description = db.Column(db.String(255), nullable=False, default="")
    description = db.Column(db.Text, nullable=False)
    price = db.Column(Money, nullable=False, index=True)
    compare_at_price = db.Column(Money)  # original price when on sale
    stock = db.Column(db.Integer, nullable=False, default=0)
    material = db.Column(db.String(120))
    dimensions = db.Column(db.String(120))
    color = db.Column(db.String(60))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_featured = db.Column(db.Boolean, nullable=False, default=False, index=True)
    sold_count = db.Column(db.Integer, nullable=False, default=0, index=True)  # popularity
    rating_avg = db.Column(db.Numeric(3, 2), nullable=False, default=0)
    rating_count = db.Column(db.Integer, nullable=False, default=0)

    category = db.relationship("Category", back_populates="products")
    images = db.relationship("ProductImage", back_populates="product", cascade="all, delete-orphan",
                             order_by="ProductImage.position, ProductImage.id")
    reviews = db.relationship("Review", back_populates="product", cascade="all, delete-orphan",
                              lazy="dynamic")

    @property
    def primary_image(self):
        if self.images:
            for image in self.images:
                if image.is_primary:
                    return image.url
            return self.images[0].url
        return None

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def on_sale(self):
        return self.compare_at_price is not None and Decimal(self.compare_at_price) > Decimal(self.price)

    @property
    def discount_percent(self):
        if not self.on_sale:
            return 0
        return int(round((1 - Decimal(self.price) / Decimal(self.compare_at_price)) * 100))

    def __repr__(self):
        return f"<Product {self.slug}>"


class ProductImage(db.Model):
    __tablename__ = "product_images"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    url = db.Column(db.String(500), nullable=False)
    alt_text = db.Column(db.String(150))
    position = db.Column(db.Integer, nullable=False, default=0)
    is_primary = db.Column(db.Boolean, nullable=False, default=False)

    product = db.relationship("Product", back_populates="images")
