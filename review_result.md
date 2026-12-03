# myDuit Repository Audit

**Audit date:** 3 December 2026
**Mode:** Read-only static review
**Repository:** `C:\Users\haeka\Documents\HaekalFolder\UINJKT\Semester_3\RPL\MyDuit\myDuit`

**Assumption:** This review audits the repository only. The local PostgreSQL instance was not connected to, so the "live" schema is inferred from the SQL in `app.py`. No application files were modified during the audit.

---

## 1. Current State Summary

### Tech stack

| Layer | Current implementation |
|---|---|
| Language | Python |
| Framework | Flask, single-file application (`app.py`, 528 lines) |
| Database | PostgreSQL via `psycopg2`, hardcoded port `5433` (`app.py:24-28`) |
| Templating | Jinja2 server-rendered HTML |
| Frontend | Vanilla JavaScript, inline `<script>` blocks, Chart.js and Font Awesome from CDNs |
| Styling | Hand-written CSS (`static/style.css`) |
| Infrastructure | None: no `.env`, `requirements.txt`, README, migrations, tests, or `.gitignore` |

### Inferred database schema

The application queries/inserts these tables:

- `users(user_id, username, password, email, full_name, profile_pic)`
- `wallets(wallet_id, wallet_name, wallet_type, user_id, initial_balance)`
- `categories(category_id, category_name, type, icon_class, color_code, username_ref)`
- `transactions(transaction_id, user_id, transaction_name, type, amount, notes, category_id, wallet_id, transaction_date)`

There is no table for budgets, transfers, or recurring bills.

### What appears to work

Assuming a manually created database with the inferred schema:

- Login, registration, logout, and a multi-step "forgot password" flow exist.
- Dashboard, wallet, analytics report, and profile pages render.
- Wallet creation/deletion, transaction creation/deletion, category creation via AJAX, and profile text/avatar updates exist.
- Wallet balances are derived from `initial_balance + SUM(transactions)`, which avoids stored-balance drift (`app.py:228-238`).
- SQL queries are parameterized throughout; **no SQL injection was found**.
- Jinja autoescaping is enabled and there are no `|safe` usages, so normal server-rendered values are HTML-escaped.
- The CSS has a real mobile breakpoint at `900px` (`static/style.css:278`).

### What is incomplete or broken

- **The committed schema cannot recreate the app.** `database/finance_db.sql:1-11` creates only `transactions`, references `users` before it exists, and omits `wallet_id`/`category_id`, which the app queries at `app.py:217-224` and inserts at `app.py:464-467`.
- No budget feature exists despite `/budgets`; the route is only an analytics report (`app.py:333-376`).
- No inter-wallet transfer support; the type check allows only `Income`/`Expense` (`database/finance_db.sql:7`).
- No transaction date or notes input in the active modals; notes are stored but never entered (`templates/dashboard.html:229-313`).
- Profile photo **upload is broken**: the file input is outside the form (`templates/profile.html:236-286` vs `299-325`).
- `/categories` is linked in the dashboard (`templates/dashboard.html:113,165`) but no route exists; `templates/categories.html` is dead.
- `templates/add_transaction.html` is dead: no route renders it, and its form has no `action`.
- Dashboard "Monthly/Yearly" chart filter is a stub (`templates/dashboard.html:578-583`).
- New users receive no default categories, making the first transaction flow confusing (`app.py:105-108`).
- No tests, no dependency manifest, no setup documentation.

### Top 3 structural bottlenecks

1. **No reproducible data layer.** The schema file is a fragment, so the app cannot be installed, migrated, tested, or deployed from the repository.
2. **Authentication and tenant isolation are ad hoc.** Plaintext passwords, a public Flask secret, a bypassable password reset, and missing ownership checks mean the security boundary cannot be reasoned about route by route.
3. **Routing, SQL, and UI logic are tightly coupled and duplicated.** The same wallet balance query appears three times (`app.py:228-238, 288-299, 351-361`), the transaction query three times (`app.py:217-224, 302-309, 341-348`), the category query four times, and the transaction modal is copied into three templates.

---

## 2. Prioritized Findings Table

