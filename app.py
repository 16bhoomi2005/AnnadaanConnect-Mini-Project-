from flask import Flask, render_template, session, redirect, url_for, request, flash, abort, jsonify
from functools import wraps
import uuid
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer
from itsdangerous import URLSafeTimedSerializer
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = 'your_secret_key'
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'fallback-secret-key')

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'bhoomivaishya06@gmail.com'
app.config['MAIL_PASSWORD'] = 'crqg rsoa lmma hugq'  
app.config['MAIL_DEFAULT_SENDER'] = 'bhoomivaishya06@gmail.com'
# Use Gmail App Password

# In-memory user storage (for demo purposes)
users = []
donations = {} # Temporary storage for donation records
def get_db_connection():
    conn = sqlite3.connect('food_donation.db')
    conn.row_factory = sqlite3.Row  # Enables column access by name
    return conn
mail = Mail(app)
s = URLSafeTimedSerializer(app.secret_key)

def send_reset_email(email):
    """Try to send email, but fail gracefully"""
    try:
        print(f"📧 Attempting to send email to: {email}")
        
        # Generate token
        token = s.dumps(email, salt='password-reset-salt')
        reset_url = url_for('reset_password', token=token, _external=True)
        
        # Create email message
        msg = Message(
            subject='Password Reset Request - FoodShare',
            recipients=[email],
            html=f'''
            <h3>Password Reset Request</h3>
            <p>Click here to reset your password: <a href="{reset_url}">{reset_url}</a></p>
            <p>This link expires in 1 hour.</p>
            '''
        )
        
        mail.send(msg)
        print(f"✅ Email sent to: {email}")
        return True
        
    except Exception as e:
        print(f"❌ Email failed for {email}: {str(e)}")
        return False
@app.route('/user-list')
def user_list():
    """Show all users for testing"""
    conn = get_db_connection()
    users = conn.execute('''
        SELECT user_id, name, email, role, is_active 
        FROM users 
        ORDER BY role, name
    ''').fetchall()
    conn.close()
    
    user_list = []
    for user in users:
        user_list.append(dict(user))
    
    html = '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>User List - FoodShare</title>
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    </head>
    <body>
        <div class="container mt-4">
            <h1>Users in Database</h1>
            <table class="table table-striped">
                <thead>
                    <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Status</th>
                        <th>Action</th>
                    </tr>
                </thead>
                <tbody>
    '''
    
    for user in user_list:
        status = "Active" if user['is_active'] else "Inactive"
        html += f'''
            <tr>
                <td>{user['name']}</td>
                <td>{user['email']}</td>
                <td>{user['role']}</td>
                <td>{status}</td>
                <td>
                    <a href="/forgot-password" class="btn btn-sm btn-outline-primary">
                        Test Password Reset
                    </a>
                </td>
            </tr>
        '''
    
    html += '''
                </tbody>
            </table>
            <p><a href="/forgot-password" class="btn btn-primary">Go to Forgot Password</a></p>
        </div>
    </body>
    </html>
    '''
    
    return html

def ensure_ngo_extra_columns():
    """Add extra NGO columns if missing (SQLite allows simple ALTER ADD COLUMN)."""
    try:
        conn = get_db_connection()
        cur = conn.execute("PRAGMA table_info(ngos)")
        existing_cols = {row['name'] for row in cur.fetchall()}
        to_add = []
        if 'certificate_path' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN certificate_path TEXT")
        if 'pan' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN pan TEXT")
        if 'contact_person_name' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN contact_person_name TEXT")
        if 'contact_person_id_path' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN contact_person_id_path TEXT")
        if 'phone' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN phone TEXT")
        if 'email_verified' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN email_verified BOOLEAN DEFAULT 0")
        if 'phone_verified' not in existing_cols:
            to_add.append("ALTER TABLE ngos ADD COLUMN phone_verified BOOLEAN DEFAULT 0")
        # Create checklist table if not exists
        conn.execute('''
            CREATE TABLE IF NOT EXISTS ngo_verification_reviews (
                review_id INTEGER PRIMARY KEY AUTOINCREMENT,
                ngo_id INTEGER NOT NULL REFERENCES ngos(ngo_id),
                admin_email TEXT,
                org_identity_ok BOOLEAN,
                reg_number_ok BOOLEAN,
                certificate_ok BOOLEAN,
                pan_ok BOOLEAN,
                contact_person_ok BOOLEAN,
                contact_reachable_ok BOOLEAN,
                address_ok BOOLEAN,
                website_ok BOOLEAN,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        for stmt in to_add:
            conn.execute(stmt)
        if to_add:
            conn.commit()
    except Exception as e:
        app.logger.error(f"Failed ensuring NGO extra columns: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass

# Ensure schema upgrades at import time
ensure_ngo_extra_columns()

# Initialize the database
@app.route('/api/donor/donations')
def get_donor_donations():

    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Not logged in'}), 401
    
    conn = get_db_connection()
    try:
        # Get all donations for the current donor
        donations = conn.execute("""
            SELECT 
                d.donation_id,
                d.food_type,
                d.quantity,
                d.portions,
                d.status,
                d.preparation_time,
                d.expiry_time,
                d.pickup_address,
                d.special_instructions,
                d.created_at,
                n.organization_name as ngo_name
            FROM donations d
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            WHERE d.donor_id = ?
            ORDER BY d.created_at DESC
        """, (session['user']['user_id'],))
        
        donation_list = [{
            'id': row['donation_id'],
            'food_type': row['food_type'],
            'quantity': row['quantity'],
            'portions': row['portions'],
            'status': row['status'],
            'preparation_time': row['preparation_time'],
            'expiry_time': row['expiry_time'],
            'pickup_address': row['pickup_address'],
            'special_instructions': row['special_instructions'],
            'created_at': row['created_at'],
            'ngo_name': row['ngo_name']
        } for row in donations]
        
        return jsonify(donation_list)
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/init-db')
def init_db():
    conn = get_db_connection()
    try:
        conn.execute("PRAGMA foreign_keys = ON;")  # Enable foreign key support

        # Users table (all user types)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('donor', 'volunteer', 'ngo', 'admin')),
                phone TEXT,
                address TEXT,
                city TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP,
                is_active BOOLEAN DEFAULT TRUE
            )
        ''')
        # Add this to your init_db() function after other table creations:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # NGOs table (extends users)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS ngos (
                ngo_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(user_id),
                organization_name TEXT NOT NULL,
                registration_number TEXT UNIQUE,
                description TEXT,
                service_area TEXT,
                verification_status TEXT DEFAULT 'pending' 
                    CHECK(verification_status IN ('pending', 'verified', 'rejected')),
                verified_at TIMESTAMP,
                website TEXT,
                logo_url TEXT
            )
        ''')

        # Donations table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS donations (
                donation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id INTEGER REFERENCES users(user_id),
                ngo_id INTEGER REFERENCES ngos(ngo_id),
                status TEXT DEFAULT 'pending' 
                    CHECK(status IN ('pending', 'scheduled', 'collected', 'delivered', 'cancelled', 'expired')),
                food_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                portions INTEGER NOT NULL,
                allergens TEXT,
                preparation_time TIMESTAMP,
                expiry_time TIMESTAMP,
                pickup_address TEXT NOT NULL,
                special_instructions TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP
            )
        ''')

        # Pickups table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS pickups (
                pickup_id INTEGER PRIMARY KEY AUTOINCREMENT,
                donation_id INTEGER REFERENCES donations(donation_id),
                volunteer_id INTEGER REFERENCES users(user_id),
                scheduled_time TIMESTAMP NOT NULL,
                actual_pickup_time TIMESTAMP,
                status TEXT DEFAULT 'scheduled' 
                    CHECK(status IN ('scheduled', 'in_progress', 'completed', 'cancelled')),
                pickup_notes TEXT,
                vehicle_type TEXT,
                estimated_duration INTEGER
            )
        ''')

        # Notifications table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(user_id),
                message TEXT NOT NULL,
                is_read BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                related_entity_type TEXT CHECK(related_entity_type IN ('donation', 'pickup', 'ngo')),
                related_entity_id INTEGER
            )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS complaints (
            complaint_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reporter_id INTEGER REFERENCES users(user_id),
            related_entity_type TEXT CHECK(related_entity_type IN ('donation', 'user', 'ngo', 'other')) NOT NULL,
            related_entity_id INTEGER,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'in_progress', 'resolved', 'rejected')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

        # Location tracking table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS locations (
                location_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(user_id),
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Add initial admin user with a real hashed password
        admin_plain_password = 'Admin@123'
        admin_hashed = generate_password_hash(admin_plain_password)
        conn.execute('''
            INSERT OR IGNORE INTO users (name, email, password, role)
            VALUES ('Admin User', 'admin@example.com', ?, 'admin')
        ''', (admin_hashed,))
        # If admin exists with placeholder or weak value, update to the hashed default
        conn.execute('''
            UPDATE users
            SET password = ?
            WHERE email = 'admin@example.com' AND (password = 'hashed_password' OR LENGTH(password) < 30)
        ''', (admin_hashed,))

        # Add sample NGO
        conn.execute('''
            INSERT OR IGNORE INTO users (name, email, password, role, phone, address, city)
            VALUES ('Helping Hands', 'helpinghands@example.com', 'hashed_password', 'ngo', '9876543210', '123 NGO St', 'Delhi')
        ''')

        conn.commit()
        return "Food Donation Database initialized successfully!"
    except Exception as e:
        app.logger.error(f"Error initializing database: {str(e)}")
        return f"Error initializing database: {str(e)}", 500
    finally:
        conn.close()



