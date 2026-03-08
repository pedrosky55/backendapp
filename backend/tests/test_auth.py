import pytest
import requests

class TestAuth:
    """Authentication endpoint tests: register and login"""

    def test_register_new_employee(self, api_client, base_url, test_employee_data):
        """Test employee registration with all required fields"""
        response = api_client.post(
            f"{base_url}/api/auth/register",
            json=test_employee_data
        )
        assert response.status_code == 200, f"Registration failed: {response.text}"

        data = response.json()
        assert "token" in data, "Token not in response"
        assert "employee" in data, "Employee not in response"
        assert data["employee"]["name"] == test_employee_data["name"]
        assert data["employee"]["username"] == test_employee_data["username"]
        assert data["employee"]["role"] == test_employee_data["role"]
        assert "id" in data["employee"]
        print(f"✓ Employee registered: {data['employee']['id']}")

    def test_register_duplicate_username(self, api_client, base_url, existing_employee_credentials):
        """Test that duplicate username registration fails"""
        response = api_client.post(
            f"{base_url}/api/auth/register",
            json={
                "name": "Test Duplicate",
                "username": existing_employee_credentials["username"],
                "password": "password123",
                "role": "mecanico"
            }
        )
        assert response.status_code == 400, "Should fail with duplicate username"
        assert "ya existe" in response.json().get("detail", "").lower()
        print("✓ Duplicate username rejected correctly")

    def test_login_existing_employee(self, api_client, base_url, existing_employee_credentials):
        """Test login with existing credentials (juan/1234)"""
        response = api_client.post(
            f"{base_url}/api/auth/login",
            json=existing_employee_credentials
        )
        assert response.status_code == 200, f"Login failed: {response.text}"

        data = response.json()
        assert "token" in data, "Token not in response"
        assert "employee" in data, "Employee not in response"
        assert data["employee"]["username"] == existing_employee_credentials["username"]
        print(f"✓ Login successful: {data['employee']['name']}")

    def test_login_invalid_credentials(self, api_client, base_url):
        """Test login with invalid credentials"""
        response = api_client.post(
            f"{base_url}/api/auth/login",
            json={"username": "nonexistent", "password": "wrongpass"}
        )
        assert response.status_code == 401, "Should fail with invalid credentials"
        assert "incorrectas" in response.json().get("detail", "").lower()
        print("✓ Invalid credentials rejected correctly")

    def test_register_with_different_roles(self, api_client, base_url):
        """Test registration with different role types"""
        roles = ["mecanico", "chapista", "pintor", "jefe"]
        
        for role in roles:
            import os
            employee_data = {
                "name": f"TEST_{role}_user",
                "username": f"TEST_{role}_{os.urandom(4).hex()}",
                "password": "testpass123",
                "role": role
            }
            response = api_client.post(
                f"{base_url}/api/auth/register",
                json=employee_data
            )
            assert response.status_code == 200, f"Registration failed for role {role}"
            data = response.json()
            assert data["employee"]["role"] == role
        
        print(f"✓ All roles registered successfully: {roles}")
