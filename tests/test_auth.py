import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_session
from app.main import app
from app.models import APIKey, Base, User


class AuthenticationFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(
            self.engine,
            tables=[User.__table__, APIKey.__table__],
        )
        self.secret_patch = patch(
            "app.security.JWT_SECRET_KEY",
            "test-only-secret-key-with-at-least-32-chars",
        )
        self.secret_patch.start()

        def override_session():
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        self.table_creation_patch = patch("app.main.create_auth_tables")
        self.table_creation_patch.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.table_creation_patch.stop()
        app.dependency_overrides.clear()
        self.secret_patch.stop()
        self.engine.dispose()

    def register(self, username: str = "learner") -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "test-password-123"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def login(self, scope: str = "") -> dict:
        response = self.client.post(
            "/api/v1/auth/token",
            data={
                "username": "learner",
                "password": "test-password-123",
                "scope": scope,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_password_storage_refresh_rotation_and_api_key_scopes(self):
        privilege_escalation = self.client.post(
            "/api/v1/auth/register",
            json={
                "username": "attacker",
                "password": "test-password-123",
                "role": "admin",
            },
        )
        self.assertEqual(privilege_escalation.status_code, 422)

        user = self.register()
        self.assertEqual(user["role"], "user")
        with Session(self.engine) as session:
            saved_user = session.get(User, user["id"])
            self.assertNotEqual(saved_user.hashed_password, "test-password-123")

        wrong_password = self.client.post(
            "/api/v1/auth/token",
            data={"username": "learner", "password": "wrong-password"},
        )
        self.assertEqual(wrong_password.status_code, 401)

        tokens = self.login("products:read")
        access_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=access_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete("/api/v1/products/1", headers=access_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/auth/users/{user['id']}/role",
                headers=access_headers,
                json={"role": "admin"},
            ).status_code,
            403,
        )

        key_response = self.client.post(
            "/api/v1/auth/api-keys",
            headers=access_headers,
            json={"name": "read-only key", "scopes": ["products:read"]},
        )
        self.assertEqual(key_response.status_code, 201, key_response.text)
        api_key = key_response.json()["api_key"]
        key_headers = {"X-API-Key": api_key}
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=key_headers).status_code,
            200,
        )

        key_id = key_response.json()["id"]
        self.assertEqual(
            self.client.delete(
                f"/api/v1/auth/api-keys/{key_id}",
                headers=access_headers,
            ).status_code,
            204,
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/me", headers=key_headers).status_code,
            401,
        )

        refresh_response = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )
        self.assertEqual(refresh_response.status_code, 200, refresh_response.text)
        rotated_tokens = refresh_response.json()
        self.assertNotEqual(rotated_tokens["refresh_token"], tokens["refresh_token"])
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": tokens["refresh_token"]},
            ).status_code,
            401,
        )

        self.assertEqual(
            self.client.post(
                "/api/v1/auth/logout",
                json={"refresh_token": rotated_tokens["refresh_token"]},
            ).status_code,
            204,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": rotated_tokens["refresh_token"]},
            ).status_code,
            401,
        )

    def test_admin_scope_can_update_a_user_role(self):
        admin = self.register("admin")
        member = self.register("member")
        with Session(self.engine) as session:
            admin_user = session.get(User, admin["id"])
            admin_user.role = "admin"
            session.commit()

        login_response = self.client.post(
            "/api/v1/auth/token",
            data={
                "username": "admin",
                "password": "test-password-123",
                "scope": "users:manage",
            },
        )
        self.assertEqual(login_response.status_code, 200, login_response.text)
        headers = {
            "Authorization": f"Bearer {login_response.json()['access_token']}"
        }
        response = self.client.patch(
            f"/api/v1/auth/users/{member['id']}/role",
            headers=headers,
            json={"role": "admin"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["role"], "admin")

    def test_duplicate_registration_returns_custom_conflict_error(self):
        self.register()
        response = self.client.post(
            "/api/v1/auth/register",
            json={"username": "learner", "password": "test-password-123"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "Username is already registered")
        self.assertIn("correlation_id", response.json())


if __name__ == "__main__":
    unittest.main()