@app.route('/')
def home():
    return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = generate_password_hash(request.form['password'])  # Hash the password
        role = request.form['role']
        phone = request.form.get('phone')
        city = request.form.get('city')
        address = request.form.get('address')

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if email already exists
            cursor.execute('SELECT email FROM users WHERE email = ?', (email,))
            if cursor.fetchone():
                flash('Email already registered!', 'error')
                return redirect(url_for('register'))
            
            # Insert new user
            cursor.execute('''
                 INSERT INTO users (name, email, password, role, phone, address, city)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (name, email, password, role, phone, address, city)
            )

            user_id = cursor.lastrowid

            # If NGO, create NGO record in pending status and send to profile completion
            if role == 'ngo':
                cursor.execute('''
                    INSERT INTO ngos (user_id, organization_name, verification_status)
                    VALUES (?, ?, 'pending')
                ''', (user_id, name))
                conn.commit()
                flash('NGO account created. Please complete verification details.', 'info')
                return redirect(url_for('ngo_complete_profile'))

            conn.commit()
            flash('Registered successfully! Please log in.', 'success')
            return redirect(url_for('login'))
            
        except sqlite3.Error as e:
            flash(f'Registration failed: {str(e)}', 'error')
            return redirect(url_for('register'))
            
        finally:
            if conn:
                conn.close()
    
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = (request.form['email'] or '').strip()
        password = request.form['password']
        role = request.form['role']
       

        conn = get_db_connection()
        try:
            cursor = conn.execute(
            # MODIFICATION 1: Include all desired columns in the SELECT statement
            'SELECT user_id, name, email, password, role, phone, address, city ' 
            'FROM users WHERE email = ?', 
            (email,)
        )
            row = cursor.fetchone()

            if not row:
                flash('Invalid email or password', 'error')
                return redirect(url_for('login'))

            stored_hash = row['password']
            password_ok = False
            # Primary: hashed verification
            try:
                if stored_hash and len(stored_hash) > 30 and check_password_hash(stored_hash, password):
                    password_ok = True
            except Exception:
                password_ok = False

            # Legacy fallback: plain-text match, then upgrade to hash
            if not password_ok and stored_hash == password:
                try:
                    new_hash = generate_password_hash(password)
                    conn.execute('UPDATE users SET password = ? WHERE email = ?', (new_hash, email))
                    conn.commit()
                    password_ok = True
                except sqlite3.Error:
                    password_ok = False

            if not password_ok:
                flash('Invalid email or password', 'error')
                return redirect(url_for('login'))

            # If selected role differs, continue with stored role (more user-friendly)
            selected_role = role
            actual_role = row['role']

            # If NGO, handle status routing
            if actual_role == 'ngo':
                v = conn.execute('''
                    SELECT n.verification_status
                    FROM ngos n
                    WHERE n.user_id = ?
                ''', (row['user_id'],)).fetchone()
                if not v:
                    flash('NGO profile not found. Please complete your profile.', 'warning')
                    return redirect(url_for('ngo_complete_profile'))
                if v['verification_status'] == 'pending':
                    session['user'] = {
                        'user_id': row['user_id'],  # CRITICAL FIX
                        'name': row['name'],
                        'email': row['email'],
                        'role': actual_role
                    }
                    return redirect(url_for('ngo_pending'))
                if v['verification_status'] == 'rejected':
                    session['user'] = {
                        
                        'user_id': row['user_id'],  # CRITICAL FIX

                        'name': row['name'],
                        'email': row['email'],
                        'role': actual_role,
                        'phone': row['phone'],
                        'address': row['address'],
                        'city': row['city']
                    }
                    flash('Your NGO verification was rejected. Please update documents.', 'error')
                    return redirect(url_for('ngo_complete_profile'))

            # Success: store session and redirect
            session['user'] = {
                'user_id': row['user_id'],  # CRITICAL FIX
                'name': row['name'],
                'email': row['email'],
                'role': actual_role
            }
            if selected_role != actual_role:
                flash(f"You are logging in as '{actual_role}'.", 'info')
            return redirect(url_for(f"{actual_role}_dashboard"))
        except sqlite3.Error as e:
            flash('Login error. Please try again.', 'error')
            return redirect(url_for('login'))
        finally:
            conn.close()

    return render_template('login.html')

@app.route('/track_donors')
def track_donors():
    if 'user' not in session or session['user']['role'] != 'ngo':
        return redirect(url_for('login'))
    
    # Get donors' locations for the NGO to track
    conn = get_db_connection()
    try:
        # Get donors who have donated to this NGO
        donors = conn.execute('''
            SELECT u.name, u.phone, u.address, u.city, 
                   d.pickup_address, d.created_at
            FROM donations d
            JOIN users u ON d.donor_id = u.user_id
            JOIN ngos n ON d.ngo_id = n.ngo_id
            JOIN users nu ON n.user_id = nu.user_id
            WHERE nu.email = ? AND d.status IN ('pending', 'scheduled')
            ORDER BY d.created_at DESC
        ''', (session['user']['email'],)).fetchall()
        
        donors_list = [dict(donor) for donor in donors]
        return render_template('track_donors.html', donors=donors_list)
    finally:
        conn.close()
@app.route('/reports')
def reports():
    if 'user' not in session:
        return redirect(url_for('login'))
    return render_template('reports.html')
@app.route('/analytics')
def analytics():
    if 'user' not in session or session['user']['role'] != 'admin':
        return redirect(url_for('login'))
    return render_template('analytics.html')

@app.route('/system_logs')
def system_logs():
    if 'user' not in session or session['user']['role'] != 'admin':
        return redirect(url_for('login'))
    return render_template('system_logs.html')
@app.route('/contact_users')
def contact_users():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    # Only allow NGO and Admin users to access this page
    if session['user']['role'] not in ['ngo', 'admin']:
        flash('Access denied. This page is for NGO and Admin users only.', 'error')
        return redirect(url_for('home'))
    
    conn = get_db_connection()
    try:
        # Get users to contact based on role
        if session['user']['role'] == 'ngo':
            # NGOs can see donors and volunteers
            users = conn.execute('''
                SELECT user_id, name, email, role, phone, city 
                FROM users 
                WHERE role IN ('donor', 'volunteer') AND is_active = 1
                ORDER BY role, name
            ''').fetchall()
        else:  # admin
            # Admins can see all users
            users = conn.execute('''
                SELECT user_id, name, email, role, phone, city 
                FROM users 
                WHERE is_active = 1
                ORDER BY role, name
            ''').fetchall()
        
        users_list = [dict(user) for user in users]
        return render_template('contact_users.html', users=users_list)
    finally:
        conn.close()

@app.route('/pickup/schedule')
def manage_pickups():
    ...
    return render_template('manage_pickups.html')
@app.route('/ngo_dashboard')
def ngo_dashboard():
    if 'user' not in session or session['user']['role'] != 'ngo':
        return redirect(url_for('login'))
    # If NGO not verified, redirect to pending page
    conn = get_db_connection()
    try:
        row = conn.execute('''
            SELECT n.verification_status
            FROM ngos n
            JOIN users u ON u.user_id = n.user_id
            WHERE u.email = ?
        ''', (session['user']['email'],)).fetchone()
        if not row or row['verification_status'] != 'verified':
            return redirect(url_for('ngo_pending'))
    finally:
        conn.close()
    return render_template('ngo_dashboard.html')
@app.route('/donor/dashboard', endpoint='donor_dashboard')
def donor_dashboard():
    if 'user' not in session or session['user']['role'] != 'donor':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    try:
        user_id = session['user']['user_id']
        
        # Get stats for the dashboard
        stats = conn.execute('''
            SELECT 
                COUNT(*) as total_donations,
                COALESCE(SUM(CASE WHEN status = 'collected' THEN portions ELSE 0 END), 0) as meals_provided,
                COALESCE(SUM(CASE WHEN status = 'collected' THEN quantity ELSE 0 END), 0) as food_saved_kg,
                COUNT(CASE WHEN status IN ('pending', 'scheduled') THEN 1 END) as active_pickups
            FROM donations 
            WHERE donor_id = ?
        ''', (user_id,)).fetchone()
        
        # Get recent donations
        recent_donations = conn.execute('''
            SELECT d.*, n.organization_name as ngo_name
            FROM donations d
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            WHERE d.donor_id = ?
            ORDER BY d.created_at DESC
            LIMIT 5
        ''', (user_id,)).fetchall()
        
        # Get upcoming pickups
        upcoming_pickups = conn.execute('''
            SELECT p.*, n.organization_name as ngo_name, d.food_type
            FROM pickups p
            JOIN donations d ON p.donation_id = d.donation_id
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            WHERE d.donor_id = ? AND p.status = 'scheduled'
            ORDER BY p.scheduled_time ASC
        ''', (user_id,)).fetchall()
        
        return render_template('donor_dashboard.html',
                           user=session['user'],
                           stats=dict(stats) if stats else {
                               'total_donations': 0,
                               'meals_provided': 0,
                               'food_saved_kg': 0,
                               'active_pickups': 0
                           },
                           recent_donations=[dict(d) for d in recent_donations],
                           upcoming_pickups=[dict(p) for p in upcoming_pickups])
    
    except Exception as e:
        flash('Error loading dashboard', 'error')
        return redirect(url_for('login'))
    finally:
        conn.close()

@app.route('/ngo/pending')
def ngo_pending():
    if 'user' not in session or session['user']['role'] != 'ngo':
        return redirect(url_for('login'))
    return render_template('ngo_pending.html')

@app.route('/ngo/complete-profile', methods=['GET', 'POST'])
def ngo_complete_profile():
    if 'user' not in session:
        # Allow direct after registration redirect without login
        pass
    if request.method == 'POST':
        organization_name = request.form.get('organization_name')
        registration_number = request.form.get('registration_number')
        pan = request.form.get('pan')
        contact_person_name = request.form.get('contact_person_name')
        phone = request.form.get('phone')
        email = request.form.get('email')

        certificate_file = request.files.get('registration_certificate')
        id_file = request.files.get('contact_person_id')

        cert_path = None
        id_path = None
        if certificate_file and certificate_file.filename:
            filename = secure_filename(certificate_file.filename)
            cert_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            certificate_file.save(cert_path)
            cert_path = os.path.relpath(cert_path, start=os.path.dirname(__file__))
        if id_file and id_file.filename:
            filename2 = secure_filename(id_file.filename)
            id_path = os.path.join(app.config['UPLOAD_FOLDER'], filename2)
            id_file.save(id_path)
            id_path = os.path.relpath(id_path, start=os.path.dirname(__file__))

        conn = get_db_connection()
        try:
            # Find user_id by email
            user_row = conn.execute('SELECT user_id FROM users WHERE email = ?', (email,)).fetchone()
            if not user_row:
                flash('User not found for provided email.', 'error')
                return redirect(url_for('login'))
            user_id = user_row['user_id']

            # Ensure NGO row exists
            ngo_row = conn.execute('SELECT ngo_id FROM ngos WHERE user_id = ?', (user_id,)).fetchone()
            if not ngo_row:
                conn.execute('INSERT INTO ngos (user_id, organization_name, verification_status) VALUES (?, ?, "pending")', (user_id, organization_name or ''))
            # Update details
            conn.execute('''
                UPDATE ngos
                SET organization_name = COALESCE(?, organization_name),
                    registration_number = COALESCE(?, registration_number),
                    pan = COALESCE(?, pan),
                    contact_person_name = COALESCE(?, contact_person_name),
                    phone = COALESCE(?, phone),
                    certificate_path = COALESCE(?, certificate_path),
                    contact_person_id_path = COALESCE(?, contact_person_id_path),
                    verification_status = 'pending'
                WHERE user_id = ?
        ''', (user_id,)).fetchone()
        except Exception as e:
            app.logger.error(f"Error fetching location: {str(e)}")
            location = None
        finally:
            conn.close()
        return render_template('500.html', error=str(e))
        
    return render_template('ngo_complete_profile.html')

@app.route('/admin/ngos/<int:ngo_id>/verify', methods=['POST'])
def verify_ngo(ngo_id):
    if 'user' not in session or session['user']['role'] != 'admin':
        abort(403)
    conn = get_db_connection()
    try:
        conn.execute("UPDATE ngos SET verification_status='verified', verified_at=CURRENT_TIMESTAMP WHERE ngo_id=?", (ngo_id,))
        conn.commit()
        flash('NGO verified successfully.', 'success')
    finally:
        conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/ngos/<int:ngo_id>/reject', methods=['POST'])
def reject_ngo(ngo_id):
    if 'user' not in session or session['user']['role'] != 'admin':
        abort(403)
    conn = get_db_connection()
    try:
        conn.execute("UPDATE ngos SET verification_status='rejected' WHERE ngo_id=?", (ngo_id,))
        conn.commit()
        flash('NGO rejected.', 'warning')
    finally:
        conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/ngos/<int:ngo_id>/review', methods=['POST'])
def save_ngo_review(ngo_id):
    if 'user' not in session or session['user']['role'] != 'admin':
        abort(403)
    form = request.form
    def as_bool(name):
        return 1 if form.get(name) == 'on' else 0
    notes = form.get('notes')
    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO ngo_verification_reviews (
                ngo_id, admin_email, org_identity_ok, reg_number_ok, certificate_ok,
                pan_ok, contact_person_ok, contact_reachable_ok, address_ok, website_ok, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            ngo_id,
            session['user'].get('email'),
            as_bool('org_identity_ok'),
            as_bool('reg_number_ok'),
            as_bool('certificate_ok'),
            as_bool('pan_ok'),
            as_bool('contact_person_ok'),
            as_bool('contact_reachable_ok'),
            as_bool('address_ok'),
            as_bool('website_ok'),
            notes
        ))
        conn.commit()
        flash('Review saved.', 'success')
    finally:
        conn.close()
    return redirect(url_for('view_ngo', ngo_id=ngo_id))
@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    """Handle forgot password requests - show link on page"""
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        
        if not email:
            flash('Please enter your email address.', 'danger')
            return redirect(url_for('forgot_password'))
        
        print(f"🔍 Looking up user: {email}")
        
        # Check if user exists in database
        conn = get_db_connection()
        user = conn.execute(
            'SELECT user_id, name, email FROM users WHERE email = ?', 
            (email,)
        ).fetchone()
        conn.close()
        
        if user:
            print(f"✅ User found: {user['name']} ({user['email']})")
            
            # Generate reset token
            token = s.dumps(email, salt='password-reset-salt')
            reset_url = url_for('reset_password', token=token, _external=True)
            
            # Try to send email first
            email_sent = send_reset_email(email)
            
            # Show reset link on page regardless of email success
            return render_template('reset_link_display.html', 
                                 reset_url=reset_url,
                                 user_email=email,
                                 user_name=user['name'],
                                 email_sent=email_sent)
        else:
            # For security, don't reveal if email exists
            print(f"❌ User not found: {email}")
            flash('If an account exists with this email, a reset link has been sent.', 'info')
            return redirect(url_for('login'))
    
    return render_template('forgot_password.html')
@app.route('/test-gmail')
def test_gmail():
    """Test Gmail configuration with a simple email"""
    try:
        test_email = request.args.get('email', 'bhoomivaishya06@gmail.com')  # Change to your email
        
        msg = Message(
            subject='✅ FoodShare - Gmail Test',
            recipients=[test_email],
            body=f'''
            This is a test email from your FoodShare application.
            
            If you received this, Gmail is configured correctly!
            
            Sent to: {test_email}
            Time: {datetime.now()}
            '''
        )
        
        mail.send(msg)
        return f'''
        <h1>✅ Gmail Test Successful!</h1>
        <p>Test email sent to: <strong>{test_email}</strong></p>
        <p>Check your inbox (and spam folder).</p>
        <p><a href="/forgot-password">Test Password Reset</a></p>
        '''
        
    except Exception as e:
        return f'''
        <h1>❌ Gmail Test Failed</h1>
        <p>Error: {str(e)}</p>
        <p>Check your Gmail configuration:</p>
        <ul>
            <li>Gmail address: {app.config['MAIL_USERNAME']}</li>
            <li>Using App Password (not regular password)</li>
            <li>2-Factor Authentication enabled</li>
        </ul>
        '''

@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        email = s.loads(token, salt='password-reset-salt', max_age=3600)
    except Exception:
        flash('The reset link is invalid or has expired.', 'danger')
        return redirect(url_for('login'))
    if request.method == 'POST':
        new_password = request.form.get('password')
        hashed = generate_password_hash(new_password)
        conn = get_db_connection()
        conn.execute('UPDATE users SET password = ? WHERE email = ?', (hashed, email))
        conn.commit()
        conn.close()
        flash('Your password has been reset. Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html', email=email)
from flask import render_template, session, redirect, url_for, flash
from datetime import datetime

# Dummy function: replace with actual DB queries later
@app.route('/api/donations/recent')
def recent_donations():
    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Unauthorized'}), 401
    
    user_id = session['user'].get('user_id')
    if not user_id:
        return jsonify({'error': 'User ID not found in session'}), 400
    
    conn = get_db_connection()
    try:
        donations = conn.execute('''
            SELECT 
                d.donation_id,
                d.food_type,
                d.quantity,
                d.portions,
                d.status,
                d.created_at,
                n.organization_name as ngo_name
            FROM donations d
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            WHERE d.donor_id = ?
            ORDER BY d.created_at DESC
            LIMIT 5
        ''', (user_id,)).fetchall()
        
        return jsonify([dict(d) for d in donations])
    finally:
        conn.close()


def get_upcoming_pickups(user_id):
    return [
        {
            'ngo_name': 'Helping Hands',
            'pickup_time': datetime.now()
        }
    ]

def get_donor_location(user_id):
    return "28.6139,77.2090"  # Example: Delhi coordinates

@app.route('/donate', methods=['GET', 'POST'])
def donate():
    if request.method == 'POST':
        save_donation(request.form, 1)  # Static user ID
        flash('Donation submitted!', 'success')
        return redirect(url_for('donor_dashboard'))
    def save_donation(form_data, user_id):
        print("Saving donation:", form_data)
    return render_template('donate.html')

def assign_pickup(schedule_data, user_id):
    print("Assigning pickup:", schedule_data)
@app.route('/admin_dashboard')
def admin_dashboard():
    """Admin dashboard showing all NGOs and statistics"""
    if 'user' not in session or session['user']['role'] != 'admin':
        flash('Admin access required', 'error')
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    try:
        # Get statistics for dashboard cards
        total_users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        active_ngos = conn.execute(
            "SELECT COUNT(*) FROM ngos WHERE verification_status='verified'"
        ).fetchone()[0]
        pending_approvals = conn.execute(
            "SELECT COUNT(*) FROM ngos WHERE verification_status='pending'"
        ).fetchone()[0]
        total_donations = conn.execute('SELECT COUNT(*) FROM donations').fetchone()[0]
        
        # Get pending NGOs with all required details
        pending_ngos = conn.execute('''
            SELECT n.ngo_id AS id,
                   COALESCE(n.organization_name, u.name) AS name,
                   u.city AS city,
                   u.email AS email,
                   COALESCE(n.phone, u.phone) AS contact,
                   n.registration_number,
                   n.pan,
                   n.contact_person_name,
                   n.certificate_path,
                   n.contact_person_id_path
            FROM ngos n
            JOIN users u ON u.user_id = n.user_id
            WHERE n.verification_status = 'pending'
            ORDER BY n.ngo_id DESC
        ''').fetchall()
        
        # Get active/verified NGOs
        active_ngos_list = conn.execute('''
            SELECT n.ngo_id AS id,
                   COALESCE(n.organization_name, u.name) AS name,
                   u.city AS city,
                   u.email AS email,
                   COALESCE(n.phone, u.phone) AS contact,
                   n.verified_at AS verified_date,
                   COUNT(d.donation_id) as total_donations
            FROM ngos n
            JOIN users u ON u.user_id = n.user_id
            LEFT JOIN donations d ON d.ngo_id = n.ngo_id
            WHERE n.verification_status = 'verified'
            GROUP BY n.ngo_id
            ORDER BY n.verified_at DESC
        ''').fetchall()
        
        # Convert to list of dicts for template
        pending_list = [dict(row) for row in pending_ngos]
        active_list = [dict(row) for row in active_ngos_list]
        
        return render_template('admin_dashboard.html',
                             total_users=total_users,
                             active_ngos=active_ngos,
                             pending_approvals=pending_approvals,
                             total_donations=total_donations,
                             pending_ngos=pending_list,
                             active_ngos_list=active_list)
    except Exception as e:
        app.logger.error(f'Error loading admin dashboard: {str(e)}')
        flash('Error loading dashboard', 'error')
        return redirect(url_for('home'))
    finally:
        conn.close()


@app.route('/admin/users')
def manage_users():
    if 'user' not in session or session['user']['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        app.logger.warning("Access denied: User not in session or not admin")
        return redirect(url_for('home'))

    conn = None 
    try:
        app.logger.info("Starting to fetch users from database")
        conn = get_db_connection()
        app.logger.info("Database connection established")

        # Query to fetch users
        users = conn.execute('''
            SELECT u.user_id, u.name, u.email, u.role, u.phone, u.city, 
                   COALESCE(u.is_active, 1) as is_active,
                   n.organization_name, n.verification_status
            FROM users u
            LEFT JOIN ngos n ON u.user_id = n.user_id
            ORDER BY u.role, u.name
        ''').fetchall()

        app.logger.info(f"Query executed successfully, found {len(users)} users")
        
        users_list = []
        skipped_count = 0
        for user in users:
            user_dict = dict(user)
            
            if user_dict['user_id'] is None:
                app.logger.warning(f"Skipping user due to NULL user_id: {user_dict.get('email', 'Unknown email')}")
                skipped_count += 1
                continue 

            user_dict['phone'] = user_dict['phone'] or '-'
            user_dict['city'] = user_dict['city'] or '-'
            user_dict['is_active'] = bool(user_dict['is_active'])
            users_list.append(user_dict)
        
        app.logger.info(f"Processed {len(users_list)} users, skipped {skipped_count} users")
        
        conn.close()
        conn = None 

        app.logger.info("Rendering admin_manage_users.html template")
        return render_template('admin_manage_users.html', users=users_list)

    except Exception as e:
        app.logger.error(f"Error in manage_users: {str(e)}", exc_info=True)
        flash('An unexpected error occurred while loading users.', 'error')
        return redirect(url_for('admin_dashboard'))

    finally:
        if conn:
            conn.close()
@app.route('/debug-users-emails')
def debug_users_emails():
    """Show all users and their emails for testing"""
    conn = get_db_connection()
    users = conn.execute('SELECT user_id, name, email, role FROM users ORDER BY role').fetchall()
    conn.close()
    
    user_list = []
    for user in users:
        user_list.append(dict(user))
    
    html = '<h1>Users in Database</h1><ul>'
    for user in user_list:
        html += f'<li><strong>{user["name"]}</strong> - {user["email"]} ({user["role"]})</li>'
    html += '</ul>'
    html += f'<p><a href="/forgot-password">Test Password Reset</a></p>'
    
    return html
def debug_users():
    if 'user' not in session or session['user']['role'] != 'admin':
        return 'Access denied', 403
        
    conn = get_db_connection()
    try:
        users = conn.execute('SELECT COUNT(*) as count FROM users').fetchone()
        return f"Total users in database: {users['count']}"
    finally:
        conn.close()
# ... existing code ...
@app.route('/api/admin/stats')
def api_admin_stats():
    try:
        conn = get_db_connection()
        
        # Example stats queries - adjust based on your actual queries
        total_users = conn.execute('SELECT COUNT(*) as count FROM users').fetchone()['count']
        total_ngos = conn.execute('SELECT COUNT(*) as count FROM ngos').fetchone()['count']
        total_donations = conn.execute('SELECT COUNT(*) as count FROM donations').fetchone()['count']
        
        conn.close()
        
        return jsonify({
            'total_users': total_users,
            'total_ngos': total_ngos, 
            'total_donations': total_donations,
            'status': 'success'
        })
        
    except Exception as e:
        app.logger.error(f"Stats API error: {str(e)}", exc_info=True)
        return jsonify({'error': str(e)}), 500
@app.route('/admin/donations')
def view_all_donations():
    return render_template('admin_view_donations.html')

@app.route('/admin/reports')
def view_reports():
    if 'user' not in session or session['user']['role'] != 'admin':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    try:
        # Get real statistics
        stats_data = conn.execute('''
            SELECT 
                COUNT(*) as total_donations,
                COUNT(CASE WHEN status = 'delivered' THEN 1 END) as successful_deliveries,
                COUNT(DISTINCT CASE WHEN n.verification_status = 'verified' THEN n.ngo_id END) as active_ngos,
                COUNT(DISTINCT CASE WHEN u.role = 'volunteer' AND u.is_active = 1 THEN u.user_id END) as active_volunteers,
                COUNT(CASE WHEN d.created_at >= date('now', '-30 days') THEN 1 END) as recent_donations,
                COUNT(CASE WHEN n.verification_status = 'verified' AND n.verified_at >= date('now', '-30 days') THEN 1 END) as new_ngos_this_month
            FROM donations d
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            CROSS JOIN users u
            WHERE u.role = 'volunteer'
            GROUP BY u.user_id
            LIMIT 1
        ''').fetchone()

        stats = dict(stats_data) if stats_data else {
            'total_donations': 0,
            'successful_deliveries': 0,
            'active_ngos': 0,
            'active_volunteers': 0,
            'recent_donations': 0,
            'new_ngos_this_month': 0
        }
        
        # Calculate real growth percentages based on previous period
        prev_month_stats = conn.execute('''
            SELECT 
                COUNT(*) as prev_total_donations,
                COUNT(DISTINCT CASE WHEN n.verification_status = 'verified' THEN n.ngo_id END) as prev_active_ngos,
                COUNT(DISTINCT CASE WHEN u.role = 'volunteer' AND u.is_active = 1 THEN u.user_id END) as prev_active_volunteers
            FROM donations d
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            CROSS JOIN users u
            WHERE d.created_at >= date('now', '-60 days') AND d.created_at < date('now', '-30 days')
            AND u.role = 'volunteer'
            GROUP BY u.user_id
            LIMIT 1
        ''').fetchone()

        prev_stats = dict(prev_month_stats) if prev_month_stats else {}
        
        # Calculate real growth percentages
        stats['donation_growth'] = calculate_growth(stats.get('total_donations', 0), prev_stats.get('prev_total_donations', 0))
        stats['ngo_growth'] = calculate_growth(stats.get('active_ngos', 0), prev_stats.get('prev_active_ngos', 0))
        stats['volunteer_growth'] = calculate_growth(stats.get('active_volunteers', 0), prev_stats.get('prev_active_volunteers', 0))
        stats['success_rate'] = round((stats.get('successful_deliveries', 0) / stats.get('total_donations', 1)) * 100, 1) if stats.get('total_donations', 0) > 0 else 0

        # Get REAL donation trends for last 30 days
        trends = conn.execute('''
            SELECT 
                date(d.created_at) as day,
                COUNT(*) as donation_count
            FROM donations d
            WHERE d.created_at >= date('now', '-30 days')
            GROUP BY date(d.created_at)
            ORDER BY day
        ''').fetchall()

        # Format dates for chart labels
        donation_trends = {
            'labels': [row['day'][5:] for row in trends],  # Show only month-day
            'data': [row['donation_count'] for row in trends]
        }

        # Get REAL status distribution
        status_data = conn.execute('''
            SELECT 
                status,
                COUNT(*) as count
            FROM donations 
            GROUP BY status
        ''').fetchall()

        status_distribution = {
            'labels': [row['status'].title() for row in status_data],
            'data': [row['count'] for row in status_data]
        }

        # Get REAL food type distribution
        food_data = conn.execute('''
            SELECT 
                COALESCE(food_type, 'Unknown') as food_type,
                COUNT(*) as donation_count
            FROM donations 
            GROUP BY food_type
            ORDER BY donation_count DESC
            LIMIT 6
        ''').fetchall()

        food_types = {
            'labels': [row['food_type'] for row in food_data],
            'data': [row['donation_count'] for row in food_data]
        }

        # Get REAL top NGOs with actual performance data
        top_ngos = conn.execute('''
            SELECT 
                n.organization_name,
                COUNT(d.donation_id) as total_donations,
                COUNT(CASE WHEN d.status = 'delivered' THEN 1 END) as successful_deliveries,
                ROUND(
                    COUNT(CASE WHEN d.status = 'delivered' THEN 1 END) * 100.0 / 
                    NULLIF(COUNT(d.donation_id), 0), 
                    1
                ) as success_rate
            FROM ngos n
            LEFT JOIN donations d ON n.ngo_id = d.ngo_id
            WHERE n.verification_status = 'verified'
            GROUP BY n.ngo_id, n.organization_name
            HAVING COUNT(d.donation_id) > 0
            ORDER BY total_donations DESC
            LIMIT 5
        ''').fetchall()

        # Get REAL recent donations
        recent_donations = conn.execute('''
            SELECT 
                d.donation_id,
                d.food_type,
                d.quantity,
                d.status,
                d.created_at,
                u.name as donor_name,
                n.organization_name as ngo_name
            FROM donations d
            JOIN users u ON d.donor_id = u.user_id
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            ORDER BY d.created_at DESC
            LIMIT 10
        ''').fetchall()

        return render_template('admin_view_reports.html',
                             stats=stats,
                             donation_trends=donation_trends,
                             status_distribution=status_distribution,
                             food_types=food_types,
                             top_ngos=[dict(row) for row in top_ngos],
                             recent_donations=[dict(row) for row in recent_donations])
                             
    except Exception as e:
        app.logger.error(f'Error loading reports: {str(e)}')
        flash(f'Error loading reports: {str(e)}', 'error')
        return redirect(url_for('admin_dashboard'))
    finally:
        conn.close()
def calculate_growth(current, previous):
    """
    Calculates the percentage growth from a previous value to a current value.
    Returns 0.0 if both are zero, or 100.0 if previous is zero and current is positive.
    """
    current = float(current)
    previous = float(previous)
    
    if previous == 0:
        # Avoid division by zero: Return 100% growth if we start from zero and have positive current value
        return 100.0 if current > 0 else 0.0
    
    # Calculate percentage change
    growth = ((current - previous) / previous) * 100
    return round(growth, 1)

# Note: Remember to import or define this function in your app.py before the view_reports route.

def calculate_growth(current, previous):
    """Calculate growth percentage between current and previous period"""
    if previous == 0:
        return 100 if current > 0 else 0
    return round(((current - previous) / previous) * 100, 1)
@app.route('/admin/complaints')
def handle_complaints():
    """Main complaints management page"""
    if 'user' not in session or session['user']['role'] != 'admin':
        flash('Admin access required', 'error')
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    try:
        # Get all complaints with user information
        complaints = conn.execute('''
            SELECT 
                c.complaint_id,
                c.reporter_id,
                c.related_entity_type,
                c.related_entity_id,
                c.subject,
                c.message,
                c.status,
                c.created_at,
                u.name as reporter_name,
                u.email as reporter_email
            FROM complaints c
            JOIN users u ON c.reporter_id = u.user_id
            ORDER BY c.created_at DESC
        ''').fetchall()
        
        # Calculate statistics
        stats = conn.execute('''
            SELECT 
                COUNT(*) as total_complaints,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_complaints,
                SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) as in_progress_complaints,
                SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) as resolved_complaints
            FROM complaints
        ''').fetchone()
        
        complaints_list = [dict(complaint) for complaint in complaints]
        stats_dict = dict(stats) if stats else {
            'total_complaints': 0,
            'pending_complaints': 0,
            'in_progress_complaints': 0,
            'resolved_complaints': 0
        }
        
        return render_template('admin_handle_complaints.html',
                             complaints=complaints_list,
                             stats=stats_dict)
                             
    except Exception as e:
        app.logger.error(f'Error loading complaints: {str(e)}')
        flash('Error loading complaints', 'error')
        return redirect(url_for('admin_dashboard'))
    finally:
        conn.close()

# API endpoints for complaints
@app.route('/api/complaints', methods=['GET'])
def get_complaints_api():
    """API endpoint to get all complaints"""
    if 'user' not in session or session['user']['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        complaints = conn.execute('''
            SELECT 
                c.complaint_id,
                c.reporter_id,
                c.related_entity_type,
                c.related_entity_id,
                c.subject,
                c.message,
                c.status,
                c.created_at,
                u.name as reporter_name,
                u.email as reporter_email
            FROM complaints c
            JOIN users u ON c.reporter_id = u.user_id
            ORDER BY c.created_at DESC
        ''').fetchall()
        
        complaints_list = [dict(complaint) for complaint in complaints]
        return jsonify({'success': True, 'data': complaints_list})
    finally:
        conn.close()

@app.route('/api/complaints/<int:complaint_id>', methods=['GET'])
def get_complaint_details(complaint_id):
    """API endpoint to get specific complaint details"""
    if 'user' not in session or session['user']['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        complaint = conn.execute('''
            SELECT 
                c.*,
                u.name as reporter_name,
                u.email as reporter_email,
                u.phone as reporter_phone
            FROM complaints c
            JOIN users u ON c.reporter_id = u.user_id
            WHERE c.complaint_id = ?
        ''', (complaint_id,)).fetchone()
        
        if complaint:
            return jsonify({'success': True, 'data': dict(complaint)})
        else:
            return jsonify({'success': False, 'error': 'Complaint not found'}), 404
    finally:
        conn.close()

@app.route('/api/complaints/<int:complaint_id>/resolve', methods=['POST'])
def resolve_complaint(complaint_id):
    """API endpoint to resolve a complaint"""
    if 'user' not in session or session['user']['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        # Check if complaint exists
        complaint = conn.execute('SELECT * FROM complaints WHERE complaint_id = ?', (complaint_id,)).fetchone()
        if not complaint:
            return jsonify({'success': False, 'error': 'Complaint not found'}), 404
        
        # Update status to resolved
        conn.execute('UPDATE complaints SET status = "resolved" WHERE complaint_id = ?', (complaint_id,))
        conn.commit()
        
        return jsonify({'success': True, 'message': 'Complaint resolved successfully'})
    finally:
        conn.close()

@app.route('/api/complaints/<int:complaint_id>/update-status', methods=['POST'])
def update_complaint_status(complaint_id):
    """API endpoint to update complaint status"""
    if 'user' not in session or session['user']['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json()
    new_status = data.get('status')
    
    if new_status not in ['pending', 'in_progress', 'resolved']:
        return jsonify({'success': False, 'error': 'Invalid status'}), 400
    
    conn = get_db_connection()
    try:
        conn.execute('UPDATE complaints SET status = ? WHERE complaint_id = ?', (new_status, complaint_id))
        conn.commit()
        
        return jsonify({'success': True, 'message': f'Status updated to {new_status}'})
    finally:
        conn.close()

@app.route('/api/complaints/search', methods=['GET'])
def search_complaints():
    """API endpoint to search complaints"""
    if 'user' not in session or session['user']['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401
    
    search_term = request.args.get('q', '')
    
    conn = get_db_connection()
    try:
        complaints = conn.execute('''
            SELECT 
                c.complaint_id,
                c.reporter_id,
                c.related_entity_type,
                c.related_entity_id,
                c.subject,
                c.message,
                c.status,
                c.created_at,
                u.name as reporter_name,
                u.email as reporter_email
            FROM complaints c
            JOIN users u ON c.reporter_id = u.user_id
            WHERE c.subject LIKE ? OR c.message LIKE ? OR u.name LIKE ? OR u.email LIKE ?
            ORDER BY c.created_at DESC
        ''', (f'%{search_term}%', f'%{search_term}%', f'%{search_term}%', f'%{search_term}%')).fetchall()
        
        complaints_list = [dict(complaint) for complaint in complaints]
        return jsonify({'success': True, 'data': complaints_list})
    finally:
        conn.close()
# Call this in your init_db route after table creation
# add_sample_complaints()

# Enhanced API endpoints


@app.route('/api/pickups/upcoming')
def upcoming_pickups():
    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        user_id = session['user'].get('user_id')
        if not user_id:
            return jsonify({'error': 'User ID not found'}), 400
        
        pickups = conn.execute('''
            SELECT 
                p.pickup_id,
                p.scheduled_time,
                p.status,
                n.organization_name as ngo_name,
                u.name as collector_name,
                d.food_type
            FROM pickups p
            JOIN donations d ON p.donation_id = d.donation_id
            LEFT JOIN ngos n ON d.ngo_id = n.ngo_id
            LEFT JOIN users u ON p.volunteer_id = u.user_id
            WHERE d.donor_id = ? AND p.status = 'scheduled'
            ORDER BY p.scheduled_time ASC
        ''', (user_id,)).fetchall()
        
        return jsonify([dict(p) for p in pickups])
    finally:
        conn.close()
@app.route('/admin/ngos/<int:ngo_id>')
def view_ngo(ngo_id):
    conn = get_db_connection()
    try:
        ngo = conn.execute('''
            SELECT n.ngo_id,
                   n.organization_name,
                   n.registration_number,
                   n.pan,
                   n.contact_person_name,
                   n.phone,
                   n.certificate_path,
                   n.contact_person_id_path,
                   n.verification_status,
                   n.verified_at,
                   u.name AS user_name,
                   u.email AS user_email,
                   u.city AS city
            FROM ngos n
            JOIN users u ON u.user_id = n.user_id
            WHERE n.ngo_id = ?
        ''', (ngo_id,)).fetchone()
        if not ngo:
            abort(404)
        reviews = conn.execute('''
            SELECT * FROM ngo_verification_reviews
            WHERE ngo_id = ?
            ORDER BY created_at DESC
        ''', (ngo_id,)).fetchall()
        return render_template('admin_view_ngo.html', ngo=ngo, reviews=reviews)
    finally:
        conn.close()


def get_delivery_status(user_id):
    return {
        'status': 'In Progress',
        'location': 'On the way to pickup'
    }
    return render_template('donate_form.html')

from werkzeug.utils import secure_filename
import os

@app.route('/submit_donation', methods=['POST'])
def submit_donation():
    donor_name = request.form['donor_name']
    phone = request.form['phone']
    food_description = request.form['food_description']
    quantity = request.form['quantity']
    expiry_time = request.form['expiry_time']
    pickup_address = request.form['pickup_address']
    ngo_choice = request.form.get('ngo_choice')
    latitude = request.form.get('latitude')
    longitude = request.form.get('longitude')
    food_photo = request.files.get('food_photo')

    photo_filename = None
    if food_photo and food_photo.filename:
        photo_filename = secure_filename(food_photo.filename)
        photo_path = os.path.join(app.config['UPLOAD_FOLDER'], photo_filename)
        food_photo.save(photo_path)

    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO donations (
                donor_id, food_type, quantity, expiry_time, pickup_address, ngo_id, latitude, longitude, photo_path, created_at, status, special_instructions
            ) VALUES (?, ?, ?, ?, ?, 
                (SELECT ngo_id FROM ngos WHERE organization_name = ? LIMIT 1),
                ?, ?, ?, datetime('now'), 'pending', ?
            )
        ''', (
            session['user']['user_id'],
            food_description,
            quantity,
            expiry_time,
            pickup_address,
            ngo_choice if ngo_choice else None,
            latitude,
            longitude,
            photo_filename,
            '',  # special_instructions
        ))
        conn.commit()
        flash('Donation submitted! NGOs will be notified.', 'success')
    except Exception as e:
        flash(f'Error submitting donation: {e}', 'danger')
    finally:
        conn.close()
    return redirect(url_for('donor_dashboard'))

    
    return render_template('schedule_pickup.html')
