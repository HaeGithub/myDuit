from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import psycopg2
import psycopg2.extras
from datetime import datetime
import json
import os
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'kunci_rahasia_anda' 

# --- KONFIGURASI FILE UPLOAD ---
# Gunakan path absolut untuk keamanan dan konsistensi
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Pastikan folder ada
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- KONFIGURASI DATABASE ---
DB_HOST = "localhost"
DB_NAME = "finance_db"
DB_USER = "postgres"
DB_PASS = "msibravo"   
DB_PORT = "5433"       

def get_db_connection():
    try:
        conn = psycopg2.connect(
            host=DB_HOST, 
            database=DB_NAME, 
            user=DB_USER, 
            password=DB_PASS, 
            port=DB_PORT 
        )
        return conn
    except Exception as e:
        print(f"Database connection error: {e}")
        return None

# --- HELPER: GET USER DATA UNTUK SIDEBAR ---
def get_current_user():
    if 'user_id' not in session: return None
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    cur.execute("SELECT * FROM users WHERE user_id = %s", (session['user_id'],))
    user = cur.fetchone()
    cur.close()
    conn.close()
    return user

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# --- AUTH ROUTES ---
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
        if conn:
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
        
        conn = get_db_connection()
        if conn:
            cur = conn.cursor()
            try:
                # Cek apakah username sudah ada
                cur.execute('SELECT user_id FROM users WHERE username = %s', (username,))
                if cur.fetchone():
                    flash('Username already taken!')
                    return redirect(url_for('register'))
                
                # Insert user baru
                cur.execute("""
                    INSERT INTO users (username, password, email, full_name, profile_pic) 
                    VALUES (%s, %s, %s, %s, %s)
                """, (username, password, email, username, None)) # full_name default = username
                
                conn.commit()
                flash('Registration successful! Please login.')
                return redirect(url_for('login'))
                
            except Exception as e:
                conn.rollback()
                print(f"Error: {e}")
                flash('Registration failed. Please try again.')
            finally:
                cur.close()
                conn.close()
                
    return render_template('register.html')

# --- FORGOT PASSWORD (BARU) ---
@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
        
    stage = 1
    if request.method == 'POST':
        stage = int(request.form.get('stage', 1))
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        
        try:
            if stage == 1:
                # Stage 1: Verifikasi Username
                username = request.form['username']
                cur.execute("SELECT * FROM users WHERE username = %s", (username,))
                user = cur.fetchone()
                
                if user:
                    session['reset_user_id'] = user['user_id']
                    session['reset_username'] = user['username']
                    stage = 2 # Lanjut ke tahap verifikasi email
                else:
                    flash('Username not found.')
                    stage = 1
            
            elif stage == 2:
                # Stage 2: Verifikasi Email
                email = request.form['email']
                user_id = session.get('reset_user_id')
                
                if not user_id:
                    return redirect(url_for('forgot_password'))
                
                # Cek apakah email cocok dengan user_id yang disimpan di session
                cur.execute("SELECT * FROM users WHERE user_id = %s AND email = %s", (user_id, email))
                user = cur.fetchone()
                
                if user:
                    stage = 3 # Lanjut ke tahap reset password
                else:
                    flash('Email does not match our records.')
                    stage = 2
            
            elif stage == 3:
                # Stage 3: Buat Password Baru
                new_pass = request.form['new_password']
                confirm_pass = request.form['confirm_password']
                user_id = session.get('reset_user_id')
                
                if not user_id:
                    return redirect(url_for('forgot_password'))
                
                if new_pass == confirm_pass:
                    cur.execute("UPDATE users SET password = %s WHERE user_id = %s", (new_pass, user_id))
                    conn.commit()
                    
                    # Bersihkan session
                    session.pop('reset_user_id', None)
                    session.pop('reset_username', None)
                    
                    flash('Password reset successful! Please login.')
                    return redirect(url_for('login'))
                else:
                    flash('Passwords do not match.')
                    stage = 3
                    
        except Exception as e:
            print(f"Error in forgot password: {e}")
            flash('An error occurred.')
        finally:
            cur.close()
            conn.close()
            
    return render_template('forgot_password.html', stage=stage)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# --- DASHBOARD ---
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session: return redirect(url_for('login'))
    
    user = get_current_user() 
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    
    # 1. Ambil Transaksi
    cur.execute("""
        SELECT t.*, c.category_name, c.icon_class, c.color_code, w.wallet_name
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.category_id
        LEFT JOIN wallets w ON t.wallet_id = w.wallet_id
        WHERE t.user_id = %s 
        ORDER BY t.transaction_date DESC
    """, (session['user_id'],))
    transactions = cur.fetchall()
    
    # 2. Ambil Wallet & Saldo Real-time
    cur.execute("""
        SELECT w.*, 
               (w.initial_balance + COALESCE(SUM(CASE 
                   WHEN t.type = 'Income' THEN t.amount 
                   WHEN t.type = 'Expense' THEN -t.amount 
                   ELSE 0 END), 0)) as current_balance
        FROM wallets w
        LEFT JOIN transactions t ON w.wallet_id = t.wallet_id
        WHERE w.user_id = %s
        GROUP BY w.wallet_id
    """, (session['user_id'],))
    wallets_data = cur.fetchall()
    
    balance = sum(w['current_balance'] for w in wallets_data)

    # 3. Data Chart Tahunan
    current_year = datetime.now().year
    yearly_expenses = [0] * 12
    for t in transactions:
        if t['type'] == 'Expense' and t['transaction_date'].year == current_year:
            month_idx = t['transaction_date'].month - 1
            yearly_expenses[month_idx] += float(t['amount'])

    # 4. Ambil Categories untuk Modal
    cur.execute("SELECT * FROM categories WHERE username_ref = %s ORDER BY type, category_name", (session['username'],))
    categories = cur.fetchall()

    wallets_list = sorted(wallets_data, key=lambda x: x['wallet_name'])

    cur.close()
    conn.close()
    
    return render_template('dashboard.html', 
                           transactions=transactions, 
                           balance=balance, 
                           user=user, 
                           username=session['username'],
                           yearly_expenses=yearly_expenses,
                           categories=categories,
                           wallets=wallets_list)

