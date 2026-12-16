# Deployment guide — GitHub → TiDB Cloud Starter → Render

This deploys Nook & Nest on free tiers: the code on GitHub, the MySQL-compatible database on
TiDB Cloud Starter, and the Flask app on a Render web service. Check each provider's pricing
page for current free-tier limits.

---

## 1. Push the code to GitHub

```bash
git init
git add .
git commit -m "Nook & Nest e-commerce app"
git branch -M main
git remote add origin https://github.com/<your-username>/nook-and-nest.git
git push -u origin main
```

`.gitignore` already excludes `.env`, virtual environments, `instance/` and local databases.
Before pushing, run `git status` and make sure no `.env` file or database is staged.

---

## 2. Create the TiDB Cloud database

1. Sign up at <https://tidbcloud.com> and create a **Starter** cluster. Pick the region closest to
   your Render region (for example AWS Singapore `ap-southeast-1` with Render Singapore).
2. Open the cluster → **SQL Editor** and run:
   ```sql
   CREATE DATABASE nook_and_nest;
   ```
3. Click **Connect**. Choose connection type *Public* and **Generate Password**. Copy the password
   now — it is shown only once. Note the values:

   | Field | Example |
   |---|---|
   | Host | `gateway01.ap-southeast-1.prod.aws.tidbcloud.com` |
   | Port | `4000` |
   | User | `2abcDEF.root` (includes a prefix) |
   | Password | the generated password |

4. Build the connection URL:
   ```text
   mysql+pymysql://2abcDEF.root:<PASSWORD>@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/nook_and_nest
   ```
   If the password contains `@ : / ? # &` or `%`, URL-encode it first:
   `python -c "import urllib.parse; print(urllib.parse.quote('<PASSWORD>', safe=''))"`

**TLS.** TiDB Cloud Starter requires encrypted connections. The app turns TLS on automatically for
MySQL URLs and verifies the server against the `certifi` CA bundle, so no certificate file is needed.
To use a different CA file, set `DB_SSL_CA=/path/to/ca.pem`.

**Connection handling.** The app uses `pool_pre_ping` (drops dead connections before use) and
`pool_recycle=280` (replaces idle connections before the server closes them).

### Optional: test the connection from your computer

```bash
# Windows PowerShell:  $env:DATABASE_URL="mysql+pymysql://..."
export DATABASE_URL="mysql+pymysql://..."
flask db upgrade        # creates all tables in TiDB
flask seed              # sample catalogue + coupons
flask create-admin      # your admin account
```

To copy the original store's products and orders into TiDB:
`flask import-legacy legacy/furniture_shop.db` (safe to run more than once).

---

## 3. Deploy on Render

### Option A — Blueprint (recommended)

1. Sign in at <https://render.com> with GitHub.
2. **New → Blueprint**, select your repository. Render reads `render.yaml`.
3. Fill in the variables marked `sync: false`:
   - `DATABASE_URL` — the TiDB URL from step 2
   - `ADMIN_EMAIL` / `ADMIN_PASSWORD` — first admin (password ≥ 10 characters)
   - `MAIL_*` — optional, for password-reset emails
4. **Apply**. `FLASK_SECRET_KEY` is generated automatically.

### Option B — Manual web service

**New → Web Service** → connect the repo, then:

| Setting | Value |
|---|---|
| Runtime | Python 3 |
| Build command | `pip install -r requirements.txt` |
| Start command | `flask db upgrade && flask seed --if-empty && gunicorn run:app --bind 0.0.0.0:$PORT --workers 2 --threads 2 --timeout 120` |
| Health check path | `/healthz` |
| Instance type | Free |

Environment variables: `APP_ENV=production`, `FLASK_APP=run.py`, `PYTHON_VERSION=3.12.8`,
`FLASK_SECRET_KEY` (generate with `python -c "import secrets; print(secrets.token_hex(32))"`),
`DATABASE_URL`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`.

### What happens on each deploy

1. `pip install -r requirements.txt`
2. `flask db upgrade` — applies any new migrations (does nothing if already up to date)
3. `flask seed --if-empty` — adds sample products only when the catalogue is empty; creates the admin
   from `ADMIN_EMAIL`/`ADMIN_PASSWORD` if that user doesn't exist. Never changes existing rows.
4. Gunicorn starts on the port Render assigns (`$PORT`).

With `autoDeploy: true`, every push to `main` redeploys automatically.

---

## 4. Verify the production deployment

- [ ] `https://<your-app>.onrender.com/healthz` returns `{"status": "ok"}`
- [ ] The homepage shows products (data is coming from TiDB)
- [ ] Register a customer, add to bag, apply `WELCOME10`, place an order
- [ ] Sign in as admin at `/admin` — the order appears; move it to *Confirmed*
- [ ] Browser dev tools → Application → Cookies: `session` is `Secure`, `HttpOnly`, `SameSite=Lax`
- [ ] Response headers include `Strict-Transport-Security` and `Content-Security-Policy`
- [ ] Render logs show no tracebacks and no passwords or connection strings

The app refuses to start in production if `FLASK_SECRET_KEY` is missing or short, if `DATABASE_URL` is
missing, or if it points at SQLite. Check the Render logs for the exact message.

---

## 5. Changing the database schema later

```bash
# locally, after editing app/models/*
flask db migrate -m "describe the change"
# review the generated file in migrations/versions/, then
flask db upgrade
python -m pytest
git add migrations app && git commit -m "..." && git push   # Render applies it on deploy
```

Never edit or delete production tables by hand, and never run `db.drop_all()` against production.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Access denied for user` | Check the user prefix (`xxxx.root`) and URL-encode the password |
| `SSL connection is required` / certificate errors | Leave `DB_SSL` unset (TLS is on); if you set `DB_SSL_CA`, check the path |
| `Unknown database 'nook_and_nest'` | Run `CREATE DATABASE nook_and_nest;` in the TiDB SQL editor |
| `Invalid production configuration` at boot | Set the variables named in the message |
| Slow first page load | Free Render instances sleep when idle; the first request wakes the instance |
| Uploaded images disappear | Render's disk is not persistent — use image URLs (uploads are off in production by default) |
