import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.middleware import RateLimitMiddleware


class MiddlewareTests(unittest.TestCase):
    def test_correlation_id_and_cors_headers(self):
        correlation_id = "be71a4c9-5065-4f36-a1ed-27c60993259c"
        with patch("app.main.create_auth_tables"):
            with TestClient(app) as client:
                with self.assertLogs("app.request", level="INFO") as captured_logs:
                    response = client.get(
                        "/health",
                        headers={"X-Correlation-ID": correlation_id},
                    )
                self.assertEqual(
                    response.headers["X-Correlation-ID"],
                    correlation_id,
                )
                self.assertIn("GET /health status=200", captured_logs.output[0])

                preflight = client.options(
                    "/api/v1/auth/token",
                    headers={
                        "Origin": "http://localhost:5173",
                        "Access-Control-Request-Method": "POST",
                    },
                )
                self.assertEqual(preflight.status_code, 200)
                self.assertEqual(
                    preflight.headers["Access-Control-Allow-Origin"],
                    "http://localhost:5173",
                )

                not_found = client.get(
                    "/missing",
                    headers={"X-Correlation-ID": correlation_id},
                )
                self.assertEqual(not_found.status_code, 404)
                self.assertEqual(
                    not_found.json()["correlation_id"],
                    correlation_id,
                )

    def test_rate_limit_returns_retry_headers(self):
        limited_app = FastAPI()
        limited_app.add_middleware(
            RateLimitMiddleware,
            max_requests=2,
            window_seconds=60,
        )

        @limited_app.get("/items")
        def get_items():
            return []

        with TestClient(limited_app) as client:
            self.assertEqual(client.get("/items").status_code, 200)
            self.assertEqual(client.get("/items").status_code, 200)
            limited_response = client.get("/items")

        self.assertEqual(limited_response.status_code, 429)
        self.assertEqual(limited_response.headers["X-RateLimit-Remaining"], "0")
        self.assertIn("Retry-After", limited_response.headers)


if __name__ == "__main__":
    unittest.main()
