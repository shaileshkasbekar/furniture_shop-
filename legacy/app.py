from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "furniture_shop.db"

app = Flask(__name__)
app.secret_key = "change-this-secret-key-before-deployment"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    schema = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
    conn = get_db()
    conn.executescript(schema)
    count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        sample_products = [
            ("Nordic Lounge Chair", "Living Room", "A comfortable accent chair with a clean, timeless silhouette.", 12999, "https://images.unsplash.com/photo-156753ワ", 8),
            ("Oakwood Dining Table", "Dining", "Solid-wood inspired dining table for everyday gatherings.", 24999, "https://images.unsplash.com/photo-1617806118233-18e1de247200", 5),
            ("Cloud Comfort Sofa", "Living Room", "A spacious, soft three-seater designed for relaxed evenings.", 45999, "https://images.unsplash.com/photo-1555041469-a586c61ea9bc", 4),
            ("Minimal Bedside Table", "Bedroom", "Compact bedside storage with a warm modern finish.", 6999, "https://images.unsplash.com/photo-1499933374294-4584851497cc", 12),
            ("Modern Work Desk", "Office", "A practical desk with generous space for focused work.", 11999, "https://images.unsplash.com/photo-151 interior", 7),
            ("Arc Floor Lamp", "Lighting", "A sculptural floor lamp that adds a warm ambient glow.", 5499, "https://images.unsplash.com/photo-150 lamp", 10),
        ]
        # Replace any intentionally shortened image placeholders with reliable category images.
        sample_products[0] = (*sample_products[0][:4], "https://images.unsplash.com/photo-1567538096630-e0c55bd6374c", sample_products[0][5])
        sample_products[4] = (*sample_products[4][:4], "https://images.unsplash.com/photo-1497215842964-222b430dc094", sample_products[4][5])
        sample_products[5] = (*sample_products[5][:4], "https://images.unsplash.com/photo-1507473885765-e6ed057f782c", sample_products[5][5])
        conn.executemany(
            "INSERT INTO products (name, category, description, price, image_url, stock) VALUES (?, ?, ?, ?, ?, ?)",
            sample_products
        )
    conn.commit()
    conn.close()


@app.template_filter("inr")
def inr(value):
    return f"₹{value:,.0f}"


@app.context_processor
def cart_count():
    cart = session.get("cart", {})
    return {"cart_count": sum(int(qty) for qty in cart.values())}


@app.route("/")
def index():
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    conn = get_db()
    sql = "SELECT * FROM products WHERE is_active = 1"
    params = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    if search:
        sql += " AND (name LIKE ? OR description LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    sql += " ORDER BY created_at DESC"
    products = conn.execute(sql, params).fetchall()
    categories = conn.execute("SELECT DISTINCT category FROM products WHERE is_active=1 ORDER BY category").fetchall()
    conn.close()
    return render_template("index.html", products=products, categories=categories,
                           selected_category=category, search=search)


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    conn = get_db()
    product = conn.execute("SELECT * FROM products WHERE id=? AND is_active=1", (product_id,)).fetchone()
    conn.close()
    if not product:
        flash("That product could not be found.", "error")
        return redirect(url_for("index"))
    return render_template("product.html", product=product)


@app.post("/cart/add/<int:product_id>")
def add_to_cart(product_id):
    conn = get_db()
    product = conn.execute("SELECT id, stock FROM products WHERE id=? AND is_active=1", (product_id,)).fetchone()
    conn.close()
    if not product:
        flash("Product is unavailable.", "error")
    elif product["stock"] < 1:
        flash("This item is currently out of stock.", "error")
    else:
        cart = session.get("cart", {})
        key = str(product_id)
        cart[key] = min(int(cart.get(key, 0)) + int(request.form.get("quantity", 1)), product["stock"])
        session["cart"] = cart
        flash("Added to your cart.", "success")
    return redirect(request.referrer or url_for("index"))


@app.route("/cart")
def view_cart():
    cart = session.get("cart", {})
    items, total = [], 0
    if cart:
        conn = get_db()
        ids = [int(pid) for pid in cart.keys()]
        placeholders = ",".join("?" for _ in ids)
        products = conn.execute(f"SELECT * FROM products WHERE id IN ({placeholders})", ids).fetchall()
        conn.close()
        for product in products:
            qty = int(cart.get(str(product["id"]), 0))
            subtotal = product["price"] * qty
            total += subtotal
            items.append({"product": product, "quantity": qty, "subtotal": subtotal})
    return render_template("cart.html", items=items, total=total)


@app.post("/cart/update")
def update_cart():
    cart = session.get("cart", {})
    for pid in list(cart.keys()):
        try:
            qty = int(request.form.get(f"qty_{pid}", cart[pid]))
        except (TypeError, ValueError):
            qty = 1
        if qty <= 0:
            cart.pop(pid, None)
            continue
        conn = get_db()
        product = conn.execute("SELECT stock FROM products WHERE id=?", (int(pid),)).fetchone()
        conn.close()
        cart[pid] = min(qty, product["stock"] if product else 0)
        if cart[pid] == 0:
            cart.pop(pid, None)
    session["cart"] = cart
    flash("Cart updated.", "success")
    return redirect(url_for("view_cart"))


@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    cart = session.get("cart", {})
    if not cart:
        flash("Your cart is empty.", "error")
        return redirect(url_for("index"))
    if request.method == "POST":
        name = request.form.get("customer_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        if not all([name, email, phone, address]):
            flash("Please complete all checkout fields.", "error")
            return redirect(url_for("checkout"))

        conn = get_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            ids = [int(pid) for pid in cart]
            placeholders = ",".join("?" for _ in ids)
            products = conn.execute(
                f"SELECT * FROM products WHERE id IN ({placeholders}) AND is_active=1", ids
            ).fetchall()
            by_id = {str(p["id"]): p for p in products}
            total = 0
            order_lines = []
            for pid, qty_value in cart.items():
                product = by_id.get(pid)
                qty = int(qty_value)
                if not product or qty < 1 or product["stock"] < qty:
                    raise ValueError("One or more products no longer have enough stock. Please review your cart.")
                total += product["price"] * qty
                order_lines.append((product, qty))
            cur = conn.execute(
                "INSERT INTO orders (customer_name, email, phone, shipping_address, total_amount) VALUES (?, ?, ?, ?, ?)",
                (name, email, phone, address, total)
            )
            order_id = cur.lastrowid
            for product, qty in order_lines:
                conn.execute(
                    "INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
                    (order_id, product["id"], product["name"], qty, product["price"])
                )
                conn.execute("UPDATE products SET stock = stock - ? WHERE id=?", (qty, product["id"]))
            conn.commit()
            session["cart"] = {}
            return render_template("success.html", order_id=order_id, total=total)
        except ValueError as exc:
            conn.rollback()
            flash(str(exc), "error")
        except sqlite3.Error:
            conn.rollback()
            flash("We could not place your order. Please try again.", "error")
        finally:
            conn.close()
        return redirect(url_for("view_cart"))

    items, total = [], 0
    conn = get_db()
    for pid, qty in cart.items():
        product = conn.execute("SELECT * FROM products WHERE id=?", (int(pid),)).fetchone()
        if product:
            subtotal = product["price"] * int(qty)
            total += subtotal
            items.append({"product": product, "quantity": int(qty), "subtotal": subtotal})
    conn.close()
    return render_template("checkout.html", items=items, total=total)


@app.route("/about")
def about():
    return render_template("about.html")


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