| Severity | Location (file:line) | Issue | Minimal Fix |
|---|---|---|---|
| **Critical** | `app.py:10` | Flask `secret_key` is hardcoded (`'kunci_rahasia_anda'`). Flask sessions are client-side signed cookies; anyone with the repo can forge a cookie with any `user_id` and impersonate any account. | Load a 32+ byte `SECRET_KEY` from the environment, fail fast if absent, rotate the current key, and invalidate existing cookies. |
| **Critical** | `app.py:74, 105-108, 180` | Passwords are stored and compared in plaintext: login uses `WHERE password = %s`; registration inserts the raw password; reset writes the raw password. | Use `werkzeug.security.generate_password_hash` / `check_password_hash`; on successful legacy login, detect plaintext and rehash; force reset if not migratable. |
| **Critical** | `app.py:130-191` | Password reset is bypassable. Stage 1 stores `reset_user_id` after only a username (`:145`); stage 3 (`:170-180`) checks only that session value and never verifies stage 2 was completed. A direct `POST stage=3` resets any known username's password. No token, expiry, or rate limit. | Remove the staged flow. Use a single-use, hashed, time-limited reset token stored in a `password_resets` table, delivered by email; or disable self-service reset until email delivery exists. Invalidate sessions after reset. |
| **Critical** | `database/finance_db.sql:1-11` | Schema is not executable or compatible: creates `transactions` before `users`, omits `users`/`wallets`/`categories`, and omits `wallet_id`/`category_id` from `transactions`. | Rebuild a complete, idempotent `schema.sql` with all four tables, foreign keys, indexes, and `CHECK` constraints; add a seed for default categories. |
| **Critical** | `app.py:446-467`; `app.py:228-238, 288-299, 351-361` | Cross-tenant write/read: `add_transaction` accepts any `wallet_id`/`category_id` without ownership verification, and balance queries sum all transactions for a wallet without `t.user_id = w.user_id`. User A can attach transactions to user B's wallet and alter B's displayed balance. | Before insert, verify `wallets.user_id = session['user_id']` and `categories` ownership; add `AND t.user_id = w.user_id` to every wallet-balance join; add composite FK/unique safeguards. |
| **Critical** | `app.py:526-528`; `app.py:24-28` | `debug=True` exposes the Werkzeug debugger (potential RCE if network-accessible), and the database password (`msibravo`) is committed. | Read `FLASK_DEBUG` from env, default to false; move all DB credentials to env; rotate the database password; do not commit secrets. |
| **High** | `app.py:9-18`; `templates/dashboard.html:229,476`; `templates/wallet.html:194,272,312`; `templates/budgets.html:260`; `templates/profile.html:236`; `templates/dashboard.html:538` | No CSRF protection on any state-changing form or AJAX request: login, register, add/delete transaction, add/delete wallet, add category, profile update, password reset. | Add Flask-WTF `CSRFProtect` (one standard dependency) or a minimal session-token check; include tokens in all forms and an `X-CSRF-Token` header for `fetch`. |
| **High** | `app.py:79-82, 202-205` | Login does not call `session.clear()` or rotate the session; logout is a GET request; no idle/absolute timeout or cookie flags are configured. | Clear and regenerate session on login, make logout POST + CSRF-protected, set `PERMANENT_SESSION_LIFETIME`, `SESSION_COOKIE_HTTPONLY=True`, `SAMESITE='Lax'`, and `SECURE=True` in production. |
| **High** | `app.py:87-122`; `templates/register.html:158-175` | Registration has no password length/strength check, no confirmation field, no email uniqueness check, no email verification, and no username format/length validation. | Validate username/email/password server-side; add a unique email index; require confirmation; verify email before enabling reset. |
| **High** | `app.py:282, 455`; `templates/wallet.html:294` | Money parsing removes every `.` from the input. `1000.50` becomes `100050`; commas or exponent notation cause DB errors; zero/negative amounts are accepted and no `Decimal` parsing is used. | Parse with `Decimal` after rejecting non-numeric input; enforce a positive amount and maximum two decimal places; add a DB `CHECK (amount > 0)`; keep money out of float paths. |
| **High** | `app.py:469-471` | Transaction write failures are printed to stdout and swallowed; the user is redirected as if the save succeeded. No rollback, flash message, or error status. | Roll back, flash a user-safe error, and return a non-success response; log the exception server-side. |
| **High** | `app.py:286, 419` | Connection leaks: wallet POST returns at `:286` before `cur.close()`/`conn.close()` at `:319-320`; profile POST returns at `:419` before `:440-441`. Repeated use can exhaust PostgreSQL connections. | Use a `with get_db_connection() as conn` context manager or `try/finally`; close before every return. |
| **High** | `templates/dashboard.html:359-373`; `templates/wallet.html:410-425`; `templates/budgets.html:356-370` | JSON is hand-built with raw string interpolation. Quotes become `&#34;` inside the JSON (corrupted names), and backslashes/newlines can invalidate the JSON, causing all dashboard transactions/charts to disappear. | Replace with `{{ transactions \| tojson }}` and render with DOM APIs/`textContent`. Do not combine `tojson` with unescaped `innerHTML`. |
| **High** | `templates/dashboard.html:551-557`; `templates/wallet.html:688`; `templates/budgets.html:637` | DOM XSS: the category AJAX response's `name`, `icon`, and `color` are interpolated directly into `innerHTML`; the API accepts arbitrary values (`app.py:486-489`). A category name such as `<img src=x onerror=...>` executes. | Validate `icon_class` against an allowlist and `color_code` against `^#[0-9a-fA-F]{6}$`; build DOM nodes with `textContent`/`setAttribute` instead of `innerHTML`; add CSRF. |
| **High** | `templates/profile.html:236-286, 299-325, 368-370` | Profile photo upload cannot work: `#photoModal` and the `photo_upload` input are outside `#profileForm`, so `submitPhoto()` submits a form that does not contain the file. | Move the modal/input inside the form or add `form="profileForm"` to the file input; test the upload end-to-end. |
| **High** | `app.py:16, 55-56, 394-399` | Upload validation checks only the filename extension. No file-size limit, no magic-byte/content check, and files are stored under `static/uploads` with predictable names. | Set `MAX_CONTENT_LENGTH` (e.g. 2-5 MB), verify PNG/JPEG/GIF/WebP magic bytes, generate random filenames, and serve uploads with an image content type. |
| **High** | `app.py:333-376`; `templates/budgets.html:132-190` | "Budgets" is only an analytics report. There is no budget table, limit, progress, or monthly/category comparison. Core student workflow is absent. | Add `budgets(user_id, category_id NULL, month, limit_amount)` and a small CRUD page; compare actual spend vs limit server-side. |
| **High** | `database/finance_db.sql:7`; `templates/dashboard.html:229-313` | No transfers and no transaction date input. Only `Income`/`Expense` exist; active transaction forms always use the current timestamp and have no notes field. Students cannot record a past expense or move money between wallets. | Add `transaction_date` and `notes` fields; add a dedicated `transfers` table and atomic insert; include transfers in balances but exclude them from income/expense totals. |
| **Medium** | `app.py:459, 474, 505` | Redirects use `request.referrer` directly, allowing an open redirect to an external site. | Redirect to fixed internal endpoints such as `url_for('dashboard')` or validate the referrer host. |
| **Medium** | `app.py:479-491` | Category API assumes JSON, returns `str(e)` to the client, and returns HTTP 200 on failure, leaking schema/DB details. | Use `request.get_json(silent=True)`, validate fields, log details server-side, and return generic 400/500 JSON responses. |
| **Medium** | `app.py:252, 312, 364, 486` | Categories are scoped by `username_ref` instead of `user_id`. This is fragile, prevents username changes, and creates orphaned/cross-user data if usernames are reused or changed. | Add `categories.user_id` with an FK; query/insert by `user_id`; migrate existing rows. |
| **Medium** | `app.py:507-524` | Deleting a wallet hard-deletes all of its transactions (`:516-517`), silently destroying financial history. | Archive wallets (`archived_at`) or refuse deletion when transactions exist; offer an explicit "delete history" action. |
| **Medium** | `app.py:30-42, 48, 213, 275, 338, 383` | `get_db_connection()` returns `None` on failure, but callers immediately use `conn.cursor()`, causing `AttributeError`/500 pages and leaks. | Raise or `abort(503)` with a friendly page; use one connection helper with context management and a global error handler. |
| **Medium** | `app.py:65-85, 125-200` | No rate limiting or lockout on login or password reset; the reset flow also reveals whether a username exists (`:149`) and whether an email matches (`:167`). | Add a simple per-IP throttle (stdlib dict with timestamps or reverse-proxy limit) and generic responses that do not confirm account existence. |
| **Medium** | `templates/dashboard.html:409`; `templates/wallet.html:543`; `templates/budgets.html:540` | "Today" is computed with `new Date().toISOString()`, which is UTC. In Indonesia (UTC+7), before 07:00 local time the calendar highlights and lists the previous day. | Generate a local `YYYY-MM-DD` string from local date parts or pass the server's local date into the template. |
| **Medium** | `templates/dashboard.html:578-583`; `templates/budgets.html:236` | The dashboard Monthly/Yearly selector only logs to console; the budgets filter modal displays a hardcoded "2023" until the user changes the year. | Implement the filter using the already-loaded data, or remove the control; initialize the year label from `filterState.year`. |
| **Medium** | `templates/dashboard.html:11-14`; `app.py:9-18` | Third-party CDNs are loaded without SRI, and there are no security headers (`CSP`, `X-Content-Type-Options`, `Referrer-Policy`, frame protection). | Add an `after_request` header policy; add SRI hashes or vendor Chart.js/Font Awesome locally; keep CSP compatible with chosen assets. |
| **Medium** | `templates/dashboard.html:5`; `templates/wallet.html:5`; `templates/budgets.html:5`; `templates/profile.html:5`; `templates/add_transaction.html:5` | `user-scalable=no, maximum-scale=1.0` disables pinch zoom, an accessibility problem for students logging expenses on phones. | Use `width=device-width, initial-scale=1.0` only; test at 360px width. |
| **Medium** | `app.py:105-108`; `templates/dashboard.html:287-303` | New users are not given default categories, so the first transaction modal shows an empty category grid with only "Add." | Seed standard Expense/Income categories inside the registration DB transaction, or add a short onboarding step. |
| **Medium** | `templates/dashboard.html:113,165,213`; `templates/profile.html:293`; `templates/categories.html:41`; `templates/add_transaction.html:135`; `templates/dashboard.html:13` | Broken navigation and dead templates: `/categories` has no route; dashboard mobile "Profile" points to `/logout`; profile FAB is `href="#"`; `categories.html` and `add_transaction.html` are unreachable; `LogoMain.png` favicon was deleted. | Either implement `/categories` and remove duplicated dead templates, or remove the links; fix profile navigation/FAB; add a real favicon or remove references. |
| **Medium** | `app.py:217-225`; `templates/dashboard.html:359-373` | Every dashboard request loads all transactions into Python and embeds all of them in the page; no pagination or date range limit. | Add server-side pagination or a recent-N limit; keep analytics as SQL aggregates rather than shipping the full ledger to the browser. |
| **Medium** | `templates/dashboard.html:138-149, 616-648`; `templates/wallet.html:213`; `templates/budgets.html:143-150, 412-464` | Money is formatted with `{:,.0f}` (rounds/truncates fractional values), while Chart.js/JS sums use binary floating point. Fine for whole-rupiah data, but inconsistent and unsafe if decimals are used. | Keep `NUMERIC(15,2)` and `Decimal` for storage/calculations; compute totals server-side or in integer minor units; format with a single shared helper. |
| **Medium** | `app.py:278-284` | Wallet creation has no validation and no exception handling: empty names, arbitrary `wallet_type`, `1e3`, commas, or a DB error produce a 500. | Validate name/type against enums, parse `initial_balance` as `Decimal`, and flash errors instead of crashing. |
| **Medium** | Repository root (`git ls-files`) | No `requirements.txt`, `README.md`, `.env.example`, `.gitignore`, or tests. A new contributor cannot install or run the project reproducibly. | Add pinned dependencies, setup/run/migrate documentation, env template, ignore rules, and stdlib `unittest` smoke tests. |
| **Low** | `app.py:5` | `import json` is unused; several route-level values (`total_income`, `total_expense`) and comments in `templates/budgets.html:606-607` indicate abandoned code. | Remove unused imports/variables and stale "simplification" comments; delete dead templates once routes are resolved. |
| **Low** | `app.py:391-392` | `selected_avatar` accepts any string and is stored as a static path; it can point at unintended static files. | Validate against the known `poto-*.{png,jpg,jpeg,webp}` list or a server-issued token. |
| **Low** | `templates/wallet.html:343-345` | The transaction modal only shows BCA/GoPay icons; other wallet providers fall back to a generic icon. | Use the same provider-icon mapping already present at `templates/wallet.html:200-210`. |

