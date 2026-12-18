# Task Management System

A full-stack **Task Management System** built with **Flask**, **MySQL** (with automatic local SQLite fallback), and **Docker**, featuring user authentication, personal task dashboards, search/filtering, deadline reminders, and pagination.

## Features

- **User Authentication**: Sign up, sign in, sign out, and password reset (`/forgot-password`) using `werkzeug.security` password hashing and Flask sessions.
- **User-Specific Tasks**: Strict data isolation (`user_id` foreign key) so each user only views, edits, and deletes their own tasks.
- **Full CRUD**: Create, read, update, and delete tasks with title, description, priority (`Low`, `Medium`, `High`), status (`Pending`, `Completed`), and due date.
- **Dashboard Statistics**: Real-time summary cards for Total, Pending, Completed, and Overdue tasks.
- **Search & Filtering**: Search by title or description, and filter by priority and status.
- **Deadline Reminders**: Automatic `Overdue` and `Due Soon` (within 2 days) badges on pending tasks.
- **Pagination**: 6 tasks per page with filter-preserving navigation.
- **Containerized & Cloud-Ready**: Includes `Dockerfile`, `docker-compose.yml` (Flask + MySQL 8.0), and Gunicorn support for Render + TiDB Cloud.

## Project Structure

```text
task-management-system/
├── app.py                  # Flask application & routes
├── database.sql            # MySQL schema (users & tasks)
├── requirements.txt        # Python dependencies
├── Dockerfile              # Production container image (Gunicorn)
├── docker-compose.yml      # Local multi-container setup (Flask + MySQL 8.0)
├── .env.example            # Environment variable template
├── .dockerignore
├── .gitignore
├── test_app.py             # Automated unit & integration tests
├── templates/
│   ├── index.html          # Main dashboard, stats, filters, task list
│   ├── edit.html           # Edit task page
│   ├── login.html          # Sign in page
│   ├── register.html       # Sign up page
│   └── forgot_password.html# Password reset page
└── static/
    └── style.css           # Responsive UI styling
```

## Quick Start (Local)

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and update values if needed.
3. Run the application:
   ```bash
   python app.py
   ```
   *(If MySQL is not running locally, the app automatically falls back to a local SQLite database `taskdb.sqlite`.)*
4. Open `http://127.0.0.1:5000` in your browser.

## Run with Docker Compose

```bash
docker compose up --build
```
The app will be available at `http://127.0.0.1:5000` backed by MySQL 8.0.

## Run Tests

```bash
python test_app.py -v
```

## Cloud Deployment (TiDB Cloud + Render)

1. Create a free Serverless cluster on **TiDB Cloud** and run `database.sql` (or let `app.py` auto-create tables on first request).
2. Deploy this repository on **Render** as a Web Service (Docker runtime) with the following environment variables:
   - `DB_HOST`
   - `DB_PORT` (e.g. `4000` for TiDB Cloud)
   - `DB_USER`
   - `DB_PASSWORD`
   - `DB_NAME` (`taskdb`)
   - `DB_SSL=false`
   - `SECRET_KEY` (strong random string)
