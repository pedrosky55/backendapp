import pytest
import requests

class TestClock:
    """Clock in/out (fichaje) functionality tests"""

    @pytest.fixture
    def employee_info(self, api_client, base_url, existing_employee_credentials):
        """Get employee info for clock tests"""
        response = api_client.post(
            f"{base_url}/api/auth/login",
            json=existing_employee_credentials
        )
        if response.status_code != 200:
            pytest.skip("Cannot authenticate for clock tests")
        emp = response.json()["employee"]
        return {"id": emp["id"], "name": emp["name"]}

    def test_clock_action_entrada(self, api_client, base_url, employee_info):
        """Test clock in (entrada) action"""
        clock_data = {
            "employee_id": employee_info["id"],
            "employee_name": employee_info["name"]
        }
        response = api_client.post(
            f"{base_url}/api/clock",
            json=clock_data
        )
        assert response.status_code == 200, f"Clock action failed: {response.text}"
        
        data = response.json()
        assert "id" in data
        assert data["employee_id"] == employee_info["id"]
        assert data["action_type"] in ["entrada", "salida"]
        assert "timestamp" in data
        print(f"✓ Clock action recorded: {data['action_type']} at {data['timestamp']}")

    def test_clock_status(self, api_client, base_url, employee_info):
        """Test getting clock status for employee"""
        response = api_client.get(
            f"{base_url}/api/clock/status/{employee_info['id']}"
        )
        assert response.status_code == 200, f"Clock status failed: {response.text}"
        
        data = response.json()
        assert "is_clocked_in" in data
        assert isinstance(data["is_clocked_in"], bool)
        print(f"✓ Clock status: {'clocked in' if data['is_clocked_in'] else 'clocked out'}")

    def test_get_clock_records(self, api_client, base_url, employee_info):
        """Test retrieving clock history records"""
        response = api_client.get(
            f"{base_url}/api/clock/{employee_info['id']}"
        )
        assert response.status_code == 200, f"Get clock records failed: {response.text}"
        
        data = response.json()
        assert isinstance(data, list)
        if len(data) > 0:
            record = data[0]
            assert "id" in record
            assert "employee_id" in record
            assert "action_type" in record
            assert "timestamp" in record
            assert record["action_type"] in ["entrada", "salida"]
        print(f"✓ Retrieved {len(data)} clock records")

    def test_clock_entrada_salida_sequence(self, api_client, base_url, employee_info):
        """Test clock in/out sequence (entrada then salida)"""
        clock_data = {
            "employee_id": employee_info["id"],
            "employee_name": employee_info["name"]
        }
        
        # First action
        response1 = api_client.post(f"{base_url}/api/clock", json=clock_data)
        assert response1.status_code == 200
        action1 = response1.json()["action_type"]
        print(f"✓ First action: {action1}")
        
        # Second action should be opposite
        response2 = api_client.post(f"{base_url}/api/clock", json=clock_data)
        assert response2.status_code == 200
        action2 = response2.json()["action_type"]
        print(f"✓ Second action: {action2}")
        
        # They should be different (entrada -> salida or salida -> entrada)
        assert action1 != action2, "Consecutive actions should alternate"
        print(f"✓ Clock sequence works: {action1} -> {action2}")