---

## 3. Phased Reconstruction Plan

### Phase 1: Security & Data Integrity

**Goal:** make the app safely runnable and prevent account takeover, cross-user data access, and silent financial corruption.

1. **Configuration and secrets**
   - Introduce a small `config.py` or `create_app()` config block reading `SECRET_KEY`, `DATABASE_URL`/`DB_*`, `FLASK_DEBUG`, and `MAX_CONTENT_LENGTH` from environment variables.
   - Add `.env.example` with placeholders only. Do not add real credentials.
   - Rotate the existing Flask secret and PostgreSQL password; remove `debug=True` from `app.py:528`.

2. **Complete schema**
   - Replace `database/finance_db.sql` with a full `schema.sql`: `users`, `wallets`, `categories`, `transactions`, and `password_resets`.
   - Add: `users.username` and `users.email` unique constraints; `wallets.user_id` FK; category/transaction FKs; `amount NUMERIC(15,2) CHECK (amount > 0)`; `type CHECK (type IN ('Income','Expense'))`; sensible `ON DELETE` behavior; indexes on `transactions(user_id, transaction_date)` and `transactions(wallet_id)`.
   - Add a seed script for default categories.

3. **Authentication**
   - Replace plaintext logic with Werkzeug hashing. Rehash legacy plaintext passwords on successful login.
   - Add `login_required` decorator and a single `get_current_user()` that returns `None` safely and never exposes the password column to templates (`SELECT user_id, username, ...`).
   - Clear/regenerate the session on login; configure cookie flags and a reasonable lifetime (for example 30 minutes idle or 8 hours absolute).
   - Convert logout to POST + CSRF.
   - Replace the password-reset flow with either:
     - a disabled route plus documented admin reset, or
     - a proper single-use token stored hashed with an expiry, delivered through email.
   - Remove server-side "stage" state; never trust a client-supplied `stage` value.

