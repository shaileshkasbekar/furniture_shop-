# Phase 1 — Analysis of the original Nook & Nest codebase

The original project is preserved unchanged in [`legacy/`](../legacy/) for reference and for the
data import command (`flask import-legacy`).

## 1. Existing architecture

| File | Role |
|------|------|
| `app.py` (222 lines) | Everything: Flask app object, raw `sqlite3` access, schema bootstrap, seed data, 7 routes, Jinja filter, context processor |
| `schema.sql` | 3 tables: `products`, `orders`, `order_items` (+2 indexes) |
| `templates/*.html` (7) | Jinja templates extending `base.html` |
| `static/css/style.css` | One minified stylesheet, sage/cream palette, 2 breakpoints |
| `requirements.txt` | `Flask>=3.0,<4.0` only |
| `furniture_shop.db` | SQLite file: 6 products, 0 orders at time of inspection |

Single-module design: no blueprints, no ORM, no configuration layer, no tests. The DB connection
is opened and closed by hand in each view.

## 2. Feature assessment (what worked)

| Feature | Status |
|---------|--------|
| Storefront with hero and product grid | Working |
| Category filter (`?category=`) and keyword search (`?q=`, `LIKE` on name/description) | Working, parameterised SQL |
| Product detail page | Working |
| Session cart: add / update quantities / remove (qty 0) | Working |
| Checkout form → order + order_items | Working |
| Stock validation and reduction in a `BEGIN IMMEDIATE` transaction | Working on SQLite |
| About page | Working |
| Sample products auto-seeded | Working |

All of these are preserved in the upgraded app (see section 4).

## 3. Problems and limitations found

### Bugs / correctness
1. **Hard-coded secret key** (`app.secret_key = "change-this-secret-key..."`) → sessions can be forged.
2. **`debug=True`** in `__main__` → Werkzeug debugger allows remote code execution if exposed.
3. **No CSRF protection** on any POST form (add to cart, update cart, checkout).
4. **`int(request.form.get("quantity", 1))` is unguarded** in `add_to_cart` → a non-numeric or
   negative quantity raises a 500 or adds a negative quantity to the cart.
5. `update_cart` opens **one DB connection per cart line** inside a loop.
6. `view_cart` and `checkout` GET silently show stale items when a product is deactivated; a
   product that disappears from the DB is kept in the session cart forever.
7. Seed data contained corrupted image URLs that were patched at runtime (`photo-156753ワ`,
   `photo-151 interior`) — a smell, though the resulting DB rows were correct.
8. `init_db()` only runs under `python app.py`; running via `flask run` or Gunicorn never creates the schema.
9. Money stored as `INTEGER` rupees — no paise, no `DECIMAL`.
10. Checkout validation is only "non-empty" — no email/phone format checks, no length limits.
11. `BEGIN IMMEDIATE` is SQLite-specific; the stock logic would not be safe on MySQL/TiDB as written.

### Architectural limitations
- No accounts, so no order history, tracking, wishlist or reviews are possible.
- No admin: products/stock/orders can only be changed by editing the DB file.
- Category stored as free text on each product (not normalised).
- One image per product.
- SQLite file on local disk → data is lost on Render (ephemeral filesystem).
- No migrations: schema changes require deleting the DB.
- No logging, no error pages, no tests, no deployment configuration.

## 4. Upgraded architecture (implemented)

```
app/
  __init__.py        application factory, logging, security headers, error handlers
  config.py          Development / Testing / Production config from environment
  extensions.py      db, migrate, login_manager, csrf, limiter
  cli.py             flask seed | create-admin | import-legacy
  models/            SQLAlchemy models (user, catalog, shopping, order, marketing)
  services/          cart, order, coupon, payment, inventory, invoice, email, analytics, catalog
  routes/            blueprints: main, auth, products, cart, orders, account, admin
  utils/             decorators, template filters, upload validation, tokens
  templates/         Bootstrap 5 + custom design system, reusable partials/macros
  static/            css, js, img
migrations/          Flask-Migrate (Alembic) scripts
tests/               pytest unit + integration tests
run.py               entry point (gunicorn run:app)
render.yaml          Render blueprint
```

Feature mapping from old to new:

| Old | New |
|-----|-----|
| `index` (filter + search) | `products.shop` with search, category, price range, sort, pagination; `main.index` is now a homepage |
| `product_detail` | `products.detail` + gallery, reviews, related, recently viewed |
| session cart | DB-backed cart (`carts`/`cart_items`) for guests (session key) and users, merged on login |
| `checkout` | `orders.checkout`, login required, saved addresses, coupons, atomic stock reduction |
| `success.html` | `orders.success` + order detail/tracking + PDF invoice |
| `about` | `main.about` (+ new `main.contact`) |

**One deliberate behaviour change:** checkout now requires an account. Order history, tracking,
cancellation and invoice download all need to know who owns an order; guest orders cannot be
secured without it. Guests can still browse and fill a cart — the cart is merged into their
account when they log in or register.

## 5. Database migration strategy

1. New schema is defined as SQLAlchemy models and versioned with Flask-Migrate (`migrations/`).
2. Same models run on SQLite (local dev/tests) and TiDB Cloud via `mysql+pymysql://` (production).
   Only portable types are used (`String(n)`, `Text`, `Numeric(12,2)`, `DateTime`, `Boolean`).
3. Stock decrements use a single conditional `UPDATE ... SET stock = stock - :q WHERE stock >= :q`
   and check the affected row count — atomic on both SQLite and TiDB without engine-specific locking.
4. `flask import-legacy legacy/furniture_shop.db` copies old products (and any orders) into the new
   schema. It is idempotent: products are matched by slug, legacy orders by `LEGACY-<id>` order number.
5. `flask seed` is idempotent (get-or-create by slug/code); it never deletes or overwrites rows.
6. Nothing ever drops tables. Production schema changes go only through `flask db upgrade`.

## 6. Roadmap (all phases executed)

1. Analysis (this document)
2. Models, config, factory, migrations
3. Auth, catalogue, cart, checkout, orders, admin
4. Templates and design system
5. Security hardening and pytest suite
6. Render + TiDB deployment configuration and README
