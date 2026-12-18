import unittest
import os
import tempfile
from datetime import date, timedelta
import app as flask_app


class TaskManagementSystemAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Configure app to use a temporary SQLite database for testing
        cls.db_fd, cls.db_path = tempfile.mkstemp(suffix=".sqlite")
        os.environ["USE_SQLITE"] = "true"
        os.environ["SQLITE_DB"] = cls.db_path
        flask_app.USE_SQLITE = True
        flask_app.app.config["TESTING"] = True
        flask_app.app.config["WTF_CSRF_ENABLED"] = False

        # Initialize schema
        flask_app.initialize_database()

    @classmethod
    def tearDownClass(cls):
        os.close(cls.db_fd)
        if os.path.exists(cls.db_path):
            os.remove(cls.db_path)

    def setUp(self):
        self.client = flask_app.app.test_client()

    def test_01_unauthenticated_redirect(self):
        """Unauthenticated user accessing protected routes is redirected to login."""
        response = self.client.get("/", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_02_register_validation(self):
        """Registration fails on short password or mismatched passwords."""
        # Short password
        resp = self.client.post("/register", data={
            "username": "alice",
            "email": "alice@example.com",
            "password": "123",
            "confirm_password": "123"
        }, follow_redirects=True)
        self.assertIn(b"Password must be at least 6 characters long", resp.data)

        # Mismatched passwords
        resp2 = self.client.post("/register", data={
            "username": "alice",
            "email": "alice@example.com",
            "password": "password123",
            "confirm_password": "password456"
        }, follow_redirects=True)
        self.assertIn(b"Passwords do not match!", resp2.data)

    def test_03_register_success(self):
        """User registration succeeds with valid credentials."""
        resp = self.client.post("/register", data={
            "username": "alice",
            "email": "alice@example.com",
            "password": "password123",
            "confirm_password": "password123"
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Registration successful! Please sign in.", resp.data)

    def test_04_duplicate_registration(self):
        """Registering with existing username or email is rejected."""
        resp = self.client.post("/register", data={
            "username": "alice",
            "email": "another@example.com",
            "password": "password123",
            "confirm_password": "password123"
        }, follow_redirects=True)
        self.assertIn(b"Username or email is already registered.", resp.data)

    def test_05_login_invalid(self):
        """Login with wrong credentials fails."""
        resp = self.client.post("/login", data={
            "login_input": "alice",
            "password": "wrongpassword"
        }, follow_redirects=True)
        self.assertIn(b"Invalid username/email or password.", resp.data)

    def test_06_login_success(self):
        """Login with valid credentials redirects to dashboard."""
        resp = self.client.post("/login", data={
            "login_input": "alice",
            "password": "password123"
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Welcome back, alice!", resp.data)
        self.assertIn(b"Task Manager", resp.data)

    def test_07_add_task_and_dashboard_stats(self):
        """Logged-in user can add tasks and dashboard computes accurate stats."""
        # Log in as alice
        self.client.post("/login", data={"login_input": "alice", "password": "password123"})

        yesterday = (date.today() - timedelta(days=2)).strftime("%Y-%m-%d")
        next_week = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")

        # Task 1: Overdue pending task
        self.client.post("/add", data={
            "title": "Fix critical production bug",
            "description": "Resolve memory leak in Docker container",
            "priority": "High",
            "due_date": yesterday
        }, follow_redirects=True)

        # Task 2: Normal pending task
        self.client.post("/add", data={
            "title": "Write documentation",
            "description": "Document API endpoints and architecture",
            "priority": "Medium",
            "due_date": next_week
        }, follow_redirects=True)

        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Fix critical production bug", resp.data)
        self.assertIn(b"Write documentation", resp.data)
        self.assertIn(b"Overdue", resp.data)

    def test_08_search_and_filter(self):
        """Search and priority/status filtering work properly."""
        self.client.post("/login", data={"login_input": "alice", "password": "password123"})

        # Search for "production"
        resp = self.client.get("/?q=production")
        self.assertIn(b"Fix critical production bug", resp.data)
        self.assertNotIn(b"Write documentation", resp.data)

        # Filter by Priority "Medium"
        resp2 = self.client.get("/?priority=Medium")
        self.assertIn(b"Write documentation", resp2.data)
        self.assertNotIn(b"Fix critical production bug", resp2.data)

    def test_09_user_isolation(self):
        """Tasks are strictly private: User B cannot see, edit, or delete User A's tasks."""
        # Register and log in as Bob
        self.client.post("/register", data={
            "username": "bob",
            "email": "bob@example.com",
            "password": "password123",
            "confirm_password": "password123"
        })
        self.client.post("/login", data={"login_input": "bob", "password": "password123"})

        # Bob's dashboard should have 0 tasks
        resp = self.client.get("/")
        self.assertNotIn(b"Fix critical production bug", resp.data)
        self.assertNotIn(b"Write documentation", resp.data)
        self.assertIn(b"No tasks found.", resp.data)

        # Bob attempts to edit Alice's task (ID 1)
        resp_edit = self.client.get("/edit/1")
        self.assertEqual(resp_edit.status_code, 404)

        # Bob attempts to delete Alice's task (ID 1)
        resp_delete = self.client.post("/delete/1")
        self.assertEqual(resp_delete.status_code, 404)

        # Log out Bob and verify Alice's task is still intact
        self.client.get("/logout")
        self.client.post("/login", data={"login_input": "alice", "password": "password123"})
        resp_alice = self.client.get("/")
        self.assertIn(b"Fix critical production bug", resp_alice.data)

    def test_10_logout(self):
        """Logging out terminates session."""
        self.client.post("/login", data={"login_input": "alice", "password": "password123"})
        resp = self.client.get("/logout", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"You have been signed out.", resp.data)

        # Now accessing / redirects to /login
        resp2 = self.client.get("/", follow_redirects=False)
        self.assertEqual(resp2.status_code, 302)

    def test_11_forgot_password(self):
        """User can reset password with matching username & email and sign in with new password."""
        # Non-matching email fails
        resp_fail = self.client.post("/forgot-password", data={
            "username": "alice",
            "email": "wrong@example.com",
            "new_password": "newpassword123",
            "confirm_password": "newpassword123"
        }, follow_redirects=True)
        self.assertIn(b"No matching account found", resp_fail.data)

        # Matching username and email succeeds
        resp_ok = self.client.post("/forgot-password", data={
            "username": "alice",
            "email": "alice@example.com",
            "new_password": "newpassword123",
            "confirm_password": "newpassword123"
        }, follow_redirects=True)
        self.assertEqual(resp_ok.status_code, 200)
        self.assertIn(b"Password reset successful!", resp_ok.data)

        # Login with new password succeeds
        resp_login = self.client.post("/login", data={
            "login_input": "alice",
            "password": "newpassword123"
        }, follow_redirects=True)
        self.assertIn(b"Welcome back, alice!", resp_login.data)

    def test_12_pagination(self):
        """Dashboard paginates tasks at 6 per page."""
        self.client.post("/login", data={"login_input": "bob", "password": "password123"})
        # Add 7 tasks for bob
        for i in range(1, 8):
            self.client.post("/add", data={
                "title": f"Paginated Task {i}",
                "priority": "Low"
            })

        resp_p1 = self.client.get("/?page=1")
        self.assertEqual(resp_p1.status_code, 200)
        self.assertIn(b"Page 1 of 2", resp_p1.data)
        self.assertIn(b"Paginated Task 7", resp_p1.data)
        self.assertNotIn(b"Paginated Task 1", resp_p1.data)

        resp_p2 = self.client.get("/?page=2")
        self.assertEqual(resp_p2.status_code, 200)
        self.assertIn(b"Page 2 of 2", resp_p2.data)
        self.assertIn(b"Paginated Task 1", resp_p2.data)


if __name__ == "__main__":
    unittest.main()
