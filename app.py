from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from flask_mail import Mail, Message
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime, timedelta
import sqlite3, os, pytz
from dotenv import load_dotenv

import os
from dotenv import load_dotenv
load_dotenv()
print(os.getenv("MAIL_USERNAME"))
print(os.getenv("MAIL_PASSWORD"))


load_dotenv()

# ----------------------------
# App + Config
# ----------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

# Flask-Mail (using environment variables)
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USE_SSL'] = os.environ.get('MAIL_USE_SSL', 'false').lower() == 'true'
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', 'your_email@gmail.com')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', 'your_app_password')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER', app.config['MAIL_USERNAME'])
mail = Mail(app)

DB_PATH = "data.db"
IST = pytz.timezone("Asia/Kolkata")

# ----------------------------
# DB Helpers
# ----------------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            price REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ----------------------------
# Auth Utilities
# ----------------------------
def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper

def current_user():
    if 'user_id' not in session:
        return None
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],))
    user = c.fetchone()
    conn.close()
    return user

# ----------------------------
# Routes: Auth
# ----------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if not username or not email or not password:
            flash("All fields are required.", "danger")
            return redirect(url_for("register"))

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT id FROM users WHERE email = ?", (email,))
        exists = c.fetchone()
        if exists:
            conn.close()
            flash("Email already registered. Please log in.", "warning")
            return redirect(url_for("login"))

        password_hash = generate_password_hash(password)
        c.execute("INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                  (username, email, password_hash))
        conn.commit()
        conn.close()
        flash("Registration successful! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE email = ?", (email,))
        user = c.fetchone()
        conn.close()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return redirect(url_for("login"))

        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["email"] = user["email"]
        flash("Logged in successfully.", "success")
        return redirect(url_for("index"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("login"))

# ----------------------------
# Routes: Items (Dashboard)
# ----------------------------
@app.route("/", methods=["GET", "POST"])
@login_required
def index():
    user = current_user()
    if request.method == "POST":
        product = request.form["product"].strip()
        expiry = request.form["expiry"]
        price_str = request.form.get("price", "0").strip()
        try:
            price = float(price_str)
        except:
            price = 0.0

        if not product or not expiry:
            flash("Product and Expiry date are required.", "danger")
            return redirect(url_for("index"))

        try:
            datetime.strptime(expiry, "%Y-%m-%d")
        except ValueError:
            flash("Invalid date format.", "danger")
            return redirect(url_for("index"))

        conn = get_db()
        c = conn.cursor()
        c.execute("""
            INSERT INTO items (user_id, product, expiry_date, price)
            VALUES (?, ?, ?, ?)
        """, (user["id"], product, expiry, price))
        conn.commit()
        conn.close()
        flash("Item added.", "success")
        return redirect(url_for("index"))

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM items WHERE user_id = ? ORDER BY expiry_date ASC", (user["id"],))
    rows = c.fetchall()
    conn.close()

    today = datetime.now().date()
    data = []
    for r in rows:
        expiry_date = datetime.strptime(r["expiry_date"], "%Y-%m-%d").date()
        days_left = (expiry_date - today).days
        if days_left > 5:
            row_class = "table-success"
        elif 2 <= days_left <= 5:
            row_class = "table-warning"
        else:
            row_class = "table-danger"

        data.append({
            "id": r["id"],
            "product": r["product"],
            "expiry": r["expiry_date"],
            "price": r["price"],
            "days_left": days_left,
            "row_class": row_class
        })

    return render_template("index.html", data=data, username=user["username"])




@app.route("/delete/<int:item_id>")
@login_required
def delete(item_id):
    user = current_user()
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM items WHERE id = ? AND user_id = ?", (item_id, user["id"]))
    conn.commit()
    conn.close()
    flash("Item deleted.", "info")
    return redirect(url_for("index"))

# ----------------------------
# Email Reminders
# ----------------------------
def send_reminder_emails():
    try:
        now_ist = datetime.now(IST)
        today = now_ist.date()
        tomorrow = today + timedelta(days=1)

        conn = get_db()
        c = conn.cursor()
        c.execute("""
            SELECT u.id as user_id, u.email, u.username,
                   i.product, i.expiry_date
            FROM items i
            JOIN users u ON i.user_id = u.id
            ORDER BY u.id, i.expiry_date
        """)
        rows = c.fetchall()
        conn.close()

        by_user = {}
        for r in rows:
            uid = r["user_id"]
            by_user.setdefault(uid, {
                "email": r["email"],
                "username": r["username"],
                "today": [],
                "tomorrow": [],
                "overdue": []
            })
            exp = datetime.strptime(r["expiry_date"], "%Y-%m-%d").date()
            if exp < today:
                by_user[uid]["overdue"].append((r["product"], exp))
            elif exp == today:
                by_user[uid]["today"].append((r["product"], exp))
            elif exp == tomorrow:
                by_user[uid]["tomorrow"].append((r["product"], exp))

        for uid, info in by_user.items():
            sections = []
            if info["overdue"]:
                sections.append("Overdue:\n" + "\n".join([f"• {p} (expired {d})" for p, d in info["overdue"]]))
            if info["today"]:
                sections.append("Expiring Today:\n" + "\n".join([f"• {p} ({d})" for p, d in info["today"]]))
            if info["tomorrow"]:
                sections.append("Expiring Tomorrow:\n" + "\n".join([f"• {p} ({d})" for p, d in info["tomorrow"]]))

            if not sections:
                continue

            body = f"Hi {info['username']},\n\nHere are your expiry alerts:\n\n"
            body += "\n\n".join(sections)
            body += "\n\n— Food Expiry Tracker"

            msg = Message(
                subject="🔔 Expiry Reminder",
                recipients=[info["email"]],
                body=body
            )
            try:
                mail.send(msg)
            except Exception as e:
                print("Email send failed:", e)

    except Exception as e:
        print("Reminder job error:", e)

# ----------------------------
# Scheduler (runs daily at 09:00 IST)
# ----------------------------
scheduler = BackgroundScheduler(timezone=IST)
scheduler.add_job(send_reminder_emails, CronTrigger(hour=9, minute=0))
scheduler.start()
with app.app_context():
    from flask_mail import Message
    msg = Message("Test Mail", recipients=[os.getenv("MAIL_USERNAME")])
    msg.body = "This is a test from Flask Expiry Tracker."
    mail.send(msg)

@app.route("/test-mail")
def test_mail():
    from flask_mail import Message
    msg = Message(
        subject="Test Email from Expiry Tracker",
        recipients=[os.getenv("MAIL_USERNAME")],  # send to your own email
        body="✅ This is a test email. If you see this, your mail setup works!"
    )
    try:
        mail.send(msg)
        return "✅ Test email sent successfully!"
    except Exception as e:
        return f"❌ Error: {e}"



# ----------------------------
# Run
# ----------------------------
if __name__ == "__main__":
    app.run(debug=True)



