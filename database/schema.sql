-- ============================================================================
-- myDuit Database Schema for Supabase (PostgreSQL)
-- Run this entire script in the Supabase SQL Editor.
-- Safe to re-run (uses IF NOT EXISTS).
-- ============================================================================

-- 1. USERS
CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name VARCHAR(100),
    profile_pic VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. WALLETS
CREATE TABLE IF NOT EXISTS wallets (
    wallet_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    wallet_name VARCHAR(60) NOT NULL,
    wallet_type VARCHAR(20) NOT NULL CHECK (wallet_type IN ('Bank', 'E-Wallet', 'Cash')),
    initial_balance NUMERIC(15, 2) NOT NULL DEFAULT 0 CHECK (initial_balance >= 0),
    archived_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (wallet_id, user_id)
);

-- 3. CATEGORIES
CREATE TABLE IF NOT EXISTS categories (
    category_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    category_name VARCHAR(60) NOT NULL,
    type VARCHAR(10) NOT NULL CHECK (type IN ('Income', 'Expense')),
    icon_class VARCHAR(60) NOT NULL DEFAULT 'fas fa-wallet',
    color_code VARCHAR(7) NOT NULL DEFAULT '#59239C' CHECK (color_code ~ '^#[0-9A-Fa-f]{6}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, type, category_name),
    UNIQUE (category_id, user_id)
);

-- 4. TRANSACTIONS (Income & Expense only; transfers live in their own table)
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    wallet_id INT NOT NULL,
    category_id INT NOT NULL,
    transaction_name VARCHAR(100) NOT NULL,
    type VARCHAR(10) NOT NULL CHECK (type IN ('Income', 'Expense')),
    amount NUMERIC(15, 2) NOT NULL CHECK (amount > 0),
    notes TEXT NOT NULL DEFAULT '',
    transaction_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (wallet_id, user_id) REFERENCES wallets(wallet_id, user_id) ON DELETE RESTRICT,
    FOREIGN KEY (category_id, user_id) REFERENCES categories(category_id, user_id) ON DELETE RESTRICT
);

-- 5. TRANSFERS (Moving money between two wallets of the same user)
CREATE TABLE IF NOT EXISTS transfers (
    transfer_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    from_wallet_id INT NOT NULL,
    to_wallet_id INT NOT NULL,
    amount NUMERIC(15, 2) NOT NULL CHECK (amount > 0),
    note TEXT NOT NULL DEFAULT '',
    transfer_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (from_wallet_id <> to_wallet_id),
    FOREIGN KEY (from_wallet_id, user_id) REFERENCES wallets(wallet_id, user_id) ON DELETE RESTRICT,
    FOREIGN KEY (to_wallet_id, user_id) REFERENCES wallets(wallet_id, user_id) ON DELETE RESTRICT
);

-- 6. BUDGETS (Monthly overall budget when category_id IS NULL, or per-category budget)
CREATE TABLE IF NOT EXISTS budgets (
    budget_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    category_id INT NULL,
    month VARCHAR(7) NOT NULL CHECK (month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    limit_amount NUMERIC(15, 2) NOT NULL CHECK (limit_amount > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (category_id, user_id) REFERENCES categories(category_id, user_id) ON DELETE RESTRICT
);

-- Partial unique indexes so a user has at most one overall budget and one per-category budget per month
CREATE UNIQUE INDEX IF NOT EXISTS uq_budgets_overall_month
    ON budgets (user_id, month)
    WHERE category_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_budgets_category_month
    ON budgets (user_id, category_id, month)
    WHERE category_id IS NOT NULL;

-- Performance indexes
CREATE INDEX IF NOT EXISTS idx_wallets_user ON wallets (user_id);
CREATE INDEX IF NOT EXISTS idx_categories_user_type ON categories (user_id, type);
CREATE INDEX IF NOT EXISTS idx_transactions_user_date ON transactions (user_id, transaction_date DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_wallet ON transactions (wallet_id);
CREATE INDEX IF NOT EXISTS idx_transfers_user_date ON transfers (user_id, transfer_date DESC);
CREATE INDEX IF NOT EXISTS idx_budgets_user_month ON budgets (user_id, month);

-- Lock down Supabase's public PostgREST Data API (anon/authenticated roles)
-- while our Flask backend connects securely using DATABASE_URL (postgres role).
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE wallets ENABLE ROW LEVEL SECURITY;
ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE transfers ENABLE ROW LEVEL SECURITY;
ALTER TABLE budgets ENABLE ROW LEVEL SECURITY;
