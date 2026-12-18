import os
import sqlite3
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session
import mysql.connector
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "development-secret-key-12345")

USE_SQLITE = os.getenv("USE_SQLITE", "false").lower() in ("true", "1", "yes")
_sqlite_fallback_active = False
_db_initialized = False


class SQLiteCursorWrapper:
    """Wraps SQLite cursor to accept MySQL-style %s placeholders and return dicts."""
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, query, params=None):
        sqlite_query = query.replace("%s", "?")
        if params is not None:
            return self._cursor.execute(sqlite_query, params)
        return self._cursor.execute(sqlite_query)

    def fetchall(self):
        rows = self._cursor.fetchall()
        return [dict(row) for row in rows]

    def fetchone(self):
        row = self._cursor.fetchone()
        return dict(row) if row else None

    def close(self):
        self._cursor.close()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class SQLiteConnectionWrapper:
    """Wraps SQLite connection to provide MySQL-compatible interface."""
    def __init__(self, conn):
        self._conn = conn
        self._conn.row_factory = sqlite3.Row

    def cursor(self, dictionary=False):
        return SQLiteCursorWrapper(self._conn.cursor())

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def get_db_connection():
    """Connect to MySQL if reachable, otherwise fall back to local SQLite database."""
    global _sqlite_fallback_active

    if USE_SQLITE or _sqlite_fallback_active:
        conn = sqlite3.connect(os.getenv("SQLITE_DB", "taskdb.sqlite"))
        return SQLiteConnectionWrapper(conn)

    try:
        return mysql.connector.connect(
            host=os.getenv("DB_HOST", "db"),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", "root123"),
            database=os.getenv("DB_NAME", "taskdb"),
            port=int(os.getenv("DB_PORT", "3306")),
            ssl_disabled=os.getenv("DB_SSL", "false").lower() == "true",
            connection_timeout=3
        )
    except Exception as err:
        print(f"[INFO] MySQL connection failed ({err}). Falling back to local SQLite.")
        _sqlite_fallback_active = True
        conn = sqlite3.connect(os.getenv("SQLITE_DB", "taskdb.sqlite"))
        return SQLiteConnectionWrapper(conn)


def initialize_database():
    """Create tables automatically on application startup."""
    connection = get_db_connection()
    cursor = connection.cursor()

    is_sqlite = isinstance(connection, SQLiteConnectionWrapper)

    if is_sqlite:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username VARCHAR(50) NOT NULL UNIQUE,
                email VARCHAR(100) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NULL,
                title VARCHAR(200) NOT NULL,
                description TEXT,
                priority VARCHAR(20) DEFAULT 'Medium',
                status VARCHAR(20) DEFAULT 'Pending',
                due_date DATE NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        # Safe migration if table existed without user_id column
        try:
            cursor.execute("ALTER TABLE tasks ADD COLUMN user_id INTEGER NULL")
        except Exception:
            pass
    else:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(50) NOT NULL UNIQUE,
                email VARCHAR(100) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NULL,
                title VARCHAR(200) NOT NULL,
                description TEXT,
                priority VARCHAR(20) DEFAULT 'Medium',
                status VARCHAR(20) DEFAULT 'Pending',
                due_date DATE NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        try:
            cursor.execute("ALTER TABLE tasks ADD COLUMN user_id INT NULL")
        except Exception:
            pass

    connection.commit()
    cursor.close()
    connection.close()
    global _db_initialized
    _db_initialized = True


@app.before_request
def ensure_db_initialized():
    """Ensure database tables exist when running under WSGI servers like Gunicorn."""
    if not _db_initialized:
        initialize_database()


