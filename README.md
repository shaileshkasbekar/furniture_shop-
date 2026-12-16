# Nook & Nest — Online Furniture Store

A full-stack furniture e-commerce application built with Flask. It started as a single-file
starter shop and was rebuilt into a layered app with customer accounts, a database-backed cart,
coupons, order tracking, PDF invoices and an admin dashboard with sales analytics.
It runs locally on SQLite and deploys to **Render** with a **TiDB Cloud Starter** (MySQL-compatible) database.

| | |
|---|---|
| **Backend** | Python 3.11+, Flask 3, Blueprints, application factory, service layer |
| **Data** | SQLAlchemy 2 ORM, Flask-Migrate (Alembic), SQLite (dev) / TiDB via PyMySQL (prod) |
| **Auth & security** | Flask-Login, Werkzeug password hashing, Flask-WTF (CSRF), Flask-Limiter, strict CSP |
| **Frontend** | Jinja2, Bootstrap 5, Bootstrap Icons, custom design system, vanilla JS, Chart.js |
| **Other** | fpdf2 (PDF invoices), pytest (104 tests), Gunicorn |

---

## Features

### Customers
- **Accounts** — register, sign in/out, "keep me signed in", profile editing, password change
- **Password reset** — signed, expiring (60 min), single-use links sent by email
- **Address book** — multiple addresses with a default
- **Catalogue** — keyword search, room/category filter, price range, in-stock filter, sorting
  (newest, popularity, rating, price, name), pagination
- **Product pages** — image gallery, specifications, stock status, star ratings, reviews
  (one per customer, "verified purchase" badge), related products, recently viewed
- **Wishlist** — save and remove pieces
- **Cart** — works for guests and signed-in users, merged at sign-in; quantity limits by stock;
  subtotal, coupon discount, delivery fee (free above ₹25,000) and total
- **Checkout** — saved or new address, Cash/UPI-on-delivery, order notes
- **Orders** — history, tracking timeline (placed → confirmed → prepared → shipped → out for delivery → delivered),
  self-service cancellation before preparation starts, PDF invoice download

### Administrators (`/admin`)
- Dashboard: total sales, orders, customers, products, average order value
- Charts: 30-day revenue and order count, orders by status (Chart.js)
- Recent orders, top-selling products, low-stock alerts, unread messages
- Product CRUD with multiple images (URLs or validated uploads), featured/archived flags
- Category CRUD · Inventory adjustments with a full audit trail
- Customer management (enable/disable, grant/revoke admin)
- Order management with enforced status transitions; cancelling restores stock and releases the coupon
- Coupon management (percentage or fixed, minimum order, cap, total and per-customer limits, validity dates)
- Contact-form inbox

### What is intentionally *not* included
- **Online card payments.** Only Cash/UPI-on-delivery is enabled. `app/services/payment.py` defines a
  `PaymentProvider` interface so a real gateway (Razorpay/Stripe, in their official test mode) can be
  added without touching checkout. Card details are never handled by this app.
- **Email delivery needs an SMTP account.** Without `MAIL_SERVER`, development prints reset links to the
  terminal; production logs a warning and sends nothing.

---

## Quick start (local)

Requires Python 3.11 or newer.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure (optional for local use — defaults work)
copy .env.example .env            # Windows   (cp on macOS/Linux)

# 4. Create the database and sample data
flask db upgrade                  # creates instance/nook_and_nest.db
flask seed                        # categories, 20 products, 2 coupons
flask create-admin                # prompts for email + password (min 10 chars)

