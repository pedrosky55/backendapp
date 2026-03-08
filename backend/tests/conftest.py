import pytest
import requests
import os

@pytest.fixture
def api_client():
    """Shared requests session for API calls"""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session

@pytest.fixture
def base_url():
    """Base URL for API calls from environment"""
    url = os.environ.get('EXPO_PUBLIC_BACKEND_URL', '').rstrip('/')
    if not url:
        pytest.skip("EXPO_PUBLIC_BACKEND_URL not set")
    return url

@pytest.fixture
def test_employee_data():
    """Test employee data for registration"""
    return {
        "name": "TEST_Carlos Mechanic",
        "username": f"TEST_carlos_{os.urandom(4).hex()}",
        "password": "testpass123",
        "role": "mecanico"
    }

@pytest.fixture
def existing_employee_credentials():
    """Existing test user credentials"""
    return {
        "username": "juan",
        "password": "1234"
    }