@app.route('/track_delivery')
def track_delivery():
    delivery_info = get_delivery_status(1)
    return render_template('track_delivery.html', delivery_info=delivery_info)
@app.route('/schedule_pickup', methods=['GET', 'POST'])
def schedule_pickup():
    
    if request.method == 'POST':
        pickup_date = request.form.get('pickup_date')
        pickup_time = request.form.get('pickup_time')
        ngo = request.form.get('ngo')
        notes = request.form.get('special_notes') or ''  # optional field

        # Check for required fields
        if not pickup_date or not pickup_time or not ngo:
            return "Missing required fields", 400  # or render_template('error.html')

        # All good: you can now process or save this data
        print(f"Scheduled on {pickup_date} at {pickup_time} with {ngo}, Notes: {notes}")
        return "Pickup scheduled successfully!"

    return render_template('schedule_pickup.html')

@app.route('/cancel_donation/<int:donation_id>', methods=['POST'])
def cancel_donation(donation_id):
    cancel_donation_by_id(donation_id, 1)
    flash('Donation cancelled.', 'warning')
    return redirect(url_for('donor_dashboard'))


def get_all_donations(user_id):
    return [
        {
            'food_type': 'Dal & Rice',
            'quantity': 8,
            'portions': 20,
            'date': datetime.now(),
            'status': 'Collected',
            'recipient_ngo': 'Robin Hood Army',
            'pickup_time': datetime.now()
        }
    ]

