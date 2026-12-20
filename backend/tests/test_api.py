import unittest
from starlette.testclient import TestClient

from app.main import app
from app.db.connection import get_db
from app.db.schema import init_db


class TestAPIAndDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.client = TestClient(app, headers={"X-Requested-With": "EmailAgent"})

    def test_health_check(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")

    def test_credentials_check_endpoint(self):
        response = self.client.get("/api/auth/credentials")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("configured", data)

    def test_google_status_endpoint(self):
        response = self.client.get("/api/auth/google/status")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("authenticated", data)
        self.assertIn("status", data)

    def test_sync_status_endpoint(self):
        response = self.client.get("/api/sync/status")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("activity", data)
        self.assertIn("backfill_status", data)
        self.assertIn("candidate_count", data)
        self.assertIn("progress_message", data)

    def test_sync_candidates_endpoint(self):
        response = self.client.get("/api/sync/candidates")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total", data)
        self.assertIn("items", data)

    def test_database_tables_exist(self):
        with get_db() as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
            required = ["transactions", "merchants", "recurring", "corrections", "budgets", "sync_state", "audit_log", "candidate_emails"]
            for req in required:
                self.assertIn(req, tables, f"Table {req} must exist in encrypted DB")

    def test_csrf_header_protection(self):
        # Without X-Requested-With header, internal /api routes must be blocked with 403
        unprotected_client = TestClient(app)
        response = unprotected_client.get("/api/parse/stats")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Forbidden", response.json()["detail"])

    def test_query_param_validation_bounds(self):
        # Exceeding max limit (le=1000) must be rejected with 422
        response = self.client.get("/api/parse/transactions?limit=5000")
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