4. **Authorization and tenant isolation**
   - Create `services.py` helpers such as `get_owned_wallet(user_id, wallet_id)`, `get_owned_category(...)`, and `create_transaction(...)`.
   - Validate wallet/category ownership before every insert.
   - Add `t.user_id = w.user_id` to all balance queries; scope all reads by `user_id`.
   - Move categories from `username_ref` to `categories.user_id`.

5. **CSRF and output safety**
   - Add Flask-WTF `CSRFProtect` (preferred over a hand-rolled token implementation) or an equivalent tested token helper.
   - Add hidden tokens to all POST forms and `X-CSRF-Token` to all `fetch` calls.
   - Replace hand-built JSON with `tojson`.
   - Replace DOM `innerHTML` construction of user data with `textContent`/`createElement`; validate icon/color values server-side and client-side.
   - Add security headers and keep Jinja autoescaping on.

6. **Money and input validation**
   - Parse amounts with `Decimal`, reject empty/non-finite/negative/zero values and more than two decimal places.
   - Keep `NUMERIC(15,2)` in PostgreSQL; do not introduce floats for money.
   - Validate wallet name/type, category name/type/icon/color, email format, password length, and all field lengths server-side.
   - Add `transaction_date` and `notes` fields while touching the transaction form.

7. **DB lifecycle and errors**
   - Wrap connections in a context manager; close on every path, including `app.py:286` and `app.py:419`.
   - Return `503` with a friendly page when the DB is unavailable.
   - Add rollback + flash messages on all write failures; stop swallowing exceptions at `app.py:469-471`.
   - Remove open redirects based on `request.referrer`.
   - Add `MAX_CONTENT_LENGTH`, magic-byte validation, and random upload names.
   - Move the profile file input inside the form and test the upload.