# --- WALLET PAGE ---
@app.route('/wallet', methods=['GET', 'POST'])
def wallet():
    if 'user_id' not in session: return redirect(url_for('login'))
    user = get_current_user()
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    if request.method == 'POST':
        w_name = request.form['wallet_name']
        w_type = request.form['wallet_type']
        raw_balance = request.form.get('initial_balance', '0')
        initial_bal = raw_balance.replace('.', '') if raw_balance else 0
        cur.execute("INSERT INTO wallets (wallet_name, wallet_type, user_id, initial_balance) VALUES (%s, %s, %s, %s)", 
                    (w_name, w_type, session['user_id'], initial_bal))
        conn.commit()
        return redirect(url_for('wallet'))

    cur.execute("""
        SELECT w.*, 
               (w.initial_balance + COALESCE(SUM(CASE 
                   WHEN t.type = 'Income' THEN t.amount 
                   WHEN t.type = 'Expense' THEN -t.amount 
                   ELSE 0 END), 0)) as current_balance
        FROM wallets w
        LEFT JOIN transactions t ON w.wallet_id = t.wallet_id
        WHERE w.user_id = %s
        GROUP BY w.wallet_id
        ORDER BY w.wallet_id ASC
    """, (session['user_id'],))
    wallets = cur.fetchall()

    cur.execute("""
        SELECT t.*, c.category_name, c.icon_class, w.wallet_name
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.category_id
        LEFT JOIN wallets w ON t.wallet_id = w.wallet_id
        WHERE t.user_id = %s 
        ORDER BY t.transaction_date DESC
    """, (session['user_id'],))
    transactions = cur.fetchall()

    cur.execute("SELECT * FROM categories WHERE username_ref = %s ORDER BY type, category_name", (session['username'],))
    categories = cur.fetchall()

    total_balance = sum(w['current_balance'] for w in wallets)
    total_income = sum(t['amount'] for t in transactions if t['type'] == 'Income')
    total_expense = sum(t['amount'] for t in transactions if t['type'] == 'Expense')

    cur.close()
    conn.close()

    return render_template('wallet.html', 
                           wallets=wallets,
                           transactions=transactions,
                           categories=categories,
                           balance=total_balance,
                           total_income=total_income,
                           total_expense=total_expense,
                           username=session['username'],
                           user=user)

# --- REPORT PAGE ---
@app.route('/budgets')
def budgets():
    if 'user_id' not in session: return redirect(url_for('login'))
    user = get_current_user()
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    
    cur.execute("""
        SELECT t.*, c.category_name, c.icon_class, c.color_code, w.wallet_name
        FROM transactions t
        LEFT JOIN categories c ON t.category_id = c.category_id
        LEFT JOIN wallets w ON t.wallet_id = w.wallet_id
        WHERE t.user_id = %s 
        ORDER BY t.transaction_date DESC
    """, (session['user_id'],))
    transactions = cur.fetchall()
    
    cur.execute("""
        SELECT w.*, 
               (w.initial_balance + COALESCE(SUM(CASE 
                   WHEN t.type = 'Income' THEN t.amount 
                   WHEN t.type = 'Expense' THEN -t.amount 
                   ELSE 0 END), 0)) as current_balance
        FROM wallets w
        LEFT JOIN transactions t ON w.wallet_id = t.wallet_id
        WHERE w.user_id = %s
        GROUP BY w.wallet_id
    """, (session['user_id'],))
    wallets_data = cur.fetchall()
    balance = sum(w['current_balance'] for w in wallets_data)
    cur.execute("SELECT * FROM categories WHERE username_ref = %s ORDER BY type, category_name", (session['username'],))
    categories = cur.fetchall()

    cur.close()
    conn.close()
    
    return render_template('budgets.html', 
                           transactions=transactions, 
                           balance=balance, 
                           username=session['username'],
                           categories=categories,
                           wallets=wallets_data,
                           user=user)

