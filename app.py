"""myDuit - Personal Finance Tracker built with Flask & Supabase PostgreSQL."""

from datetime import date, timedelta
import logging
import os

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
import psycopg2
from werkzeug.security import generate_password_hash

from db import DatabaseUnavailableError, get_db
from helpers import (
    ALLOWED_CATEGORY_ICONS,
    ALLOWED_TRANSACTION_TYPES,
    ALLOWED_WALLET_TYPES,
    EMAIL_RE,
    HEX_COLOR_RE,
    MONTH_RE,
    USERNAME_RE,
    WALLET_PROVIDERS,
    clear_failed_logins,
    format_rupiah,
    get_budgets_with_progress,
    get_cashflow_totals,
    get_current_month_daily_expenses,
    get_current_user,
    get_owned_category,
    get_owned_wallet,
    get_recent_transactions,
    get_static_avatars,
    get_user_categories,
    get_user_transfers,
    get_user_wallets,
    get_yearly_expense_series,
    is_rate_limited,
    login_required,
    parse_date_input,
    parse_money,
    parse_month_input,
    record_failed_login,
    safe_redirect_target,
    save_profile_image,
    seed_default_categories,
    serialize_transactions_for_js,
    verify_password_and_upgrade,
)

load_dotenv()

logger = logging.getLogger(__name__)
csrf = CSRFProtect()


