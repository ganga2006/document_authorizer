from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
from flask_login import LoginManager, login_user, login_required, logout_user, current_user, UserMixin
import sqlite3, os
from werkzeug.utils import secure_filename
from datetime import datetime

app = Flask(__name__)
app.secret_key = "supersecretkey"
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

DATABASE = 'database.db'

# ----------------------- DATABASE FUNCTIONS -----------------------
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    c = conn.cursor()
    # Users table
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            password TEXT NOT NULL
        )
    ''')
    # Documents table
    c.execute('''
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            file_path TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            member_id INTEGER,
            timestamp TEXT,
            FOREIGN KEY(member_id) REFERENCES users(id)
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# ----------------------- USER LOGIN -----------------------
class User(UserMixin):
    def __init__(self, id_, name, role, password):
        self.id = id_
        self.name = name
        self.role = role
        self.password = password

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    if user:
        return User(user['id'], user['name'], user['role'], user['password'])
    return None

@app.route('/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        name = request.form['name']
        password = request.form['password']
        conn = get_db_connection()
        user = conn.execute("SELECT * FROM users WHERE name=? AND password=?", (name, password)).fetchone()
        conn.close()
        if user:
            user_obj = User(user['id'], user['name'], user['role'], user['password'])
            login_user(user_obj)
            flash("Logged in successfully!", "success")
            if user['role'] == 'admin':
                return redirect(url_for('dashboard_admin'))
            else:
                return redirect(url_for('dashboard_member'))
        else:
            flash("Invalid credentials!", "danger")
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("Logged out!", "info")
    return redirect(url_for('login'))

# ----------------------- MEMBER DASHBOARD -----------------------
@app.route('/member')
@login_required
def dashboard_member():
    if current_user.role != 'member':
        return redirect(url_for('login'))

    conn = get_db_connection()
    documents = conn.execute("SELECT * FROM documents WHERE member_id=?", (current_user.id,)).fetchall()
    conn.close()
    return render_template('dashboard_member.html', documents=documents)

# ----------------------- ADMIN DASHBOARD -----------------------
@app.route('/admin')
@login_required
def dashboard_admin():
    if current_user.role != 'admin':
        return redirect(url_for('login'))

    conn = get_db_connection()
    documents = conn.execute('''
        SELECT documents.*, users.name as member_name 
        FROM documents JOIN users ON documents.member_id = users.id
    ''').fetchall()
    conn.close()
    return render_template('dashboard_admin.html', documents=documents)

# ----------------------- UPLOAD DOCUMENT -----------------------
@app.route('/upload_document', methods=['POST'])
@login_required
def upload_document():
    title = request.form['title']
    description = request.form['description']
    file = request.files['file']

    if file:
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)

        # Admin uploads → auto-authorized, Member uploads → pending
        status = "Authorized" if current_user.role == "admin" else "Pending"

        conn = get_db_connection()
        conn.execute("""
            INSERT INTO documents (title, description, file_path, status, member_id, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            title,
            description,
            filename,
            status,
            current_user.id,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))
        conn.commit()
        conn.close()

        if current_user.role == "admin":
            flash("Document uploaded and auto-authorized ✅", "success")
            return redirect(url_for('dashboard_admin'))
        else:
            flash("Document submitted for authorization ⏳", "info")
            return redirect(url_for('dashboard_member'))

# ----------------------- AUTHORIZE / REJECT -----------------------
@app.route('/authorize/<int:doc_id>')
@login_required
def authorize(doc_id):
    if current_user.role != 'admin':
        return redirect(url_for('login'))
    conn = get_db_connection()
    conn.execute("UPDATE documents SET status='Authorized' WHERE id=?", (doc_id,))
    conn.commit()
    conn.close()
    flash("Document authorized!", "success")
    return redirect(url_for('dashboard_admin'))

@app.route('/reject/<int:doc_id>')
@login_required
def reject(doc_id):
    if current_user.role != 'admin':
        return redirect(url_for('login'))
    conn = get_db_connection()
    conn.execute("UPDATE documents SET status='Rejected' WHERE id=?", (doc_id,))
    conn.commit()
    conn.close()
    flash("Document rejected!", "danger")
    return redirect(url_for('dashboard_admin'))

# ----------------------- DOWNLOAD / PRINT -----------------------
@app.route('/uploads/<filename>')
@login_required
def download_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route("/print/<int:doc_id>")
@login_required
def print_doc(doc_id):
    conn = get_db_connection()
    doc = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    conn.close()

    if doc and doc["status"] == "Authorized":
        # open in browser for printing
        return send_from_directory(app.config['UPLOAD_FOLDER'], doc["file_path"])
    else:
        flash("Document not authorized yet!", "danger")
        if current_user.role == "admin":
            return redirect(url_for("dashboard_admin"))
        else:
            return redirect(url_for("dashboard_member"))

# ----------------------- REGISTER -----------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        password = request.form["password"]

        conn = get_db_connection()
        c = conn.cursor()

        # Count how many users exist
        c.execute("SELECT COUNT(*) FROM users")
        user_count = c.fetchone()[0]

        # If no users exist -> make this one admin
        role = "admin" if user_count == 0 else "member"

        c.execute("INSERT INTO users (name, role, password) VALUES (?, ?, ?)", 
                  (name, role, password))
        conn.commit()
        conn.close()

        flash("Registered successfully! You can now log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route('/all_documents')
@login_required
def all_documents():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        SELECT d.id, d.title, d.description, d.file_path, d.status, u.name AS uploader
        FROM documents d
        JOIN users u ON d.member_id = u.id
    """)
    documents = c.fetchall()
    conn.close()

    return render_template('all_documents.html', documents=documents)

if __name__ == '__main__':
    app.run(debug=True)
