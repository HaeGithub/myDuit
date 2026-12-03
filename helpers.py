"""Simple helper functions for validation, auth, uploads, and SQL queries."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
import hmac
import io
import os
import re
import time
import urllib.error
import urllib.request
import uuid

from flask import current_app, flash, jsonify, redirect, request, session, url_for
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash


# --- ALLOWED VALUES (single source of truth for backend + UI) ---

ALLOWED_WALLET_TYPES = ("Bank", "E-Wallet", "Cash")
ALLOWED_TRANSACTION_TYPES = ("Expense", "Income")

WALLET_PROVIDERS = [
    {"name": "BCA", "type": "Bank", "icon": "bca-icon.png", "label": "Bank BCA"},
    {"name": "Mandiri", "type": "Bank", "icon": "mandiri-icon.png", "label": "Bank Mandiri"},
    {"name": "BNI", "type": "Bank", "icon": "bni-icon.png", "label": "Bank BNI"},
    {"name": "BRI", "type": "Bank", "icon": "bri-icon.png", "label": "Bank BRI"},
    {"name": "GoPay", "type": "E-Wallet", "icon": "gopay-icon.jpg", "label": "GoPay"},
    {"name": "OVO", "type": "E-Wallet", "icon": "ovo-icon.jpg", "label": "OVO"},
    {"name": "DANA", "type": "E-Wallet", "icon": "dana-icon.png", "label": "DANA"},
    {"name": "ShopeePay", "type": "E-Wallet", "icon": "shopeepay-icon.png", "label": "ShopeePay"},
    {"name": "Cash", "type": "Cash", "icon": None, "label": "Cash"},
]

ALLOWED_CATEGORY_ICONS = (
    "fas fa-utensils",
    "fas fa-shopping-bag",
    "fas fa-shopping-cart",
    "fas fa-bus",
    "fas fa-home",
    "fas fa-gamepad",
    "fas fa-heartbeat",
    "fas fa-graduation-cap",
    "fas fa-cat",
    "fas fa-coffee",
    "fas fa-plane",
    "fas fa-wifi",
    "fas fa-wallet",
    "fas fa-briefcase",
    "fas fa-laptop-code",
    "fas fa-gift",
)

DEFAULT_CATEGORIES = [
    ("Food & Drink", "Expense", "fas fa-utensils", "#59239C"),
    ("Transport", "Expense", "fas fa-bus", "#2575FC"),
    ("Shopping", "Expense", "fas fa-shopping-bag", "#E11D48"),
    ("Bills & Kos", "Expense", "fas fa-home", "#F59E0B"),
    ("Entertainment", "Expense", "fas fa-gamepad", "#8B5CF6"),
    ("Health", "Expense", "fas fa-heartbeat", "#10B981"),
    ("Allowance", "Income", "fas fa-wallet", "#05CD99"),
    ("Salary", "Income", "fas fa-briefcase", "#0EA5E9"),
    ("Side Project", "Income", "fas fa-laptop-code", "#7E3FCE"),
]

ALLOWED_IMAGE_FORMATS = {
    "PNG": "png",
    "JPEG": "jpg",
    "GIF": "gif",
    "WEBP": "webp",
}

IMAGE_MIME_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
MONEY_RE = re.compile(r"^\d+(?:\.\d{1,2})?$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

MAX_MONEY = Decimal("9999999999999.99")

# Simple in-memory per-IP login throttle: {ip: [timestamps]}
_LOGIN_ATTEMPTS = defaultdict(list)


# --- FORMATTING & VALIDATION ---

def format_rupiah(value):
    """Format a Decimal/number cleanly as Rupiah, preserving cents only if non-zero."""
    if value is None:
        return "Rp0"
    dec = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "-" if dec < 0 else ""
    dec = abs(dec)

    whole, frac = f"{dec:.2f}".split(".")
    whole_formatted = f"{int(whole):,}".replace(",", ".")
    if frac == "00":
        return f"{sign}Rp{whole_formatted}"
    return f"{sign}Rp{whole_formatted},{frac}"


def get_wallet_icon(wallet_name, wallet_type):
    """Return the static image filename for known Indonesian banks/e-wallets, or None."""
    upper_name = (wallet_name or "").upper()
    for provider in WALLET_PROVIDERS:
        if provider["icon"] and provider["name"].upper() in upper_name:
            return provider["icon"]
    return None


def parse_money(raw_value, allow_zero=False):
    """
    Parse user-entered money safely using Decimal.
    Returns (Decimal_value, None) or (None, error_message).
    """
    text = (raw_value or "").strip()
    if not text:
        return None, "Amount is required."

    if not MONEY_RE.match(text):
        return None, "Enter a valid positive number with at most 2 decimal places (e.g. 50000 or 50000.50)."

    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None, "Invalid monetary amount."

    if amount > MAX_MONEY:
        return None, "Amount exceeds maximum supported limit."
    if allow_zero and amount < 0:
        return None, "Amount cannot be negative."
    if not allow_zero and amount <= 0:
        return None, "Amount must be greater than zero."

    return amount.quantize(Decimal("0.01")), None


def parse_date_input(raw_value, fallback=None):
    """Parse YYYY-MM-DD into a date object, or return (None, error_message)."""
    text = (raw_value or "").strip()
    if not text:
        return (fallback or date.today()), None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date(), None
    except ValueError:
        return None, "Please enter a valid date (YYYY-MM-DD)."


def parse_month_input(raw_value):
    """Validate YYYY-MM month filter, falling back to current local month."""
    text = (raw_value or "").strip()
    if MONTH_RE.match(text):
        return text
    return date.today().strftime("%Y-%m")


def get_static_avatars(static_folder):
    """Return sorted list of built-in avatar filenames under static/."""
    avatars = []
    for i in range(1, 15):
        for ext in ("png", "jpg", "jpeg", "webp"):
            fname = f"poto-{i}.{ext}"
            if os.path.exists(os.path.join(static_folder, fname)):
                avatars.append(fname)
                break
    return avatars


def _upload_to_supabase_storage(filename, raw_bytes, mime_type):
    """Upload validated image bytes to a public Supabase Storage bucket."""
    supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    bucket = os.getenv("SUPABASE_AVATAR_BUCKET", "avatars").strip() or "avatars"

    if not supabase_url or not service_key:
        return None, None

    endpoint = f"{supabase_url}/storage/v1/object/{bucket}/{filename}"
    req = urllib.request.Request(
        endpoint,
        data=raw_bytes,
        method="POST",
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": mime_type,
            "x-upsert": "true",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                return f"{supabase_url}/storage/v1/object/public/{bucket}/{filename}", None
    except (urllib.error.HTTPError, urllib.error.URLError):
        return None, "Could not upload image to Supabase Storage. Please try again or pick a built-in avatar."

    return None, "Could not upload image to Supabase Storage."


def save_profile_image(file_storage, upload_folder):
    """
    Verify image content using Pillow (not just filename extension) and save either
    to Supabase Storage (recommended for Vercel) or local disk in dev.
    Returns (stored_path_or_url, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    raw_bytes = file_storage.read()
    if not raw_bytes:
        return None, "Uploaded file is empty."

    if len(raw_bytes) > 3 * 1024 * 1024:
        return None, "Profile image must be 3 MB or smaller."

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img_format = img.format
            img.verify()
    except (UnidentifiedImageError, OSError):
        return None, "Invalid image file. Please upload a PNG, JPEG, GIF, or WebP image."

    ext = ALLOWED_IMAGE_FORMATS.get(img_format)
    if not ext:
        return None, "Unsupported image format. Allowed: PNG, JPEG, GIF, WebP."

    new_filename = f"{uuid.uuid4().hex}.{ext}"

    # Prefer Supabase Storage when configured (required for persistent uploads on Vercel)
    if os.getenv("SUPABASE_URL", "").strip() and os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip():
        return _upload_to_supabase_storage(new_filename, raw_bytes, IMAGE_MIME_TYPES[ext])

    if os.getenv("VERCEL"):
        return None, "Custom uploads require Supabase Storage on Vercel. Please pick one of the built-in avatars."

    os.makedirs(upload_folder, exist_ok=True)
    save_path = os.path.join(upload_folder, new_filename)
    with open(save_path, "wb") as out_file:
        out_file.write(raw_bytes)

    return f"uploads/{new_filename}", None


# --- AUTHENTICATION HELPERS ---

def login_required(view_func):
    """Require an authenticated user_id in session."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"status": "error", "message": "Unauthorized"}), 401
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapped


def is_rate_limited(client_ip, max_attempts=10, window_seconds=300):
    """Basic sliding-window rate limiter to slow down brute-force login attempts."""
    if current_app.config.get("TESTING"):
        return False
    now = time.monotonic()
    recent = [ts for ts in _LOGIN_ATTEMPTS[client_ip] if now - ts < window_seconds]
    _LOGIN_ATTEMPTS[client_ip] = recent
    return len(recent) >= max_attempts


def record_failed_login(client_ip):
    _LOGIN_ATTEMPTS[client_ip].append(time.monotonic())


def clear_failed_logins(client_ip):
    _LOGIN_ATTEMPTS.pop(client_ip, None)


def verify_password_and_upgrade(cur, user_row, plain_password):
    """
    Verify hashed passwords with Werkzeug. If a migrated legacy user still has
    a plaintext password stored, verify safely and immediately rehash it.
    """
    stored = user_row["password_hash"] or ""
    if stored.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(stored, plain_password)

    # Legacy plaintext fallback for migrated accounts
    if hmac.compare_digest(stored, plain_password):
        new_hash = generate_password_hash(plain_password)
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE user_id = %s",
            (new_hash, user_row["user_id"]),
        )
        return True
    return False


def safe_redirect_target(target_name, default="dashboard"):
    """Allow redirects only to known internal route names (prevents open redirects)."""
    allowed = {"dashboard", "wallet", "budgets", "reports", "categories", "profile"}
    endpoint = target_name if target_name in allowed else default
    return redirect(url_for(endpoint))


# --- DATABASE QUERY HELPERS ---

def get_current_user(cur, user_id):
    """Load the logged-in user without ever selecting password_hash."""
    cur.execute(
        """
        SELECT user_id, username, email, full_name, profile_pic, created_at
        FROM users
        WHERE user_id = %s
        """,
        (user_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def seed_default_categories(cur, user_id):
    """Give newly registered users starter Income and Expense categories."""
    for name, cat_type, icon, color in DEFAULT_CATEGORIES:
        cur.execute(
            """
            INSERT INTO categories (user_id, category_name, type, icon_class, color_code)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, type, category_name) DO NOTHING
            """,
            (user_id, name, cat_type, icon, color),
        )


def get_user_wallets(cur, user_id, include_archived=False):
    """
    Compute each wallet's current balance cleanly without JOIN row multiplication:
    initial_balance + net(transactions) + transfers_in - transfers_out.
    """
    archive_filter = "" if include_archived else "AND w.archived_at IS NULL"
    cur.execute(
        f"""
        SELECT
            w.wallet_id,
            w.user_id,
            w.wallet_name,
            w.wallet_type,
            w.initial_balance,
            w.archived_at,
            (
                w.initial_balance
                + COALESCE(tx.net_tx, 0)
                + COALESCE(tin.total_in, 0)
                - COALESCE(tout.total_out, 0)
            ) AS current_balance
        FROM wallets w
        LEFT JOIN (
            SELECT wallet_id,
                   SUM(CASE WHEN type = 'Income' THEN amount ELSE -amount END) AS net_tx
            FROM transactions
            WHERE user_id = %s
            GROUP BY wallet_id
        ) tx ON tx.wallet_id = w.wallet_id
        LEFT JOIN (
            SELECT to_wallet_id AS wallet_id, SUM(amount) AS total_in
            FROM transfers
            WHERE user_id = %s
            GROUP BY to_wallet_id
        ) tin ON tin.wallet_id = w.wallet_id
        LEFT JOIN (
            SELECT from_wallet_id AS wallet_id, SUM(amount) AS total_out
            FROM transfers
            WHERE user_id = %s
            GROUP BY from_wallet_id
        ) tout ON tout.wallet_id = w.wallet_id
        WHERE w.user_id = %s {archive_filter}
        ORDER BY w.wallet_id ASC
        """,
        (user_id, user_id, user_id, user_id),
    )
    wallets = []
    for row in cur.fetchall():
        item = dict(row)
        item["icon_file"] = get_wallet_icon(item["wallet_name"], item["wallet_type"])
        wallets.append(item)
    return wallets


def get_owned_wallet(cur, user_id, wallet_id, active_only=True):
    """Return wallet dict if owned by user_id, else None."""
    sql = "SELECT wallet_id, user_id, wallet_name, wallet_type, archived_at FROM wallets WHERE wallet_id = %s AND user_id = %s"
    if active_only:
        sql += " AND archived_at IS NULL"
    cur.execute(sql, (wallet_id, user_id))
    row = cur.fetchone()
    return dict(row) if row else None


def get_user_categories(cur, user_id):
    """Return all categories belonging to user_id along with usage counts."""
    cur.execute(
        """
        SELECT
            c.category_id,
            c.user_id,
            c.category_name,
            c.type,
            c.icon_class,
            c.color_code,
            COUNT(t.transaction_id) AS tx_count
        FROM categories c
        LEFT JOIN transactions t
            ON t.category_id = c.category_id AND t.user_id = c.user_id
        WHERE c.user_id = %s
        GROUP BY c.category_id
        ORDER BY c.type ASC, c.category_name ASC
        """,
        (user_id,),
    )
    return [dict(row) for row in cur.fetchall()]


def get_owned_category(cur, user_id, category_id, expected_type=None):
    """Return category dict if owned by user_id (and matches expected_type if provided)."""
    cur.execute(
        """
        SELECT category_id, user_id, category_name, type, icon_class, color_code
        FROM categories
        WHERE category_id = %s AND user_id = %s
        """,
        (category_id, user_id),
    )
    row = cur.fetchone()
    if not row:
        return None
    if expected_type and row["type"] != expected_type:
        return None
    return dict(row)


def get_recent_transactions(cur, user_id, limit=250):
    """Return recent transactions for calendar, charts, and ledger display."""
    cur.execute(
        """
        SELECT
            t.transaction_id,
            t.user_id,
            t.wallet_id,
            t.category_id,
            t.transaction_name,
            t.type,
            t.amount,
            t.notes,
            t.transaction_date,
            c.category_name,
            c.icon_class,
            c.color_code,
            w.wallet_name
        FROM transactions t
        LEFT JOIN categories c
            ON t.category_id = c.category_id AND c.user_id = t.user_id
        LEFT JOIN wallets w
            ON t.wallet_id = w.wallet_id AND w.user_id = t.user_id
        WHERE t.user_id = %s
        ORDER BY t.transaction_date DESC, t.transaction_id DESC
        LIMIT %s
        """,
        (user_id, limit),
    )
    return [dict(row) for row in cur.fetchall()]


def serialize_transactions_for_js(transactions):
    """Convert database rows (Decimal, date) into clean JSON-safe dicts for Jinja `tojson`."""
    items = []
    for t in transactions:
        tx_date = t["transaction_date"]
        date_str = tx_date.strftime("%Y-%m-%d") if hasattr(tx_date, "strftime") else str(tx_date)
        items.append(
            {
                "id": t["transaction_id"],
                "name": t["transaction_name"],
                "type": t["type"],
                "category": t.get("category_name") or "Uncategorized",
                "category_id": t.get("category_id"),
                "wallet_id": t.get("wallet_id"),
                "wallet": t.get("wallet_name") or "Wallet",
                "icon": t.get("icon_class") or "fas fa-wallet",
                "color": t.get("color_code") or "#59239C",
                "amount": float(t["amount"]),
                "amount_str": str(t["amount"]),
                "date": date_str,
                "notes": t.get("notes") or "",
            }
        )
    return items


def get_cashflow_totals(cur, user_id):
    """Compute lifetime Income and Expense totals directly in SQL."""
    cur.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN type = 'Income' THEN amount ELSE 0 END), 0) AS total_income,
            COALESCE(SUM(CASE WHEN type = 'Expense' THEN amount ELSE 0 END), 0) AS total_expense
        FROM transactions
        WHERE user_id = %s
        """,
        (user_id,),
    )
    row = cur.fetchone()
    return row["total_income"], row["total_expense"]


