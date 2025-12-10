from flask import Flask, render_template, request, redirect, url_for, session, flash
import psycopg2
import psycopg2.extras
from datetime import datetime # Import datetime untuk fitur Budget

app = Flask(__name__)
app.secret_key = 'kunci_rahasia_anda' 

# --- KONFIGURASI DATABASE ---
DB_HOST = "localhost"
DB_NAME = "finance_db"
DB_USER = "postgres"
DB_PASS = "msibravo"   # Password sesuai konfigurasi Anda
DB_PORT = "5433"       # Port sesuai konfigurasi Anda

def get_db_connection():
    conn = psycopg2.connect(
        host=DB_HOST, 
        database=DB_NAME, 
        user=DB_USER, 
        password=DB_PASS, 
        port=DB_PORT 
    )
    return conn

# --- ROUTES ---

@app.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        cur.execute('SELECT * FROM users WHERE username = %s AND password = %s', (username, password))
        account = cur.fetchone()
        cur.close()
        conn.close()
        
        if account:
            session['user_id'] = account['user_id']
            session['username'] = account['username']
            return redirect(url_for('dashboard'))
        else:
            flash('Incorrect username or password!')
            
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        if password != confirm_password:
            flash('Passwords do not match!')
            return render_template('register.html')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute('INSERT INTO users (username, email, password) VALUES (%s, %s, %s)', 
                        (username, email, password))
            conn.commit()
            flash('Registration successful! Please login.')
            return redirect(url_for('login'))
        except Exception as e:
            flash('Username or Email already exists.')
        finally:
            cur.close()
            conn.close()

    return render_template('register.html')

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'GET':
        session.pop('reset_username', None)
        return render_template('forgot_password.html', stage=1)

    current_stage = int(request.form.get('stage', 1))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    # TAHAP 1: VALIDASI USERNAME
    if current_stage == 1:
        username = request.form['username']
        cur.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        
        if user:
            session['reset_username'] = username
            cur.close()
            conn.close()
            return render_template('forgot_password.html', stage=2)
        else:
            flash("Username not found.")
            cur.close()
            conn.close()
            return render_template('forgot_password.html', stage=1)

    # TAHAP 2: VALIDASI EMAIL
    elif current_stage == 2:
        email = request.form['email']
        username = session.get('reset_username')
        
        cur.execute("SELECT * FROM users WHERE username = %s AND email = %s", (username, email))
        user = cur.fetchone()
        
        if user:
            cur.close()
            conn.close()
            return render_template('forgot_password.html', stage=3)
        else:
            flash("Email provided does not match our records for this username.")
            cur.close()
            conn.close()
            return render_template('forgot_password.html', stage=2)

    # TAHAP 3: UPDATE PASSWORD
    elif current_stage == 3:
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']
        username = session.get('reset_username')
        
        if new_password != confirm_password:
            flash("Passwords do not match!")
            cur.close()
            conn.close()
            return render_template('forgot_password.html', stage=3)
        
        cur.execute("UPDATE users SET password = %s WHERE username = %s", (new_password, username))
        conn.commit()
        session.pop('reset_username', None)
        cur.close()
        conn.close()
        
        flash("Password has been reset successfully. Please login.")
        return redirect(url_for('login'))

    return render_template('forgot_password.html', stage=1)

# --- NEW ROUTE: CATEGORIES ---
@app.route('/categories', methods=['GET', 'POST'])
def categories():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    # Menambah Kategori Baru
    if request.method == 'POST':
        name = request.form['category_name']
        c_type = request.form['type']
        icon = request.form['icon_class']
        
        cur.execute("""
            INSERT INTO categories (category_name, type, icon_class, username_ref)
            VALUES (%s, %s, %s, %s)
        """, (name, c_type, icon, session['username']))
        conn.commit()
        flash('Category added successfully!')
        return redirect(url_for('categories'))

    # Menampilkan Daftar Kategori User Ini
    cur.execute("SELECT * FROM categories WHERE username_ref = %s ORDER BY type, category_name", (session['username'],))
    user_categories = cur.fetchall()
    
    cur.close()
    conn.close()
    return render_template('categories.html', categories=user_categories)