# 5. Run
python run.py                     # http://127.0.0.1:5000
```

Sign in with the admin account and open **http://127.0.0.1:5000/admin**.
Try coupon **WELCOME10** (10% off, max ₹5,000) or **NEST2000** (₹2,000 off orders above ₹30,000).

> `flask` commands find the app through `.flaskenv` (`FLASK_APP=run.py`). Gunicorn does not run on
> Windows; use `python run.py` locally — Render runs Gunicorn on Linux.

### Management commands

| Command | Purpose |
|---|---|
| `flask db upgrade` | Apply database migrations |
| `flask db migrate -m "message"` | Generate a migration after changing models |
| `flask seed [--if-empty] [--no-products]` | Add sample categories/products/coupons; idempotent, never overwrites |
| `flask create-admin` | Create an administrator or promote an existing user |
| `flask import-legacy [path]` | Copy products and orders from the original SQLite DB (default `legacy/furniture_shop.db`); idempotent |
| `flask cleanup-carts --days 30` | Delete abandoned guest carts |

### Running the tests

```bash
python -m pytest
```

104 tests cover authentication and password reset, admin/customer authorisation, CSRF, cart rules,
checkout totals, coupon limits, atomic stock reduction and oversell prevention, cancellation
(stock and coupon restored), order privacy, invoices, reviews, wishlist, admin CRUD, legacy import,
security headers and production configuration checks.

---

## Project structure

```text
├── app/
│   ├── __init__.py          # application factory, logging, error pages, security headers
│   ├── config.py            # Development / Testing / Production settings from environment
│   ├── extensions.py        # db, migrate, login_manager, csrf, limiter
│   ├── cli.py               # seed, create-admin, import-legacy, cleanup-carts
│   ├── models/              # user, catalog, shopping, order, marketing
│   ├── services/            # cart, order, coupon, inventory, payment, invoice, email, catalog, analytics
│   ├── routes/              # blueprints: main, auth, products, cart, orders, account, admin
│   ├── utils/               # decorators, template filters, validators, tokens, upload checks
│   ├── templates/           # base layout, macros, storefront, account, admin, error pages
│   └── static/              # css, js, img, vendor (Bootstrap, icons, Chart.js — self-hosted)
├── migrations/              # Alembic migration scripts
├── tests/                   # pytest suite
├── legacy/                  # the original app, kept for reference and data import
├── docs/                    # Phase 1 analysis, deployment guide
├── run.py                   # entry point (gunicorn run:app)
├── render.yaml              # Render blueprint
├── requirements.txt
└── .env.example
```

Routes stay thin: they validate input with WTForms and call services. Business rules — pricing,
stock, coupons, order state transitions — live in `app/services/`, so they are tested once and
reused by both the storefront and the admin.

---

## Database

Nineteen normalised tables, all with primary keys, foreign keys, `NOT NULL`, unique constraints and
indexes on lookup/filter columns. Money uses `NUMERIC(12,2)`; every business table has
`created_at` / `updated_at`.

| Area | Tables |
|---|---|
| Users | `users`, `addresses` |
| Catalogue | `categories`, `products`, `product_images`, `reviews` |
| Shopping | `carts`, `cart_items`, `wishlists`, `wishlist_items` |
| Orders | `orders`, `order_items`, `order_status_history`, `payments` |
| Marketing & stock | `coupons`, `coupon_usages`, `inventory_movements`, `contact_messages` |

**Safe stock handling.** Stock is reduced with one conditional statement —
`UPDATE products SET stock = stock - :qty WHERE id = :id AND stock >= :qty` — and the affected-row
count is checked. Two customers buying the last unit at the same moment cannot both succeed, on SQLite
or TiDB. The whole checkout (stock, order, items, coupon claim, payment record, cart clear) is one
transaction: it either fully commits or fully rolls back.

**Order snapshots.** Order items store the product name, SKU, price and image at purchase time, so
editing or deleting a product never changes past orders or invoices.

**Migrations.** Schema changes go through Flask-Migrate only. Nothing in the app drops tables, and
the seed/import commands only insert missing rows.

---

## Configuration

All settings come from environment variables (see [.env.example](.env.example)).

| Variable | Required in production | Notes |
|---|---|---|
| `APP_ENV` | yes (`production`) | `development` by default |
| `FLASK_SECRET_KEY` | yes | ≥ 32 random characters; the app refuses to start without it |
| `DATABASE_URL` | yes | `mysql+pymysql://user:pass@host:4000/db`; SQLite is refused in production |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | recommended | First admin, created by `flask seed` if missing |
| `MAIL_*` | optional | SMTP for password-reset emails |
| `DB_SSL`, `DB_SSL_CA` | optional | TLS is on by default for MySQL/TiDB (certifi CA bundle) |
| `RATELIMIT_STORAGE_URI` | optional | Default `memory://` (per worker); use Redis for shared limits |
| `ALLOW_LOCAL_UPLOADS` | optional | Off in production because Render's disk is not persistent |

---

## Deployment (GitHub → TiDB Cloud → Render)

See **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for the step-by-step guide. In short:

1. Push the repository to GitHub.
2. Create a TiDB Cloud Starter cluster and a `nook_and_nest` database; copy the connection details.
3. On Render, create a Blueprint from the repo (uses `render.yaml`) and set `DATABASE_URL`,
   `ADMIN_EMAIL`, `ADMIN_PASSWORD`.
4. Render builds with `pip install -r requirements.txt` and starts with
   `flask db upgrade && flask seed --if-empty && gunicorn run:app ...`.

---

## Security measures

- Passwords hashed with Werkzeug (scrypt); never stored or logged in plain text
- CSRF tokens on every form; `SameSite=Lax`, `HttpOnly` cookies; `Secure` cookies and HSTS in production
- SQL built only through the ORM / bound parameters (no string-formatted SQL)
- Jinja auto-escaping; strict Content-Security-Policy with no inline scripts or styles
- Server-side validation of every form; safe parsing of query parameters
- Role checks on every admin route; customers can only see their own orders (others return 404)
- Open-redirect protection on `?next=`; no account enumeration on login or password reset
- Rate limits on login, registration, password reset, checkout, reviews and the contact form
- Uploads: extension allow-list, magic-byte check, 4 MB limit, random server-side filenames
- Custom 400/403/404/413/429/500 pages; debug mode off in production; logs exclude secrets and personal data

---

## Known limitations

- Rate limits are stored in memory, so each Gunicorn worker counts separately. Point
  `RATELIMIT_STORAGE_URI` at Redis if you need exact limits.
- TiDB accepts `CHECK` constraints but may not enforce them, depending on cluster settings. The app
  enforces the same rules itself (non-negative stock via the conditional update, rating range via form validation).
- Render free instances sleep when idle, so the first request after a pause takes longer.
- The deployment configuration was checked by generating MySQL DDL and testing the production settings
  locally. It has not yet been run against a live TiDB cluster.

## Original project

The first version (single `app.py`, raw `sqlite3`, session cart) is kept in [`legacy/`](legacy/).
[docs/PHASE1_ANALYSIS.md](docs/PHASE1_ANALYSIS.md) lists its features, the problems found and how
each feature maps to the new code. Old `/product/<id>` links redirect to the new product pages.
