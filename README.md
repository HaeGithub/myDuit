# myDuit

Personal finance web app built with **Python (Flask)**, **Jinja2**, **Vanilla JavaScript**, and **Supabase (PostgreSQL)**.

---

## Features

- **Authentication & Security:** Salted Werkzeug password hashing, CSRF protection on all forms and `fetch` calls, session hardening, per-IP login rate limiting, and strict user ownership checks.
- **Wallets & Transfers:** Manage Bank, E-Wallet, and Cash accounts, view real-time balances (`initial_balance + income - expense + transfers_in - transfers_out`), transfer between wallets without distorting income/expense reports, and safely archive wallets that already have history.
- **Transactions & Categories:** Add, edit, and delete Income/Expense entries with `Decimal` precision, dates, and optional notes; organize custom icons and colors with guarded deletion.
- **Monthly Budgets & Analytics Reports:** Set monthly overall or per-category spending limits (`/budgets`) and inspect category allocation + daily trend charts (`/reports`).
- **Profile & Avatars:** Choose built-in avatars or upload a verified PNG/JPEG/GIF/WebP image.

---

## 1. Supabase Database Setup

1. Create a project in [Supabase](https://supabase.com/).
2. Open **SQL Editor** in your Supabase dashboard.
3. Copy the entire contents of `database/schema.sql` and run it.
   - This creates `users`, `wallets`, `categories`, `transactions`, `transfers`, `budgets`, indexes, constraints, and enables RLS to lock down the public REST API while Flask connects via `DATABASE_URL`.
4. Copy your **Session Pooler** PostgreSQL connection string from Supabase (**Connect -> Session pooler**).
   - It looks like:
     `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require`

---

## 2. Local Environment Setup

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create .env from template
Copy-Item .env.example .env
```

Generate a strong `SECRET_KEY` and paste it plus your Supabase `DATABASE_URL` into `.env`:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

> **Security note:** If you ever committed old database passwords or Flask secrets into Git history earlier, make sure to rotate them in Supabase / `.env`. Never commit `.env`.

---

## 3. Running the App

**Development:**
```powershell
# In .env, optionally set FLASK_DEBUG=true for local debugging only
python app.py
```

**Production (Windows via Waitress):**
```powershell
waitress-serve --host=127.0.0.1 --port=8000 --call app:create_app
```
When serving over HTTPS in production, set `FLASK_DEBUG=false` and `SESSION_COOKIE_SECURE=true`.

---

## 4. Resetting a User Password (Admin CLI)

Self-service `/forgot_password` is disabled until email verification is configured. To reset a password safely from the terminal:

```powershell
.\.venv\Scripts\python.exe reset_password.py
```

---

## 5. Running Tests

Unit tests (validation, `Decimal` money parsing, image magic-byte checks, Jinja template rendering, CSRF, and auth redirects) run without needing a live database:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To also run full database integration tests (auth, IDOR tenant isolation, transfers, budgets, guarded category deletion) against a **dedicated test database**, set `TEST_DATABASE_URL` in your environment first:

```powershell
$env:TEST_DATABASE_URL="postgresql://..."
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## 6. Deploying to Vercel

1. Ensure `database/schema.sql` has been executed in your Supabase **SQL Editor**.
2. *(Optional, for custom profile uploads)* In Supabase **Storage**, create a **public** bucket named `avatars`.
3. Push this repository to GitHub (confirm `.env` and `.venv/` are not committed).
4. In **Vercel Dashboard -> Add New -> Project**, import the GitHub repository (Vercel auto-detects **Flask** via `app.py` and `requirements.txt`; keep **Framework Preset** as `Flask` / default).
5. Under **Project Settings -> Environment Variables**, add:
   - `SECRET_KEY` (strong random 64-character hex string)
   - `DATABASE_URL` (use Supabase's **Pooler** connection string with `?sslmode=require`)
   - `FLASK_DEBUG=false`
   - `SESSION_COOKIE_SECURE=true`
   - *(Optional for custom photo uploads)* `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_AVATAR_BUCKET=avatars`
6. Click **Deploy**. Vercel serves `/static/*` from `public/static/*` via its CDN and runs Flask directly from `app.py`.