def create_app(test_config=None):
    """Create and configure the Flask application."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(base_dir, "public", "static")
    template_dir = os.path.join(base_dir, "templates")

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir,
        static_url_path="/static",
    )

    upload_folder = os.path.join(static_dir, "uploads")
    if not os.getenv("VERCEL"):
        os.makedirs(upload_folder, exist_ok=True)

    # Load secret key from environment (fail fast if missing in real runs)
    secret_key = (test_config or {}).get("SECRET_KEY") or os.getenv("SECRET_KEY", "").strip()
    if not secret_key or secret_key == "replace-with-a-long-random-secret-key":
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and configure a strong SECRET_KEY."
        )

    app.config.update(
        SECRET_KEY=secret_key,
        UPLOAD_FOLDER=upload_folder,
        MAX_CONTENT_LENGTH=3 * 1024 * 1024,  # 3 MB max upload size
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        DATABASE_URL=os.getenv("DATABASE_URL", "").strip() or None,
    )

    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)
    app.template_filter("rupiah")(format_rupiah)

    def open_db():
        return get_db(app.config.get("DATABASE_URL"))

    # --- TEMPLATE GLOBALS ---

    @app.context_processor
    def inject_common_globals():
        today = date.today()
        return {
            "today_iso": today.strftime("%Y-%m-%d"),
            "current_month_iso": today.strftime("%Y-%m"),
            "current_year": today.year,
            "allowed_icons": ALLOWED_CATEGORY_ICONS,
            "wallet_providers": WALLET_PROVIDERS,
            "current_username": session.get("username", ""),
        }

    # --- SECURITY HEADERS & ERROR HANDLERS ---

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
            "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
            "img-src 'self' data: https://*.supabase.co; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'"
        )
        return response

    @app.errorhandler(DatabaseUnavailableError)
    def handle_db_unavailable(err):
        logger.error("Database unavailable: %s", err)
        return (
            render_template(
                "error.html",
                title="Database Unavailable",
                message="Could not connect to Supabase right now. Please check your DATABASE_URL in .env and try again.",
            ),
            503,
        )

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if request.path.startswith("/api/"):
            return jsonify({"status": "error", "message": "Invalid or missing CSRF token."}), 400
        flash("Your form session expired. Please try again.")
        return redirect(url_for("login") if "user_id" not in session else url_for("dashboard"))

    @app.errorhandler(413)
    def handle_file_too_large(err):
        flash("Uploaded file is too large (maximum allowed size is 3 MB).")
        return redirect(url_for("profile"))

    @app.errorhandler(404)
    def handle_not_found(err):
        return (
            render_template(
                "error.html",
                title="Page Not Found",
                message="The page you requested does not exist.",
            ),
            404,
        )

    # --- AUTH ROUTES ---

    @app.route("/")
    def home():
        if "user_id" in session:
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if "user_id" in session:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            client_ip = request.remote_addr or "unknown"
            if is_rate_limited(client_ip):
                flash("Too many failed login attempts. Please wait a few minutes and try again.")
                return render_template("login.html"), 429

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            if not username or not password:
                flash("Please enter both username and password.")
                return render_template("login.html"), 400

            with open_db() as cur:
                cur.execute(
                    """
                    SELECT user_id, username, password_hash
                    FROM users
                    WHERE username = %s
                    """,
                    (username,),
                )
                account = cur.fetchone()

                if account and verify_password_and_upgrade(cur, account, password):
                    clear_failed_logins(client_ip)
                    session.clear()
                    session.permanent = True
                    session["user_id"] = account["user_id"]
                    session["username"] = account["username"]
                    return redirect(url_for("dashboard"))

            record_failed_login(client_ip)
            flash("Incorrect username or password.")
            return render_template("login.html"), 401

        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if "user_id" in session:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not USERNAME_RE.match(username):
                flash("Username must be 3-30 characters (letters, numbers, underscores only).")
                return render_template("register.html"), 400

            if not EMAIL_RE.match(email) or len(email) > 120:
                flash("Please enter a valid email address.")
                return render_template("register.html"), 400

            if len(password) < 8:
                flash("Password must be at least 8 characters long.")
                return render_template("register.html"), 400

            if password != confirm_password:
                flash("Passwords do not match.")
                return render_template("register.html"), 400

            password_hash = generate_password_hash(password)

            with open_db() as cur:
                cur.execute(
                    """
                    SELECT user_id FROM users
                    WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s)
                    """,
                    (username, email),
                )
                if cur.fetchone():
                    flash("Username or email is already registered.")
                    return render_template("register.html"), 409

                cur.execute(
                    """
                    INSERT INTO users (username, email, password_hash, full_name, profile_pic)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING user_id
                    """,
                    (username, email, password_hash, username, None),
                )
                new_user_id = cur.fetchone()["user_id"]
                seed_default_categories(cur, new_user_id)

            flash("Registration successful! Please sign in.")
            return redirect(url_for("login"))

        return render_template("register.html")

    @app.route("/forgot_password", methods=["GET"])
    def forgot_password():
        if "user_id" in session:
            return redirect(url_for("dashboard"))
        return render_template("forgot_password.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        session.clear()
        flash("You have been logged out.")
        return redirect(url_for("login"))

    # --- DASHBOARD ---

    @app.route("/dashboard")
    @login_required
    def dashboard():
        user_id = session["user_id"]
        today = date.today()
        month_str = today.strftime("%Y-%m")

        with open_db() as cur:
            user = get_current_user(cur, user_id)
            if not user:
                session.clear()
                return redirect(url_for("login"))

            wallets = get_user_wallets(cur, user_id)
            categories = get_user_categories(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=250)
            total_income, total_expense = get_cashflow_totals(cur, user_id)
            yearly_expenses = get_yearly_expense_series(cur, user_id, today.year)
            monthly_daily_map = get_current_month_daily_expenses(cur, user_id, today.year, today.month)
            budgets, total_month_spent = get_budgets_with_progress(cur, user_id, month_str)

        balance = sum(w["current_balance"] for w in wallets)
        transactions_json = serialize_transactions_for_js(transactions)
        sorted_wallets = sorted(wallets, key=lambda w: w["wallet_name"].lower())

        return render_template(
            "dashboard.html",
            user=user,
            username=user["username"],
            wallets=sorted_wallets,
            categories=categories,
            transactions=transactions,
            transactions_json=transactions_json,
            balance=balance,
            total_income=total_income,
            total_expense=total_expense,
            yearly_expenses=yearly_expenses,
            monthly_daily_expenses=monthly_daily_map,
            budgets=budgets[:3],
            total_month_spent=total_month_spent,
            active_page="dashboard",
            current_endpoint="dashboard",
        )

    # --- WALLETS & TRANSFERS ---

    @app.route("/wallet", methods=["GET", "POST"])
    @login_required
    def wallet():
        user_id = session["user_id"]

        if request.method == "POST":
            wallet_name = request.form.get("wallet_name", "").strip()
            wallet_type = request.form.get("wallet_type", "").strip()
            raw_balance = request.form.get("initial_balance", "0")

            if not wallet_name or len(wallet_name) > 60:
                flash("Wallet name is required (max 60 characters).")
                return redirect(url_for("wallet"))

            if wallet_type not in ALLOWED_WALLET_TYPES:
                flash("Please choose a valid wallet type.")
                return redirect(url_for("wallet"))

            initial_balance, err = parse_money(raw_balance, allow_zero=True)
            if err:
                flash(f"Initial balance error: {err}")
                return redirect(url_for("wallet"))

            with open_db() as cur:
                cur.execute(
                    """
                    INSERT INTO wallets (user_id, wallet_name, wallet_type, initial_balance)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (user_id, wallet_name, wallet_type, initial_balance),
                )

            flash(f"Wallet '{wallet_name}' added.")
            return redirect(url_for("wallet"))

        with open_db() as cur:
            user = get_current_user(cur, user_id)
            wallets = get_user_wallets(cur, user_id)
            categories = get_user_categories(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=250)
            transfers = get_user_transfers(cur, user_id, limit=30)
            total_income, total_expense = get_cashflow_totals(cur, user_id)

        balance = sum(w["current_balance"] for w in wallets)
        transactions_json = serialize_transactions_for_js(transactions)

        return render_template(
            "wallet.html",
            user=user,
            username=user["username"],
            wallets=wallets,
            categories=categories,
            transactions=transactions,
            transactions_json=transactions_json,
            transfers=transfers,
            balance=balance,
            total_income=total_income,
            total_expense=total_expense,
            active_page="wallet",
            current_endpoint="wallet",
        )

    @app.route("/transfer", methods=["POST"])
    @login_required
    def transfer():
        user_id = session["user_id"]
        next_page = request.form.get("next_page", "wallet")

        try:
            from_id = int(request.form.get("from_wallet_id", ""))
            to_id = int(request.form.get("to_wallet_id", ""))
        except ValueError:
            flash("Please select both source and destination wallets.")
            return safe_redirect_target(next_page, default="wallet")

        if from_id == to_id:
            flash("Source and destination wallets must be different.")
            return safe_redirect_target(next_page, default="wallet")

        amount, err = parse_money(request.form.get("amount"))
        if err:
            flash(err)
            return safe_redirect_target(next_page, default="wallet")

        transfer_date, date_err = parse_date_input(request.form.get("transfer_date"))
        if date_err:
            flash(date_err)
            return safe_redirect_target(next_page, default="wallet")

        note = request.form.get("note", "").strip()[:300]

        with open_db() as cur:
            from_wallet = get_owned_wallet(cur, user_id, from_id)
            to_wallet = get_owned_wallet(cur, user_id, to_id)
            if not from_wallet or not to_wallet:
                flash("Invalid wallet selection.")
                return safe_redirect_target(next_page, default="wallet")

            cur.execute(
                """
                INSERT INTO transfers (user_id, from_wallet_id, to_wallet_id, amount, note, transfer_date)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (user_id, from_id, to_id, amount, note, transfer_date),
            )

        flash(f"Transferred {format_rupiah(amount)} from {from_wallet['wallet_name']} to {to_wallet['wallet_name']}.")
        return safe_redirect_target(next_page, default="wallet")

    @app.route("/delete_transfer/<int:transfer_id>", methods=["POST"])
    @login_required
    def delete_transfer(transfer_id):
        user_id = session["user_id"]
        with open_db() as cur:
            cur.execute(
                "DELETE FROM transfers WHERE transfer_id = %s AND user_id = %s",
                (transfer_id, user_id),
            )
            deleted = cur.rowcount
        flash("Transfer deleted." if deleted else "Transfer not found.")
        return redirect(url_for("wallet"))

    @app.route("/delete_wallets", methods=["POST"])
    @login_required
    def delete_wallets():
        user_id = session["user_id"]
        raw_ids = request.form.getlist("delete_wallet_ids")
        wallet_ids = [int(wid) for wid in raw_ids if wid.isdigit()]

        if not wallet_ids:
            flash("Select at least one wallet.")
            return redirect(url_for("wallet"))

        archived_count = 0
        deleted_count = 0

        with open_db() as cur:
            for wid in wallet_ids:
                owned = get_owned_wallet(cur, user_id, wid, active_only=True)
                if not owned:
                    continue

                cur.execute(
                    """
                    SELECT
                        EXISTS(SELECT 1 FROM transactions WHERE wallet_id = %s AND user_id = %s)
                        OR EXISTS(
                            SELECT 1 FROM transfers
                            WHERE user_id = %s AND (from_wallet_id = %s OR to_wallet_id = %s)
                        ) AS has_history
                    """,
                    (wid, user_id, user_id, wid, wid),
                )
                has_history = cur.fetchone()["has_history"]

                if has_history:
                    cur.execute(
                        "UPDATE wallets SET archived_at = NOW() WHERE wallet_id = %s AND user_id = %s",
                        (wid, user_id),
                    )
                    archived_count += 1
                else:
                    cur.execute(
                        "DELETE FROM wallets WHERE wallet_id = %s AND user_id = %s",
                        (wid, user_id),
                    )
                    deleted_count += 1

        if archived_count and deleted_count:
            flash(f"Archived {archived_count} wallet(s) with history and deleted {deleted_count} empty wallet(s).")
        elif archived_count:
            flash(f"Archived {archived_count} wallet(s) so your transaction history stays safe.")
        elif deleted_count:
            flash(f"Deleted {deleted_count} empty wallet(s).")
        else:
            flash("No matching wallets were updated.")

        return redirect(url_for("wallet"))

    # --- TRANSACTIONS ---

    @app.route("/add_transaction", methods=["POST"])
    @login_required
    def add_transaction():
        user_id = session["user_id"]
        next_page = request.form.get("next_page", "dashboard")

        name = request.form.get("name", "").strip()
        t_type = request.form.get("type", "Expense").strip()
        notes = request.form.get("notes", "").strip()[:500]
        raw_amount = request.form.get("amount", "")
        raw_date = request.form.get("transaction_date", "")

        if not name or len(name) > 100:
            flash("Transaction title is required (max 100 characters).")
            return safe_redirect_target(next_page)

        if t_type not in ALLOWED_TRANSACTION_TYPES:
            flash("Invalid transaction type.")
            return safe_redirect_target(next_page)

        amount, err = parse_money(raw_amount)
        if err:
            flash(err)
            return safe_redirect_target(next_page)

        tx_date, date_err = parse_date_input(raw_date)
        if date_err:
            flash(date_err)
            return safe_redirect_target(next_page)

        try:
            wallet_id = int(request.form.get("wallet_id", ""))
            category_id = int(request.form.get("category_id", ""))
        except ValueError:
            flash("Please select both a wallet and a category.")
            return safe_redirect_target(next_page)

        with open_db() as cur:
            if not get_owned_wallet(cur, user_id, wallet_id):
                flash("Selected wallet was not found.")
                return safe_redirect_target(next_page)

            if not get_owned_category(cur, user_id, category_id, expected_type=t_type):
                flash("Selected category does not match your account or transaction type.")
                return safe_redirect_target(next_page)

            cur.execute(
                """
                INSERT INTO transactions
                    (user_id, wallet_id, category_id, transaction_name, type, amount, notes, transaction_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, wallet_id, category_id, name, t_type, amount, notes, tx_date),
            )

        flash("Transaction saved!")
        return safe_redirect_target(next_page)

    @app.route("/edit_transaction/<int:transaction_id>", methods=["POST"])
    @login_required
    def edit_transaction(transaction_id):
        user_id = session["user_id"]
        next_page = request.form.get("next_page", "dashboard")

        name = request.form.get("name", "").strip()
        t_type = request.form.get("type", "Expense").strip()
        notes = request.form.get("notes", "").strip()[:500]
        raw_amount = request.form.get("amount", "")
        raw_date = request.form.get("transaction_date", "")

        if not name or len(name) > 100 or t_type not in ALLOWED_TRANSACTION_TYPES:
            flash("Invalid transaction title or type.")
            return safe_redirect_target(next_page)

        amount, err = parse_money(raw_amount)
        if err:
            flash(err)
            return safe_redirect_target(next_page)

        tx_date, date_err = parse_date_input(raw_date)
        if date_err:
            flash(date_err)
            return safe_redirect_target(next_page)

        try:
            wallet_id = int(request.form.get("wallet_id", ""))
            category_id = int(request.form.get("category_id", ""))
        except ValueError:
            flash("Please select both a wallet and a category.")
            return safe_redirect_target(next_page)

        with open_db() as cur:
            if not get_owned_wallet(cur, user_id, wallet_id):
                flash("Selected wallet was not found.")
                return safe_redirect_target(next_page)

            if not get_owned_category(cur, user_id, category_id, expected_type=t_type):
                flash("Selected category does not match your account or transaction type.")
                return safe_redirect_target(next_page)

            cur.execute(
                """
                UPDATE transactions
                SET wallet_id = %s,
                    category_id = %s,
                    transaction_name = %s,
                    type = %s,
                    amount = %s,
                    notes = %s,
                    transaction_date = %s
                WHERE transaction_id = %s AND user_id = %s
                """,
                (wallet_id, category_id, name, t_type, amount, notes, tx_date, transaction_id, user_id),
            )
            updated = cur.rowcount

        flash("Transaction updated!" if updated else "Transaction not found.")
        return safe_redirect_target(next_page)

    @app.route("/delete_transaction/<int:transaction_id>", methods=["POST"])
    @login_required
    def delete_transaction(transaction_id):
        user_id = session["user_id"]
        next_page = request.form.get("next_page", "dashboard")

        with open_db() as cur:
            cur.execute(
                "DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s",
                (transaction_id, user_id),
            )
            deleted = cur.rowcount

        flash("Transaction deleted." if deleted else "Transaction not found.")
        return safe_redirect_target(next_page)

    # --- CATEGORIES ---

    @app.route("/categories", methods=["GET", "POST"])
    @login_required
    def categories():
        user_id = session["user_id"]

        if request.method == "POST":
            action = request.form.get("action", "create")
            cat_name = request.form.get("category_name", "").strip()
            cat_type = request.form.get("type", "Expense").strip()
            icon_class = request.form.get("icon_class", "fas fa-wallet").strip()
            color_code = request.form.get("color_code", "#59239C").strip()

            if not cat_name or len(cat_name) > 60:
                flash("Category name is required (max 60 characters).")
                return redirect(url_for("categories"))

            if action != "edit" and cat_type not in ALLOWED_TRANSACTION_TYPES:
                flash("Invalid category type.")
                return redirect(url_for("categories"))

            if icon_class not in ALLOWED_CATEGORY_ICONS:
                flash("Please choose a valid icon.")
                return redirect(url_for("categories"))

            if not HEX_COLOR_RE.match(color_code):
                flash("Please pick a valid hex color.")
                return redirect(url_for("categories"))

            try:
                with open_db() as cur:
                    if action == "edit":
                        cat_id = int(request.form.get("category_id", ""))
                        cur.execute(
                            """
                            UPDATE categories
                            SET category_name = %s, icon_class = %s, color_code = %s
                            WHERE category_id = %s AND user_id = %s
                            """,
                            (cat_name, icon_class, color_code, cat_id, user_id),
                        )
                        flash("Category updated!" if cur.rowcount else "Category not found.")
                    else:
                        cur.execute(
                            """
                            INSERT INTO categories (user_id, category_name, type, icon_class, color_code)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (user_id, cat_name, cat_type, icon_class, color_code),
                        )
                        flash(f"Category '{cat_name}' added.")
            except psycopg2.IntegrityError:
                flash("A category with that name and type already exists.")
            except ValueError:
                flash("Invalid category ID.")

            return redirect(url_for("categories"))

        with open_db() as cur:
            user = get_current_user(cur, user_id)
            category_list = get_user_categories(cur, user_id)
            wallets = get_user_wallets(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=250)

        return render_template(
            "categories.html",
            user=user,
            username=user["username"],
            categories=category_list,
            wallets=wallets,
            transactions=transactions,
            transactions_json=serialize_transactions_for_js(transactions),
            active_page="categories",
            current_endpoint="categories",
        )

    @app.route("/delete_category/<int:category_id>", methods=["POST"])
    @login_required
    def delete_category(category_id):
        user_id = session["user_id"]

        with open_db() as cur:
            cur.execute(
                """
                SELECT
                    EXISTS(SELECT 1 FROM transactions WHERE category_id = %s AND user_id = %s)
                    OR EXISTS(SELECT 1 FROM budgets WHERE category_id = %s AND user_id = %s) AS in_use
                """,
                (category_id, user_id, category_id, user_id),
            )
            if cur.fetchone()["in_use"]:
                flash("Cannot delete this category because transactions or budgets still use it.")
                return redirect(url_for("categories"))

            cur.execute(
                "DELETE FROM categories WHERE category_id = %s AND user_id = %s",
                (category_id, user_id),
            )
            deleted = cur.rowcount

        flash("Category deleted." if deleted else "Category not found.")
        return redirect(url_for("categories"))

    @app.route("/api/add_category_ajax", methods=["POST"])
    @login_required
    def add_category_ajax():
        user_id = session["user_id"]
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "Invalid JSON body."}), 400

        cat_name = str(data.get("category_name", "")).strip()
        cat_type = str(data.get("type", "Expense")).strip()
        icon_class = str(data.get("icon_class", "fas fa-wallet")).strip()
        color_code = str(data.get("color_code", "#59239C")).strip()

        if not cat_name or len(cat_name) > 60:
            return jsonify({"status": "error", "message": "Category name must be 1-60 characters."}), 400
        if cat_type not in ALLOWED_TRANSACTION_TYPES:
            return jsonify({"status": "error", "message": "Invalid category type."}), 400
        if icon_class not in ALLOWED_CATEGORY_ICONS:
            return jsonify({"status": "error", "message": "Invalid icon selected."}), 400
        if not HEX_COLOR_RE.match(color_code):
            return jsonify({"status": "error", "message": "Invalid hex color code."}), 400

        try:
            with open_db() as cur:
                cur.execute(
                    """
                    INSERT INTO categories (user_id, category_name, type, icon_class, color_code)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING category_id
                    """,
                    (user_id, cat_name, cat_type, icon_class, color_code),
                )
                new_id = cur.fetchone()["category_id"]

            return (
                jsonify(
                    {
                        "status": "success",
                        "category_id": new_id,
                        "name": cat_name,
                        "type": cat_type,
                        "icon": icon_class,
                        "color": color_code,
                    }
                ),
                201,
            )
        except psycopg2.IntegrityError:
            return jsonify({"status": "error", "message": "Category already exists."}), 409
        except DatabaseUnavailableError:
            raise
        except Exception:
            logger.exception("Unexpected error adding category via AJAX")
            return jsonify({"status": "error", "message": "Could not create category right now."}), 500

    # --- BUDGETS & REPORTS ---

    @app.route("/budgets", methods=["GET", "POST"])
    @login_required
    def budgets():
        user_id = session["user_id"]

        if request.method == "POST":
            month_str = request.form.get("month", "").strip()
            raw_cat_id = request.form.get("category_id", "").strip()
            raw_limit = request.form.get("limit_amount", "")

            if not MONTH_RE.match(month_str):
                flash("Please pick a valid month (YYYY-MM).")
                return redirect(url_for("budgets"))

            limit_amount, err = parse_money(raw_limit)
            if err:
                flash(err)
                return redirect(url_for("budgets", month=month_str))

            category_id = None
            if raw_cat_id:
                try:
                    category_id = int(raw_cat_id)
                except ValueError:
                    flash("Invalid category selection.")
                    return redirect(url_for("budgets", month=month_str))

            with open_db() as cur:
                if category_id is not None:
                    cat = get_owned_category(cur, user_id, category_id, expected_type="Expense")
                    if not cat:
                        flash("Budgets can only be set on your Expense categories.")
                        return redirect(url_for("budgets", month=month_str))

                    cur.execute(
                        """
                        SELECT budget_id FROM budgets
                        WHERE user_id = %s AND month = %s AND category_id = %s
                        """,
                        (user_id, month_str, category_id),
                    )
                else:
                    cur.execute(
                        """
                        SELECT budget_id FROM budgets
                        WHERE user_id = %s AND month = %s AND category_id IS NULL
                        """,
                        (user_id, month_str),
                    )

                existing = cur.fetchone()
                if existing:
                    cur.execute(
                        "UPDATE budgets SET limit_amount = %s WHERE budget_id = %s AND user_id = %s",
                        (limit_amount, existing["budget_id"], user_id),
                    )
                    flash("Monthly budget limit updated!")
                else:
                    cur.execute(
                        """
                        INSERT INTO budgets (user_id, category_id, month, limit_amount)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (user_id, category_id, month_str, limit_amount),
                    )
                    flash("Monthly budget saved!")

            return redirect(url_for("budgets", month=month_str))

        selected_month = parse_month_input(request.args.get("month"))

        with open_db() as cur:
            user = get_current_user(cur, user_id)
            budget_items, total_month_spent = get_budgets_with_progress(cur, user_id, selected_month)
            categories = get_user_categories(cur, user_id)
            wallets = get_user_wallets(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=250)

        expense_categories = [c for c in categories if c["type"] == "Expense"]

        return render_template(
            "budgets.html",
            user=user,
            username=user["username"],
            selected_month=selected_month,
            budgets=budget_items,
            total_month_spent=total_month_spent,
            expense_categories=expense_categories,
            categories=categories,
            wallets=wallets,
            transactions=transactions,
            transactions_json=serialize_transactions_for_js(transactions),
            active_page="budgets",
            current_endpoint="budgets",
        )

    @app.route("/delete_budget/<int:budget_id>", methods=["POST"])
    @login_required
    def delete_budget(budget_id):
        user_id = session["user_id"]
        month_str = parse_month_input(request.form.get("month"))
        with open_db() as cur:
            cur.execute(
                "DELETE FROM budgets WHERE budget_id = %s AND user_id = %s",
                (budget_id, user_id),
            )
            deleted = cur.rowcount
        flash("Budget removed." if deleted else "Budget not found.")
        return redirect(url_for("budgets", month=month_str))

    @app.route("/reports")
    @login_required
    def reports():
        user_id = session["user_id"]
        with open_db() as cur:
            user = get_current_user(cur, user_id)
            wallets = get_user_wallets(cur, user_id)
            categories = get_user_categories(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=500)
            total_income, total_expense = get_cashflow_totals(cur, user_id)

        balance = sum(w["current_balance"] for w in wallets)
        transactions_json = serialize_transactions_for_js(transactions)

        return render_template(
            "reports.html",
            user=user,
            username=user["username"],
            wallets=wallets,
            categories=categories,
            transactions=transactions,
            transactions_json=transactions_json,
            balance=balance,
            total_income=total_income,
            total_expense=total_expense,
            active_page="reports",
            current_endpoint="reports",
        )

    # --- PROFILE ---

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        user_id = session["user_id"]
        static_avatars = get_static_avatars(app.static_folder)

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()[:100]
            email = request.form.get("email", "").strip().lower()
            selected_avatar = request.form.get("selected_avatar", "").strip()

            if not EMAIL_RE.match(email) or len(email) > 120:
                flash("Please enter a valid email address.")
                return redirect(url_for("profile"))

            new_profile_pic = None

            # 1. Uploaded custom photo takes priority if a file was chosen
            uploaded_file = request.files.get("photo_upload")
            if uploaded_file and uploaded_file.filename:
                saved_path, img_err = save_profile_image(uploaded_file, app.config["UPLOAD_FOLDER"])
                if img_err:
                    flash(img_err)
                    return redirect(url_for("profile"))
                new_profile_pic = saved_path
            elif selected_avatar:
                if selected_avatar not in static_avatars:
                    flash("Invalid avatar selection.")
                    return redirect(url_for("profile"))
                new_profile_pic = selected_avatar

            try:
                with open_db() as cur:
                    cur.execute(
                        "SELECT user_id FROM users WHERE LOWER(email) = LOWER(%s) AND user_id <> %s",
                        (email, user_id),
                    )
                    if cur.fetchone():
                        flash("That email address is already used by another account.")
                        return redirect(url_for("profile"))

                    if new_profile_pic:
                        cur.execute(
                            """
                            UPDATE users
                            SET full_name = %s, email = %s, profile_pic = %s
                            WHERE user_id = %s
                            """,
                            (full_name or session["username"], email, new_profile_pic, user_id),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE users
                            SET full_name = %s, email = %s
                            WHERE user_id = %s
                            """,
                            (full_name or session["username"], email, user_id),
                        )
                flash("Profile updated successfully!")
            except psycopg2.IntegrityError:
                flash("Could not update email because it is already taken.")

            return redirect(url_for("profile"))

        with open_db() as cur:
            user = get_current_user(cur, user_id)
            wallets = get_user_wallets(cur, user_id)
            categories = get_user_categories(cur, user_id)
            transactions = get_recent_transactions(cur, user_id, limit=100)

        return render_template(
            "profile.html",
            user=user,
            username=user["username"],
            static_avatars=static_avatars,
            wallets=wallets,
            categories=categories,
            transactions=transactions,
            transactions_json=serialize_transactions_for_js(transactions),
            active_page="profile",
            current_endpoint="profile",
        )

    return app


# Expose `app` at module level for Vercel Zero-Config Flask & WSGI servers
app = create_app() if (os.getenv("SECRET_KEY") or os.getenv("VERCEL")) else None


if __name__ == "__main__":
    local_app = app or create_app()
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    local_app.run(debug=debug_mode, use_reloader=False)