def get_yearly_expense_series(cur, user_id, year):
    """Return 12-month Expense totals for a given year via SQL GROUP BY."""
    cur.execute(
        """
        SELECT
            EXTRACT(MONTH FROM transaction_date)::INT AS month_num,
            COALESCE(SUM(amount), 0) AS total
        FROM transactions
        WHERE user_id = %s
          AND type = 'Expense'
          AND EXTRACT(YEAR FROM transaction_date)::INT = %s
        GROUP BY month_num
        """,
        (user_id, year),
    )
    series = [0.0] * 12
    for row in cur.fetchall():
        idx = int(row["month_num"]) - 1
        if 0 <= idx < 12:
            series[idx] = float(row["total"])
    return series


def get_current_month_daily_expenses(cur, user_id, year, month):
    """Return daily Expense totals for a given month via SQL GROUP BY."""
    cur.execute(
        """
        SELECT
            EXTRACT(DAY FROM transaction_date)::INT AS day_num,
            COALESCE(SUM(amount), 0) AS total
        FROM transactions
        WHERE user_id = %s
          AND type = 'Expense'
          AND EXTRACT(YEAR FROM transaction_date)::INT = %s
          AND EXTRACT(MONTH FROM transaction_date)::INT = %s
        GROUP BY day_num
        """,
        (user_id, year, month),
    )
    return {int(row["day_num"]): float(row["total"]) for row in cur.fetchall()}


