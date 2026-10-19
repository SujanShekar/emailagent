import unittest
from starlette.testclient import TestClient

from app.main import app


class TestAuthAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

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


if __name__ == "__main__":
    unittest.main()