**Exit criteria:** a fresh database can be created from the repo; no plaintext passwords or committed secrets; CSRF tokens on every write; user A cannot read or mutate user B's data; invalid money inputs are rejected with visible errors.

### Phase 2: Core Cashflow & UI Completion

1. **Transfers**
   - Add a `transfers(transfer_id, user_id, from_wallet_id, to_wallet_id, amount, note, transfer_date)` table.
   - Insert transfers in one DB transaction; include them in wallet balances; exclude them from income/expense totals and category reports.
   - Add a transfer form using the same wallet dropdown pattern.

2. **Budgets**
   - Add `budgets(budget_id, user_id, category_id NULL, month, limit_amount)`.
   - Build a simple CRUD page. Show actual spend vs limit per category and overall.
   - Replace the misleading "Report" naming or keep `/budgets` for budgets and move analytics to `/reports`.

3. **Recurring kosan costs**
   - Add a lightweight `recurring_bills(bill_id, user_id, name, amount, category_id, wallet_id, due_day, active)` table.
   - Show due/overdue status on the dashboard and provide a "mark paid" button that creates a normal transaction.
   - Do **not** add a scheduler, cron worker, or queue; compute due status on page load.

4. **Transaction and category workflow**
   - Add date and notes inputs to the active modals.
   - Add edit transaction, category management (`/categories`), and guarded category deletion.
   - Seed default categories on registration.
   - Fix the dashboard chart filter or remove it; initialize the budget filter year correctly.