def get_user_transfers(cur, user_id, limit=30):
    """Fetch recent inter-wallet transfers for user_id."""
    cur.execute(
        """
        SELECT
            tr.transfer_id,
            tr.from_wallet_id,
            tr.to_wallet_id,
            tr.amount,
            tr.note,
            tr.transfer_date,
            fw.wallet_name AS from_wallet_name,
            tw.wallet_name AS to_wallet_name
        FROM transfers tr
        JOIN wallets fw ON fw.wallet_id = tr.from_wallet_id AND fw.user_id = tr.user_id
        JOIN wallets tw ON tw.wallet_id = tr.to_wallet_id AND tw.user_id = tr.user_id
        WHERE tr.user_id = %s
        ORDER BY tr.transfer_date DESC, tr.transfer_id DESC
        LIMIT %s
        """,
        (user_id, limit),
    )
    return [dict(row) for row in cur.fetchall()]


def get_budgets_with_progress(cur, user_id, month_str):
    """
    Return all budgets for YYYY-MM along with actual Expense spending
    for that month computed on the server with Decimal.
    """
    year_int, month_int = (int(part) for part in month_str.split("-"))

    # Total expenses across all categories in this month
    cur.execute(
        """
        SELECT
            category_id,
            COALESCE(SUM(amount), 0) AS spent
        FROM transactions
        WHERE user_id = %s
          AND type = 'Expense'
          AND EXTRACT(YEAR FROM transaction_date)::INT = %s
          AND EXTRACT(MONTH FROM transaction_date)::INT = %s
        GROUP BY category_id
        """,
        (user_id, year_int, month_int),
    )
    spent_by_cat = {}
    total_month_spent = Decimal("0.00")
    for row in cur.fetchall():
        amt = Decimal(str(row["spent"]))
        spent_by_cat[row["category_id"]] = amt
        total_month_spent += amt

    cur.execute(
        """
        SELECT
            b.budget_id,
            b.user_id,
            b.category_id,
            b.month,
            b.limit_amount,
            c.category_name,
            c.icon_class,
            c.color_code
        FROM budgets b
        LEFT JOIN categories c
            ON b.category_id = c.category_id AND c.user_id = b.user_id
        WHERE b.user_id = %s AND b.month = %s
        ORDER BY (b.category_id IS NOT NULL) ASC, c.category_name ASC
        """,
        (user_id, month_str),
    )

    items = []
    for row in cur.fetchall():
        b = dict(row)
        limit_amt = Decimal(str(b["limit_amount"]))
        if b["category_id"] is None:
            spent_amt = total_month_spent
            b["label"] = "Overall Monthly Budget"
            b["icon_class"] = "fas fa-piggy-bank"
            b["color_code"] = "#59239C"
        else:
            spent_amt = spent_by_cat.get(b["category_id"], Decimal("0.00"))
            b["label"] = b["category_name"] or "Category"

        remaining = limit_amt - spent_amt
        pct = int(min((spent_amt / limit_amt) * 100, Decimal("100"))) if limit_amt > 0 else 0
        raw_pct = int((spent_amt / limit_amt) * 100) if limit_amt > 0 else 0

        b["spent_amount"] = spent_amt
        b["remaining_amount"] = remaining
        b["progress_pct"] = pct
        b["raw_pct"] = raw_pct
        b["is_over"] = spent_amt > limit_amt
        items.append(b)

    return items, total_month_spent