def cancel_donation_by_id(donation_id, user_id):
    print(f"Canceling donation {donation_id} for user {user_id}")

def check_notifications(user_id):
    """Check for new notifications for the user"""
    conn = get_db_connection()
    # Example: Check for new pickups assigned to this donor
    notifications = conn.execute(
        'SELECT * FROM pickups WHERE donor_id = ? AND status = "assigned" AND notified = 0',
        (user_id,)
    ).fetchall()
    conn.close()
    
    if notifications:
        return ["New pickup assigned!"]
    return []

@app.route('/api/notifications')
def get_notifications():
    """API endpoint to get notifications for the current user"""
    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Unauthorized'}), 401

    user_id = session['user'].get('user_id', 1)
    notifications = check_notifications(user_id)
    
    return jsonify({
        'new_notifications': len(notifications),
        'message': notifications[0] if notifications else '',
        'notifications': notifications
    })


@app.route('/donation_history')
def donation_history():
    # Render donation history page
    return render_template('donation_history.html')
@app.route('/api/donor/stats')
def donor_stats():
    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        user_id = session['user']['user_id']
        donations = conn.execute('SELECT * FROM donations WHERE donor_id = ?', (user_id,)).fetchall()
        return jsonify([dict(row) for row in donations])
        
        # Get total donations count
        total_donations = conn.execute('''
            SELECT COUNT(*) FROM donations WHERE donor_id = ?
        ''', (user_id,)).fetchone()[0]
        
        # Get meals provided (sum of portions)
        meals_provided = conn.execute('''
            SELECT COALESCE(SUM(portions), 0) FROM donations 
            WHERE donor_id = ? AND status = 'collected'
        ''', (user_id,)).fetchone()[0]
        
        # Get food saved (sum of quantity)
        food_saved = conn.execute('''
            SELECT COALESCE(SUM(quantity), 0) FROM donations 
            WHERE donor_id = ? AND status = 'collected'
        ''', (user_id,)).fetchone()[0]
        
        # Get active pickups
        active_pickups = conn.execute('''
            SELECT COUNT(*) FROM pickups p
            JOIN donations d ON p.donation_id = d.donation_id
            WHERE d.donor_id = ? AND p.status = 'scheduled'
        ''', (user_id,)).fetchone()[0]
        
        return jsonify({
            'total_donations': total_donations,
            'meals_provided': meals_provided,
            'food_saved_kg': food_saved,
            'active_pickups': active_pickups
        })
    finally:
        conn.close()