# --- PROFILE PAGE ---
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session: return redirect(url_for('login'))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

    if request.method == 'POST':
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        profile_pic = None
        
        if request.form.get('selected_avatar'):
            profile_pic = request.form.get('selected_avatar')
            
        if 'photo_upload' in request.files:
            file = request.files['photo_upload']
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(f"user_{session['user_id']}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                profile_pic = f"uploads/{filename}"
        
        try:
            if profile_pic:
                cur.execute("""
                    UPDATE users SET full_name = %s, email = %s, profile_pic = %s 
                    WHERE user_id = %s
                """, (full_name, email, profile_pic, session['user_id']))
            else:
                cur.execute("""
                    UPDATE users SET full_name = %s, email = %s
                    WHERE user_id = %s
                """, (full_name, email, session['user_id']))
            conn.commit()
            flash("Profile updated successfully!")
        except Exception as e:
            conn.rollback()
            print(f"Error updating profile: {e}")
            flash("Error updating profile.")
            
        return redirect(url_for('profile'))

    user = get_current_user()
    
    # Deteksi file avatar di folder 'static'
    static_avatars = []
    static_dir = os.path.join(BASE_DIR, 'static')
    
    for i in range(1, 15):
        found = False
        for ext in ['png', 'jpg', 'jpeg', 'webp']:
            fname = f"poto-{i}.{ext}"
            full_path = os.path.join(static_dir, fname)
            if os.path.exists(full_path):
                static_avatars.append(fname)
                found = True
                break
    
    if not static_avatars:
        static_avatars = [f'poto-{i}.png' for i in range(1, 15)]
    
    cur.close()
    conn.close()
    
    return render_template('profile.html', user=user, username=session['username'], static_avatars=static_avatars)

# --- TRANSACTIONS & CATEGORIES ---
@app.route('/add_transaction', methods=['POST'])
def add_transaction():
    if 'user_id' not in session: return redirect(url_for('login'))
    name = request.form['name']
    category_id = request.form.get('category_id') 
    wallet_id = request.form.get('wallet_id')     
    t_type = request.form.get('type', 'Expense')
    notes = request.form.get('notes', '')
    raw_amount = request.form['amount']
    amount = raw_amount.replace('.', '') if raw_amount else 0

    if not wallet_id:
        flash("Please select a wallet!")
        return redirect(request.referrer or url_for('dashboard'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO transactions (user_id, transaction_name, type, amount, notes, category_id, wallet_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (session['user_id'], name, t_type, amount, notes, category_id, wallet_id))
        conn.commit()
    except Exception as e:
        print(f"Error adding transaction: {e}")
    finally:
        cur.close()
        conn.close()
    return redirect(request.referrer or url_for('dashboard'))

@app.route('/api/add_category_ajax', methods=['POST'])
def add_category_ajax():
    if 'user_id' not in session: return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    data = request.get_json()
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        cur.execute("""
            INSERT INTO categories (category_name, type, icon_class, color_code, username_ref)
            VALUES (%s, %s, %s, %s, %s) RETURNING category_id
        """, (data.get('category_name'), data.get('type'), data.get('icon_class'), data.get('color_code'), session['username']))
        new_id = cur.fetchone()[0]
        conn.commit()
        return jsonify({'status': 'success', 'category_id': new_id, 'name': data.get('category_name'), 'icon': data.get('icon_class'), 'color': data.get('color_code')})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)})
    finally:
        cur.close()
        conn.close()

@app.route('/delete_transaction/<int:transaction_id>', methods=['POST'])
def delete_transaction(transaction_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s', (transaction_id, session['user_id']))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(request.referrer or url_for('dashboard'))

@app.route('/delete_wallets', methods=['POST'])
def delete_wallets():
    if 'user_id' not in session: return redirect(url_for('login'))
    raw_ids = request.form.getlist('delete_wallet_ids')
    wallet_ids = [int(wid) for wid in raw_ids if wid.isdigit()]
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if wallet_ids:
            cur.execute('DELETE FROM transactions WHERE wallet_id = ANY(%s) AND user_id = %s', (wallet_ids, session['user_id']))
            cur.execute('DELETE FROM wallets WHERE wallet_id = ANY(%s) AND user_id = %s', (wallet_ids, session['user_id']))
            conn.commit()
    except Exception as e:
        conn.rollback()
    finally:
        cur.close()
        conn.close()
    return redirect(url_for('wallet'))

if __name__ == '__main__':
    # use_reloader=False untuk mencegah error saat shutdown
    app.run(debug=True, use_reloader=False)