5. **UI and mobile**
   - Remove `user-scalable=no`.
   - Verify the 360px layout: summary cards, category grid, calendar, transaction modal, and bottom navigation.
   - Compress the 2.4 MB banner and ~0.9 MB logos to appropriately sized WebP/PNG assets.
   - Fix broken navigation: `/categories`, dashboard mobile "Profile," profile FAB, favicon.
   - Use consistent language and date formatting across pages.
   - Extract shared sidebar/modal markup into Jinja includes (`_sidebar.html`, `_transaction_modal.html`) to remove the three-way duplication.

6. **Performance**
   - Replace "load every transaction" with a recent-N query or pagination.
   - Move income/expense/category/monthly totals into SQL aggregates.
   - Keep the existing server-rendered architecture; no SPA.

### Phase 3: Maintainability & Deployment Readiness

1. **Thin service layer**
   - Add `db.py` (connection/query helpers), `auth.py` (hashing/decorators), and `services.py` (wallet/category/transaction/transfer/budget operations).
   - Keep `app.py` as route definitions; avoid a per-table repository hierarchy or ORM.
   - Extract shared inline JS into `static/app.js` only where it removes real duplication.

2. **Project documentation**
   - `requirements.txt` with pinned Flask, psycopg2, and Flask-WTF versions.
   - `README.md`: PostgreSQL version, database creation, schema/seed commands, environment variables, run command, test command, and known limitations.
   - `.env.example`, `.gitignore` (including `static/uploads/`, `__pycache__`, virtualenv).
   - Document that the database password and Flask secret in git history must be rotated.

3. **Tests**
   - Use stdlib `unittest` + Flask test client (no pytest dependency required) against a dedicated test database.
   - Auth: registration hashes, valid/invalid login, logout clears session, reset token single-use/expiry.
   - Authorization: user A cannot view or mutate user B's wallets/transactions/categories.
   - Transactions: decimal parsing, negative/zero rejection, date/notes persistence, delete scoping.
   - Transfers: atomicity and balance effects.
   - CSRF: POST without token is rejected.
   - Smoke tests: dashboard/wallet/budgets return 200 for an authenticated user and redirect when anonymous.

4. **Deployment**
   - Run with `debug=False`, a production WSGI server (Waitress on Windows or Gunicorn on Linux), HTTPS, secure cookies, and environment-provided secrets.
   - Add basic security headers and a CSP compatible with locally vendored assets.
   - Provide a simple backup/restore note for PostgreSQL. No container orchestration.

---

## 4. Explicit "Do Not Build" List

These are intentionally excluded to avoid over-engineering:

- No React/Next.js/Vue SPA rewrite; keep Jinja server-rendered pages.
- No microservices, Docker, Kubernetes, or service mesh.
- No Redis, caching layer, message queue, WebSocket, or background worker.
- No GraphQL, JWT-based API, or mobile-native app.
- No ORM/Alembic migration framework; keep explicit SQL schema files and psycopg2.
- No OAuth/social login, passwordless auth, or 2FA in this scope.
- No SMTP/email infrastructure unless a proper reset-token flow is explicitly approved; disabling reset is acceptable initially.
- No bank/e-wallet integrations, statement scraping, OCR, or receipt scanning.
- No multi-currency, exchange rates, crypto, investments, or financial forecasting.
- No AI budgeting/insights/chatbot.
- No CSS framework, component library, npm build pipeline, or bundler.
- No multi-tenant teams, shared wallets, roles/permissions, or subscription billing.
- No event sourcing, CQRS, audit-log platform, or elaborate analytics warehouse.
- No cron/scheduler for recurring bills; compute due status on request.
- No full i18n framework; use consistent strings and one date/currency helper.
- No elaborate repository-per-table abstraction; a thin `services.py` is enough.

---

## 5. Approval Notes

This document is a review and reconstruction plan, not an implementation. No application files were modified.

Before implementation, confirm these three defaults:

1. **Password reset:** disable self-service reset until email delivery exists, or implement token + email now?
2. **Transfers:** dedicated `transfers` table (recommended) rather than paired Income/Expense rows?
3. **Money:** keep PostgreSQL `NUMERIC(15,2)` + Python `Decimal` (recommended), rather than migrating to integer rupiah?