@app.route('/api/donations/<int:donation_id>/cancel', methods=['POST'])
def cancel_donation_api(donation_id):
    if 'user' not in session or session['user']['role'] != 'donor':
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    try:
        # Verify the donation belongs to this user
        donor_id = conn.execute('''
            SELECT donor_id FROM donations WHERE donation_id = ?
        ''', (donation_id,)).fetchone()
        
        if not donor_id or donor_id[0] != session['user']['user_id']:
            return jsonify({'error': 'Not authorized to cancel this donation'}), 403
        
        # Update status
        conn.execute('''
            UPDATE donations SET status = 'cancelled' 
            WHERE donation_id = ? AND status = 'pending'
        ''', (donation_id,))
        conn.commit()
        
        return jsonify({'success': True})
    finally:
        conn.close()
@app.route('/logout')
def logout():
    # Clear the session completely
    session.clear()
    
    # Add cache control headers to prevent back-button issues
    response = redirect(url_for('login'))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    
    flash('You have been logged out successfully', 'success')
    return response

@app.route('/about')
def about():
    return render_template('about.html')
@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        message = request.form['message']
        # Save to database or send email here
        print("Received:", name, email, message)  # for now
        return redirect(url_for('thank_you'))  # optional success page
    return render_template('contact.html')
@app.route('/profile')
def profile():
    user = {
        "name": "Bhoomi",
        "email": "bhoomi@example.com",
        "role": "Donor"
    }
    return render_template('profile.html', user=user)

