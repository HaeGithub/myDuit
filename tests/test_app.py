"""Unit and optional Supabase/PostgreSQL integration tests for myDuit."""

from datetime import date
from decimal import Decimal
import io
import os
import re
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from flask import render_template
from PIL import Image
from werkzeug.datastructures import FileStorage
from werkzeug.security import generate_password_hash

from app import create_app
from db import get_db
from helpers import (
    ALLOWED_CATEGORY_ICONS,
    format_rupiah,
    parse_date_input,
    parse_money,
    parse_month_input,
    save_profile_image,
)


def make_test_png_bytes():
    """Create a valid 4x4 PNG image in memory."""
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(89, 35, 156)).save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


def extract_csrf_token(html_bytes):
    """Extract hidden csrf_token value from rendered HTML."""
    text = html_bytes.decode("utf-8", errors="ignore")
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', text)
    if match:
        return match.group(1)
    meta_match = re.search(r'name="csrf-token"[^>]*content="([^"]+)"', text)
    return meta_match.group(1) if meta_match else ""


class UnitAndSecurityTests(unittest.TestCase):
    """Fast tests for helpers, templates, CSRF, and HTTP security headers."""

    def setUp(self):
        self.temp_upload_dir = tempfile.mkdtemp(prefix="myduit_uploads_")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "unit-test-secret-key-at-least-32-bytes-long",
                "DATABASE_URL": "postgresql://invalid:invalid@127.0.0.1:59999/none",
                "UPLOAD_FOLDER": self.temp_upload_dir,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.temp_upload_dir, ignore_errors=True)

    def test_parse_money_valid_and_invalid(self):
        self.assertEqual(parse_money("50000"), (Decimal("50000.00"), None))
        self.assertEqual(parse_money("1000.50"), (Decimal("1000.50"), None))
        self.assertEqual(parse_money("0", allow_zero=True), (Decimal("0.00"), None))

        for bad in ("", "0", "-100", "1e3", "10.123", "10,000", "abc", "NaN", "Infinity"):
            val, err = parse_money(bad)
            self.assertIsNone(val, f"Expected '{bad}' to be rejected")
            self.assertIsNotNone(err)

    def test_format_rupiah(self):
        self.assertEqual(format_rupiah(Decimal("150000.00")), "Rp150.000")
        self.assertEqual(format_rupiah(Decimal("1500.50")), "Rp1.500,50")
        self.assertEqual(format_rupiah(Decimal("-25000")), "-Rp25.000")

    def test_parse_date_and_month(self):
        parsed, err = parse_date_input("2026-12-03")
        self.assertEqual(parsed, date(2026, 12, 3))
        self.assertIsNone(err)

        bad_date, err2 = parse_date_input("2026-99-99")
        self.assertIsNone(bad_date)
        self.assertIsNotNone(err2)

        self.assertEqual(parse_month_input("2026-05"), "2026-05")
        self.assertRegex(parse_month_input("invalid"), r"^\d{4}-\d{2}$")

    def test_image_upload_magic_bytes_validation(self):
        # Fake PNG containing plain text must be rejected
        fake_file = FileStorage(
            stream=io.BytesIO(b"not really an image"),
            filename="evil.png",
            content_type="image/png",
        )
        path, err = save_profile_image(fake_file, self.temp_upload_dir)
        self.assertIsNone(path)
        self.assertIsNotNone(err)

        # Real PNG must succeed and produce randomized filename
        real_file = FileStorage(
            stream=io.BytesIO(make_test_png_bytes()),
            filename="avatar.png",
            content_type="image/png",
        )
        saved_rel, err2 = save_profile_image(real_file, self.temp_upload_dir)
        self.assertIsNone(err2)
        self.assertTrue(saved_rel.startswith("uploads/"))
        self.assertTrue(saved_rel.endswith(".png"))
        self.assertNotIn("avatar", saved_rel)

    def test_anonymous_routes_redirect_to_login(self):
        for route in ("/dashboard", "/wallet", "/categories", "/budgets", "/reports", "/profile"):
            res = self.client.get(route)
            self.assertEqual(res.status_code, 302, f"{route} should redirect")
            self.assertIn("/login", res.headers["Location"])

        api_res = self.client.post("/api/add_category_ajax", json={"category_name": "Food"})
        self.assertEqual(api_res.status_code, 400)  # Blocked by CSRF first when missing token

    def test_csrf_protection_rejects_post_without_token(self):
        res = self.client.post("/login", data={"username": "demo", "password": "password123"})
        self.assertEqual(res.status_code, 302)  # Redirected by CSRFError handler

    def test_create_app_requires_secret_key(self):
        old_secret = os.environ.pop("SECRET_KEY", None)
        try:
            with self.assertRaises(RuntimeError):
                create_app({"TESTING": True})
        finally:
            if old_secret is not None:
                os.environ["SECRET_KEY"] = old_secret

    def test_security_headers_and_login_page(self):
        res = self.client.get("/login")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", res.headers)

        forgot = self.client.get("/forgot_password")
        self.assertEqual(forgot.status_code, 200)
        forgot_post = self.client.post("/forgot_password", data={"stage": "3"})
        self.assertEqual(forgot_post.status_code, 405)

        css_res = self.client.get("/static/style.css")
        self.assertEqual(css_res.status_code, 200)
        css_res.close()
        js_res = self.client.get("/static/app.js")
        self.assertEqual(js_res.status_code, 200)
        js_res.close()

    def test_all_templates_render_without_syntax_or_context_errors(self):
        sample_user = {
            "user_id": 1,
            "username": "haekal",
            "email": "haekal@example.com",
            "full_name": "Haekal",
            "profile_pic": None,
        }
        sample_wallets = [
            {
                "wallet_id": 1,
                "wallet_name": "BCA",
                "wallet_type": "Bank",
                "current_balance": Decimal("500000.00"),
                "icon_file": "bca-icon.png",
            }
        ]
        sample_categories = [
            {
                "category_id": 1,
                "category_name": "Food & Drink",
                "type": "Expense",
                "icon_class": ALLOWED_CATEGORY_ICONS[0],
                "color_code": "#59239C",
                "tx_count": 1,
            }
        ]
        sample_tx_json = [
            {
                "id": 1,
                "name": 'Lunch "Warteg" <test>',
                "type": "Expense",
                "category": "Food & Drink",
                "category_id": 1,
                "wallet_id": 1,
                "wallet": "BCA",
                "icon": "fas fa-utensils",
                "color": "#59239C",
                "amount": 25000.0,
                "amount_str": "25000.00",
                "date": "2026-12-03",
                "notes": "Ice tea",
            }
        ]
        sample_budgets = [
            {
                "budget_id": 1,
                "label": "Overall Monthly Budget",
                "icon_class": "fas fa-piggy-bank",
                "color_code": "#59239C",
                "limit_amount": Decimal("1000000.00"),
                "spent_amount": Decimal("250000.00"),
                "remaining_amount": Decimal("750000.00"),
                "progress_pct": 25,
                "raw_pct": 25,
                "is_over": False,
            }
        ]

        with self.app.test_request_context("/dashboard"):
            dash_html = render_template(
                "dashboard.html",
                user=sample_user,
                username="haekal",
                wallets=sample_wallets,
                categories=sample_categories,
                transactions=[],
                transactions_json=sample_tx_json,
                balance=Decimal("500000.00"),
                total_income=Decimal("1000000.00"),
                total_expense=Decimal("500000.00"),
                yearly_expenses=[0.0] * 12,
                monthly_daily_expenses={3: 25000.0},
                budgets=sample_budgets,
                total_month_spent=Decimal("250000.00"),
                active_page="dashboard",
                current_endpoint="dashboard",
            )
            self.assertIn("Financial Overview", dash_html)
            self.assertNotIn("user-scalable=no", dash_html)

            wallet_html = render_template(
                "wallet.html",
                user=sample_user,
                username="haekal",
                wallets=sample_wallets,
                categories=sample_categories,
                transactions=[],
                transactions_json=sample_tx_json,
                transfers=[],
                balance=Decimal("500000.00"),
                total_income=Decimal("0"),
                total_expense=Decimal("0"),
                active_page="wallet",
                current_endpoint="wallet",
            )
            self.assertIn("Transfer Between Wallets", wallet_html)

            cat_html = render_template(
                "categories.html",
                user=sample_user,
                username="haekal",
                categories=sample_categories,
                wallets=sample_wallets,
                transactions=[],
                transactions_json=[],
                active_page="categories",
                current_endpoint="categories",
            )
            self.assertIn("Expense Categories", cat_html)

            budget_html = render_template(
                "budgets.html",
                user=sample_user,
                username="haekal",
                selected_month="2026-12",
                budgets=sample_budgets,
                total_month_spent=Decimal("250000.00"),
                expense_categories=sample_categories,
                categories=sample_categories,
                wallets=sample_wallets,
                transactions=[],
                transactions_json=[],
                active_page="budgets",
                current_endpoint="budgets",
            )
            self.assertIn("Monthly Budgets", budget_html)

            report_html = render_template(
                "reports.html",
                user=sample_user,
                username="haekal",
                wallets=sample_wallets,
                categories=sample_categories,
                transactions=[],
                transactions_json=sample_tx_json,
                balance=Decimal("500000.00"),
                total_income=Decimal("0"),
                total_expense=Decimal("0"),
                active_page="reports",
                current_endpoint="reports",
            )
            self.assertIn("Analytics Report", report_html)

            profile_html = render_template(
                "profile.html",
                user=sample_user,
                username="haekal",
                static_avatars=["poto-1.png"],
                wallets=sample_wallets,
                categories=sample_categories,
                transactions=[],
                transactions_json=[],
                active_page="profile",
                current_endpoint="profile",
            )
            # Ensure #fileInput is placed inside #profileForm
            form_start = profile_html.index('id="profileForm"')
            form_end = profile_html.index("</form>", form_start)
            self.assertIn('id="fileInput"', profile_html[form_start:form_end])

            # Ensure Supabase Storage HTTPS avatar URLs render cleanly without /static/ prefix
            cloud_user = dict(sample_user, profile_pic="https://demo.supabase.co/storage/v1/object/public/avatars/pic.png")
            cloud_profile_html = render_template(
                "profile.html",
                user=cloud_user,
                username="haekal",
                static_avatars=["poto-1.png"],
                wallets=sample_wallets,
                categories=sample_categories,
                transactions=[],
                transactions_json=[],
                active_page="profile",
                current_endpoint="profile",
            )
            self.assertIn('src="https://demo.supabase.co/storage/v1/object/public/avatars/pic.png"', cloud_profile_html)

    def test_vercel_readonly_and_supabase_storage_uploads(self):
        # 1. App factory works under VERCEL=1 without creating upload folders
        with patch.dict(os.environ, {"VERCEL": "1", "SECRET_KEY": "vercel-test-secret-key-at-least-32-bytes"}):
            vercel_app = create_app({"TESTING": True})
            self.assertIsNotNone(vercel_app)

            # Without Supabase Storage keys, custom upload fails cleanly instead of touching disk
            img_file = FileStorage(stream=io.BytesIO(make_test_png_bytes()), filename="a.png", content_type="image/png")
            stored, err = save_profile_image(img_file, os.path.join(self.temp_upload_dir, "never_created"))
            self.assertIsNone(stored)
            self.assertIn("Supabase Storage", err)
            self.assertFalse(os.path.exists(os.path.join(self.temp_upload_dir, "never_created")))

        # 2. With Supabase Storage keys configured, uploads via HTTPS and returns public URL
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with (
            patch.dict(
                os.environ,
                {
                    "VERCEL": "1",
                    "SUPABASE_URL": "https://myproj.supabase.co",
                    "SUPABASE_SERVICE_ROLE_KEY": "test-service-key",
                    "SUPABASE_AVATAR_BUCKET": "avatars",
                },
            ),
            patch("helpers.urllib.request.urlopen", return_value=mock_resp) as mocked_open,
        ):
            img_file2 = FileStorage(stream=io.BytesIO(make_test_png_bytes()), filename="b.png", content_type="image/png")
            stored_url, err2 = save_profile_image(img_file2, self.temp_upload_dir)
            self.assertIsNone(err2)
            self.assertTrue(stored_url.startswith("https://myproj.supabase.co/storage/v1/object/public/avatars/"))
            self.assertTrue(stored_url.endswith(".png"))
            self.assertTrue(mocked_open.called)

    def test_root_app_entrypoint_exports_on_vercel(self):
        import importlib
        import app as app_module

        with patch.dict(os.environ, {"VERCEL": "1", "SECRET_KEY": "vercel-entrypoint-secret-at-least-32-bytes"}):
            reloaded = importlib.reload(app_module)
            self.assertIsNotNone(reloaded.app)
            self.assertEqual(reloaded.app.name, "app")
            self.assertTrue(os.path.isdir(reloaded.app.static_folder))
            self.assertTrue(os.path.isdir(reloaded.app.template_folder))

        # Restore clean module state after reload test
        importlib.reload(app_module)


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"),
    "Set TEST_DATABASE_URL to run full PostgreSQL/Supabase integration tests.",
)
class DatabaseIntegrationTests(unittest.TestCase):
    """End-to-end integration tests against a dedicated test PostgreSQL/Supabase DB."""

    @classmethod
    def setUpClass(cls):
        cls.db_url = os.getenv("TEST_DATABASE_URL")
        schema_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "database",
            "schema.sql",
        )
        with open(schema_path, "r", encoding="utf-8") as f:
            schema_sql = f.read()
        with get_db(cls.db_url) as cur:
            cur.execute(schema_sql)

    def setUp(self):
        self.temp_upload_dir = tempfile.mkdtemp(prefix="myduit_int_uploads_")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "integration-test-secret-key-at-least-32-bytes",
                "DATABASE_URL": self.db_url,
                "UPLOAD_FOLDER": self.temp_upload_dir,
            }
        )
        with get_db(self.db_url) as cur:
            cur.execute(
                "TRUNCATE TABLE budgets, transfers, transactions, categories, wallets, users RESTART IDENTITY CASCADE"
            )

    def tearDown(self):
        shutil.rmtree(self.temp_upload_dir, ignore_errors=True)

    def _register_and_login(self, client, username, email, password="password123"):
        reg_page = client.get("/register")
        csrf = extract_csrf_token(reg_page.data)
        res = client.post(
            "/register",
            data={
                "csrf_token": csrf,
                "username": username,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)

        login_page = client.get("/login")
        csrf2 = extract_csrf_token(login_page.data)
        res2 = client.post(
            "/login",
            data={"csrf_token": csrf2, "username": username, "password": password},
            follow_redirects=True,
        )
        self.assertEqual(res2.status_code, 200)
        self.assertIn(b"Financial Overview", res2.data)
        return extract_csrf_token(res2.data)

    def test_end_to_end_isolation_transfers_budgets_and_uploads(self):
        client_a = self.app.test_client()
        client_b = self.app.test_client()

        csrf_a = self._register_and_login(client_a, "alice_1", "alice@example.com")
        csrf_b = self._register_and_login(client_b, "bob_1", "bob@example.com")

        # Alice adds two wallets (BCA 100000, GoPay 50000)
        client_a.post(
            "/wallet",
            data={"csrf_token": csrf_a, "wallet_name": "BCA", "wallet_type": "Bank", "initial_balance": "100000"},
            follow_redirects=True,
        )
        client_a.post(
            "/wallet",
            data={"csrf_token": csrf_a, "wallet_name": "GoPay", "wallet_type": "E-Wallet", "initial_balance": "50000"},
            follow_redirects=True,
        )

        # Fetch Alice's wallet & category IDs from DB
        with get_db(self.db_url) as cur:
            cur.execute("SELECT wallet_id FROM wallets WHERE wallet_name = 'BCA'")
            bca_id = cur.fetchone()["wallet_id"]
            cur.execute("SELECT wallet_id FROM wallets WHERE wallet_name = 'GoPay'")
            gopay_id = cur.fetchone()["wallet_id"]
            cur.execute("SELECT category_id FROM categories WHERE category_name = 'Food & Drink' LIMIT 1")
            food_cat_id = cur.fetchone()["category_id"]

        # Bob tries to insert a transaction into Alice's wallet & category (IDOR check)
        bob_attack = client_b.post(
            "/add_transaction",
            data={
                "csrf_token": csrf_b,
                "name": "Hack",
                "type": "Expense",
                "amount": "90000",
                "wallet_id": str(bca_id),
                "category_id": str(food_cat_id),
                "transaction_date": "2026-12-03",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Selected wallet was not found", bob_attack.data)

        # Alice transfers 25000 from BCA -> GoPay
        client_a.post(
            "/transfer",
            data={
                "csrf_token": csrf_a,
                "from_wallet_id": str(bca_id),
                "to_wallet_id": str(gopay_id),
                "amount": "25000",
                "transfer_date": "2026-12-03",
                "note": "Top up",
            },
            follow_redirects=True,
        )

        # Alice sets a budget and logs a 30000 expense
        client_a.post(
            "/budgets",
            data={"csrf_token": csrf_a, "month": "2026-12", "category_id": "", "limit_amount": "100000"},
            follow_redirects=True,
        )
        client_a.post(
            "/add_transaction",
            data={
                "csrf_token": csrf_a,
                "name": "Nasi Padang",
                "type": "Expense",
                "amount": "30000",
                "wallet_id": str(gopay_id),
                "category_id": str(food_cat_id),
                "transaction_date": "2026-12-03",
                "notes": "Lunch",
            },
            follow_redirects=True,
        )

        # Guarded category delete must reject deleting Food & Drink while used
        del_cat_res = client_a.post(
            f"/delete_category/{food_cat_id}",
            data={"csrf_token": csrf_a},
            follow_redirects=True,
        )
        self.assertIn(b"Cannot delete this category", del_cat_res.data)

        # Verify all smoke routes return 200
        for route in ("/dashboard", "/wallet", "/categories", "/budgets?month=2026-12", "/reports", "/profile"):
            page = client_a.get(route)
            self.assertEqual(page.status_code, 200)

        # Verify legacy plaintext password auto-upgrade works on login
        with get_db(self.db_url) as cur:
            cur.execute("UPDATE users SET password_hash = 'legacy_plain' WHERE username = 'bob_1'")
        client_b.post("/logout", data={"csrf_token": csrf_b})
        login_res = client_b.post(
            "/login",
            data={"csrf_token": extract_csrf_token(client_b.get("/login").data), "username": "bob_1", "password": "legacy_plain"},
            follow_redirects=True,
        )
        self.assertIn(b"Financial Overview", login_res.data)
        with get_db(self.db_url) as cur:
            cur.execute("SELECT password_hash FROM users WHERE username = 'bob_1'")
            upgraded_hash = cur.fetchone()["password_hash"]
            self.assertTrue(upgraded_hash.startswith(("scrypt:", "pbkdf2:")))


if __name__ == "__main__":
    unittest.main()