def login_required(f):
    """Decorator to require login on protected routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in to access your tasks.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


# ---------------- AUTHENTICATION ROUTES ----------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not password:
            flash("All fields are required!", "error")
            return render_template("register.html", username=username, email=email)

        if len(username) < 3:
            flash("Username must be at least 3 characters long.", "error")
            return render_template("register.html", username=username, email=email)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "error")
            return render_template("register.html", username=username, email=email)

        if password != confirm_password:
            flash("Passwords do not match!", "error")
            return render_template("register.html", username=username, email=email)

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("SELECT id FROM users WHERE username = %s OR email = %s", (username, email))
        existing_user = cursor.fetchone()

        if existing_user:
            cursor.close()
            connection.close()
            flash("Username or email is already registered.", "error")
            return render_template("register.html", username=username, email=email)

        password_hash = generate_password_hash(password)
        cursor.execute("""
            INSERT INTO users (username, email, password_hash)
            VALUES (%s, %s, %s)
        """, (username, email, password_hash))

        connection.commit()
        cursor.close()
        connection.close()

        flash("Registration successful! Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        login_input = request.form.get("login_input", "").strip()
        password = request.form.get("password", "")

        if not login_input or not password:
            flash("Please enter both username/email and password.", "error")
            return render_template("login.html", login_input=login_input)

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT * FROM users WHERE username = %s OR email = %s
        """, (login_input, login_input.lower()))
        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["email"] = user["email"]
            flash(f"Welcome back, {user['username']}!", "success")
            return redirect(url_for("index"))
        else:
            flash("Invalid username/email or password.", "error")
            return render_template("login.html", login_input=login_input)

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not new_password:
            flash("All fields are required!", "error")
            return render_template("forgot_password.html", username=username, email=email)

        if len(new_password) < 6:
            flash("New password must be at least 6 characters long.", "error")
            return render_template("forgot_password.html", username=username, email=email)

        if new_password != confirm_password:
            flash("Passwords do not match!", "error")
            return render_template("forgot_password.html", username=username, email=email)

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT id FROM users WHERE username = %s AND email = %s",
            (username, email)
        )
        user = cursor.fetchone()

        if not user:
            cursor.close()
            connection.close()
            flash("No matching account found for that username and email.", "error")
            return render_template("forgot_password.html", username=username, email=email)

        new_hash = generate_password_hash(new_password)
        cursor.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (new_hash, user["id"])
        )
        connection.commit()
        cursor.close()
        connection.close()

        flash("Password reset successful! Please sign in with your new password.", "success")
        return redirect(url_for("login"))

    return render_template("forgot_password.html")


# ---------------- TASK ROUTES ----------------

# READ & DASHBOARD: Display tasks with search, filter, and statistics
@app.route("/")
@login_required
def index():
    user_id = session["user_id"]
    search_query = request.args.get("q", "").strip()
    priority_filter = request.args.get("priority", "All")
    status_filter = request.args.get("status", "All")

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Calculate statistics for the current user
    cursor.execute("SELECT * FROM tasks WHERE user_id = %s", (user_id,))
    all_user_tasks = cursor.fetchall()

    today = date.today()
    total_count = len(all_user_tasks)
    completed_count = 0
    pending_count = 0
    overdue_count = 0

    for t in all_user_tasks:
        if t["status"] == "Completed":
            completed_count += 1
        else:
            pending_count += 1
            if t["due_date"]:
                # Convert string to date if needed
                due = t["due_date"]
                if isinstance(due, str):
                    try:
                        due = datetime.strptime(due[:10], "%Y-%m-%d").date()
                    except Exception:
                        due = None
                if due and due < today:
                    overdue_count += 1

    stats = {
        "total": total_count,
        "completed": completed_count,
        "pending": pending_count,
        "overdue": overdue_count
    }

    # Filtered query for the task list with pagination
    per_page = 6
    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    where_clause = " WHERE user_id = %s"
    params = [user_id]

    if search_query:
        where_clause += " AND (title LIKE %s OR description LIKE %s)"
        params.extend([f"%{search_query}%", f"%{search_query}%"])

    if priority_filter in ["Low", "Medium", "High"]:
        where_clause += " AND priority = %s"
        params.append(priority_filter)

    if status_filter in ["Pending", "Completed"]:
        where_clause += " AND status = %s"
        params.append(status_filter)

    cursor.execute(f"SELECT COUNT(*) AS total FROM tasks{where_clause}", tuple(params))
    total_filtered = cursor.fetchone()["total"]
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    if page > total_pages:
        page = total_pages
    offset = (page - 1) * per_page

    query = f"SELECT * FROM tasks{where_clause} ORDER BY id DESC LIMIT %s OFFSET %s"
    cursor.execute(query, tuple(params + [per_page, offset]))
    tasks = cursor.fetchall()

    # Annotate tasks with overdue and due-soon status for deadline reminders
    for t in tasks:
        t["is_overdue"] = False
        t["is_due_soon"] = False
        if t["status"] == "Pending" and t["due_date"]:
            due = t["due_date"]
            if isinstance(due, str):
                try:
                    due = datetime.strptime(due[:10], "%Y-%m-%d").date()
                except Exception:
                    due = None
            if due:
                days_left = (due - today).days
                if days_left < 0:
                    t["is_overdue"] = True
                elif days_left <= 2:
                    t["is_due_soon"] = True

    cursor.close()
    connection.close()

    return render_template(
        "index.html",
        tasks=tasks,
        stats=stats,
        search_query=search_query,
        priority_filter=priority_filter,
        status_filter=status_filter,
        page=page,
        total_pages=total_pages,
        total_filtered=total_filtered
    )