@app.route('/share_location')
def share_location():
    # You can render a template or handle location sharing logic here
    return render_template('share_location.html')

@app.route('/volunteer_dashboard')
def volunteer_dashboard():
    return render_template('volunteer_dashboard.html')

if __name__ == '__main__':
    app.run(debug=True)
# ... existing code ...



@app.route('/admin/toggle_user_status/<int:user_id>', methods=['POST'])
def toggle_user_status(user_id):
    """Toggle user active status - ADMIN ONLY"""
    if 'user' not in session or session['user']['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('home'))
    
    conn = None
    try:
        conn = get_db_connection()
        
        # Get current status
        current_user = conn.execute(
            'SELECT is_active, name FROM users WHERE user_id = ?', 
            (user_id,)
        ).fetchone()
        
        if not current_user:
            flash('User not found.', 'error')
            return redirect(url_for('manage_users'))
        
        # Toggle the status (1 to 0, or 0 to 1)
        new_status = 1 if not current_user['is_active'] else 0
        
        # Update the status in database
        conn.execute(
            'UPDATE users SET is_active = ? WHERE user_id = ?', 
            (new_status, user_id)
        )
        conn.commit()
        
        status_text = "activated" if new_status == 1 else "deactivated"
        flash(f'User {current_user["name"]} has been {status_text}.', 'success')
        
    except Exception as e:
        app.logger.error(f"Error toggling user status for user_id {user_id}: {str(e)}")
        flash('An error occurred while updating user status.', 'error')
    
    finally:
        if conn:
            conn.close()
    
    return redirect(url_for('manage_users'))
@app.route('/admin/users/<int:user_id>/update-role', methods=['POST'])
def update_user_role(user_id):
    if 'user' not in session or session['user']['role'] != 'admin':
        abort(403)
    
    new_role = request.form.get('new_role')
    if not new_role or new_role not in ['donor', 'ngo', 'admin']:
        flash('Invalid role specified', 'error')
        return redirect(url_for('manage_users'))
    
    conn = get_db_connection()
    try:
        # Update the user's role
        conn.execute('''
            UPDATE users 
            SET role = ? 
            WHERE user_id = ?
        ''', (new_role, user_id))
        conn.commit()
        flash(f'User role updated to {new_role} successfully', 'success')
    except sqlite3.Error as e:
        flash(f'Failed to update user role: {str(e)}', 'error')
    finally:
        conn.close()
    return redirect(url_for('manage_users'))

@app.route('/admin/users/<int:user_id>/edit', methods=['GET', 'POST'])
def edit_user(user_id):
    if 'user' not in session or session['user']['role'] != 'admin':
        abort(403)
    
    conn = get_db_connection()
    try:
        if request.method == 'POST':
            name = request.form.get('name')
            phone = request.form.get('phone')
            city = request.form.get('city')
            
            conn.execute('''
                UPDATE users 
                SET name = ?, phone = ?, city = ?
                WHERE user_id = ? AND role != 'admin'
            ''', (name, phone, city, user_id))
            conn.commit()
            flash('User information updated successfully', 'success')
            return redirect(url_for('manage_users'))
        
        # GET request - fetch user data
        user = conn.execute('''
            SELECT u.*, n.organization_name 
            FROM users u 
            LEFT JOIN ngos n ON u.user_id = n.user_id 
            WHERE u.user_id = ?
        ''', (user_id,)).fetchone()
        
        if not user:
            abort(404)
            
        return render_template('admin_edit_user.html', user=user)
    finally:
        conn.close()




@app.errorhandler(404)
def not_found_error(error):
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_error(error):
    return render_template('500.html'), 500

@app.errorhandler(403)
def forbidden_error(error):
    return render_template('403.html'), 403
    
if __name__ == '__main__':
    app.run(debug=True)