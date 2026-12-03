-- ============================================================================
-- Optional Default Categories Seed Reference
-- Note: New users automatically receive these default categories upon registration
-- inside app.py / helpers.py. You can also run this block manually if you want
-- to seed an existing user by replacing :target_user_id with their user_id.
-- ============================================================================

-- Example for user_id = 1 (change 1 to your user_id if running manually):
INSERT INTO categories (user_id, category_name, type, icon_class, color_code)
VALUES
    (1, 'Food & Drink',   'Expense', 'fas fa-utensils',       '#59239C'),
    (1, 'Transport',      'Expense', 'fas fa-bus',            '#2575FC'),
    (1, 'Shopping',       'Expense', 'fas fa-shopping-bag',   '#E11D48'),
    (1, 'Bills & Kos',    'Expense', 'fas fa-home',           '#F59E0B'),
    (1, 'Entertainment',  'Expense', 'fas fa-gamepad',        '#8B5CF6'),
    (1, 'Health',         'Expense', 'fas fa-heartbeat',      '#10B981'),
    (1, 'Allowance',      'Income',  'fas fa-wallet',         '#05CD99'),
    (1, 'Salary',         'Income',  'fas fa-briefcase',      '#0EA5E9'),
    (1, 'Side Project',   'Income',  'fas fa-laptop-code',    '#7E3FCE')
ON CONFLICT (user_id, type, category_name) DO NOTHING;