# CREATE: Add a task for the logged-in user
@app.route("/add", methods=["POST"])
@login_required
def add_task():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    priority = request.form.get("priority", "Medium")
    due_date = request.form.get("due_date") or None

    if not title:
        flash("Task title is required!", "error")
        return redirect(url_for("index"))

    if priority not in ["Low", "Medium", "High"]:
        priority = "Medium"

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO tasks (user_id, title, description, priority, due_date)
        VALUES (%s, %s, %s, %s, %s)
    """, (session["user_id"], title, description, priority, due_date))

    connection.commit()
    cursor.close()
    connection.close()

    flash("Task added successfully!", "success")
    return redirect(url_for("index"))


# UPDATE: Edit a task owned by the logged-in user
@app.route("/edit/<int:task_id>", methods=["GET", "POST"])
@login_required
def edit_task(task_id):
    user_id = session["user_id"]
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Fetch task and confirm ownership
    cursor.execute("SELECT * FROM tasks WHERE id = %s AND user_id = %s", (task_id, user_id))
    task = cursor.fetchone()

    if task is None:
        cursor.close()
        connection.close()
        return "Task not found", 404

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        priority = request.form.get("priority", "Medium")
        status = request.form.get("status", "Pending")
        due_date = request.form.get("due_date") or None

        if not title:
            flash("Task title is required!", "error")
            cursor.close()
            connection.close()
            return render_template("edit.html", task=task)

        if priority not in ["Low", "Medium", "High"]:
            priority = "Medium"

        if status not in ["Pending", "Completed"]:
            status = "Pending"

        cursor.execute("""
            UPDATE tasks
            SET title=%s, description=%s, priority=%s,
                status=%s, due_date=%s
            WHERE id=%s AND user_id=%s
        """, (title, description, priority, status, due_date, task_id, user_id))

        connection.commit()
        cursor.close()
        connection.close()

        flash("Task updated successfully!", "success")
        return redirect(url_for("index"))

    cursor.close()
    connection.close()
    return render_template("edit.html", task=task)


# DELETE: Remove a task owned by the logged-in user
@app.route("/delete/<int:task_id>", methods=["POST"])
@login_required
def delete_task(task_id):
    user_id = session["user_id"]
    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("DELETE FROM tasks WHERE id = %s AND user_id = %s", (task_id, user_id))
    deleted_rows = cursor.rowcount
    connection.commit()

    cursor.close()
    connection.close()

    if deleted_rows == 0:
        return "Task not found", 404

    flash("Task deleted successfully!", "success")
    return redirect(url_for("index"))


# Run application
if __name__ == "__main__":
    initialize_database()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=False)