# --- NEW ROUTE: BUDGETS ---
@app.route('/budgets', methods=['GET', 'POST'])
def budgets():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    if request.method == 'POST':
        # PERBAIKAN DI SINI: Gunakan .get() bukan [] agar tidak crash jika kosong
        category_id = request.form.get('category_id')
        amount = request.form['amount_limit']
        period = datetime.now().strftime('%m-%Y')
        
        # VALIDASI: Cek apakah user benar-benar memilih kategori
        if not category_id:
            flash('Error: You must create and select an Expense category first!')
            cur.close()
            conn.close()
            return redirect(url_for('budgets'))
        
        # Jika lolos validasi, baru simpan ke database
        cur.execute("""
            INSERT INTO budgets (category_id, amount_limit, period_month, username_ref)
            VALUES (%s, %s, %s, %s)
        """, (category_id, amount, period, session['username']))
        conn.commit()
        flash('Budget set successfully!')
        cur.close()
        conn.close()
        return redirect(url_for('budgets'))

    # --- Bagian GET (Menampilkan Halaman) ---

    # Ambil Kategori (Hanya tipe Expense) untuk dropdown
    cur.execute("SELECT * FROM categories WHERE username_ref = %s AND type = 'Expense'", (session['username'],))
    expense_categories = cur.fetchall()

    # Ambil Data Budget User
    cur.execute("""
        SELECT b.*, c.category_name, c.icon_class 
        FROM budgets b
        JOIN categories c ON b.category_id = c.category_id
        WHERE b.username_ref = %s
    """, (session['username'],))
    user_budgets = cur.fetchall()
    
    cur.close()
    conn.close()
    return render_template('budgets.html', budgets=user_budgets, categories=expense_categories)

# --- UPDATE ROUTE: ADD TRANSACTION ---
@app.route('/add_transaction', methods=['GET', 'POST'])
def add_transaction():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    if request.method == 'POST':
        name = request.form['name']
        category_id = request.form['category_id'] # Ambil ID dari dropdown
        
        # Validasi jika user tidak memilih kategori (walaupun required di HTML)
        if not category_id: category_id = None 
        
        # Otomatis tentukan Type (Income/Expense) berdasarkan kategori yang dipilih
        t_type = "Expense" # Default
        if category_id:
            cur.execute("SELECT type FROM categories WHERE category_id = %s", (category_id,))
            res = cur.fetchone()
            if res: t_type = res['type']

        amount = request.form['amount']
        notes = request.form['notes']
        
        cur.execute("""
            INSERT INTO transactions (user_id, transaction_name, type, amount, notes, category_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (session['user_id'], name, t_type, amount, notes, category_id))
        conn.commit()
        cur.close()
        conn.close()
        return redirect(url_for('dashboard'))

    # Ambil semua kategori user untuk dropdown
    cur.execute("SELECT * FROM categories WHERE username_ref = %s ORDER BY type, category_name", (session['username'],))
    categories = cur.fetchall()
    
    cur.close()
    conn.close()
    return render_template('add_transaction.html', categories=categories)

# --- UPDATE ROUTE: DASHBOARD ---
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    
    # Update Query: LEFT JOIN dengan categories untuk mengambil nama kategori & ikon
    cur.execute("""
        SELECT t.*, c.category_name, c.icon_class
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.category_id
        WHERE t.user_id = %s 
        ORDER BY t.transaction_date DESC
    """, (session['user_id'],))
    transactions = cur.fetchall()
    
    # Hitung Saldo
    cur.execute("SELECT SUM(amount) FROM transactions WHERE user_id = %s AND type = 'Income'", (session['user_id'],))
    total_income = cur.fetchone()[0] or 0
    
    cur.execute("SELECT SUM(amount) FROM transactions WHERE user_id = %s AND type = 'Expense'", (session['user_id'],))
    total_expense = cur.fetchone()[0] or 0
    
    balance = total_income - total_expense
    
    cur.close()
    conn.close()
    
    return render_template('dashboard.html', transactions=transactions, balance=balance, username=session['username'])

@app.route('/delete_transaction/<int:transaction_id>', methods=['POST'])
def delete_transaction(transaction_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute('DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s', 
                (transaction_id, session['user_id']))
    conn.commit()
    cur.close()
    conn.close()
    
    flash('Transaction deleted successfully.')
    return redirect(url_for('dashboard'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)