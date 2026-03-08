import pytest
import requests

class TestOrders:
    """Work order CRUD operations and filtering"""

    @pytest.fixture
    def auth_token(self, api_client, base_url, existing_employee_credentials):
        """Get auth token for authenticated requests"""
        response = api_client.post(
            f"{base_url}/api/auth/login",
            json=existing_employee_credentials
        )
        if response.status_code != 200:
            pytest.skip("Cannot authenticate for order tests")
        return response.json()["token"]

    def test_create_order_minimal(self, api_client, base_url, auth_token):
        """Test creating order with minimal required fields"""
        order_data = {
            "client_name": "TEST_Cliente Prueba",
            "vehicle_plate": "TEST1234ABC",
            "work_description": "Cambio de aceite y revisión general",
            "status": "pendiente"
        }
        response = api_client.post(
            f"{base_url}/api/orders",
            json=order_data
        )
        assert response.status_code == 200, f"Order creation failed: {response.text}"

        data = response.json()
        assert "id" in data
        assert "or_number" in data
        assert data["client_name"] == order_data["client_name"]
        assert data["vehicle_plate"] == order_data["vehicle_plate"]
        assert data["work_description"] == order_data["work_description"]
        assert data["status"] == "pendiente"
        assert data["budget_total"] == 0
        print(f"✓ Order created: {data['or_number']} (ID: {data['id']})")
        
        # Verify persistence with GET
        get_response = api_client.get(f"{base_url}/api/orders/{data['id']}")
        assert get_response.status_code == 200
        get_data = get_response.json()
        assert get_data["id"] == data["id"]
        assert get_data["client_name"] == order_data["client_name"]
        print("✓ Order persisted correctly")

    def test_create_order_full(self, api_client, base_url, auth_token):
        """Test creating order with all fields including budget"""
        import os
        order_data = {
            "client_name": "TEST_María García",
            "client_phone": "612345678",
            "vehicle_make": "Seat",
            "vehicle_model": "Ibiza",
            "vehicle_plate": f"TEST{os.urandom(3).hex().upper()}",
            "vehicle_color": "Rojo",
            "vehicle_year": "2020",
            "work_description": "Reparación chapa lateral y pintura completa",
            "budget_items": [
                {"id": "1", "description": "Mano de obra", "type": "mano_obra", "amount": 350.0},
                {"id": "2", "description": "Pintura", "type": "materiales", "amount": 150.0},
                {"id": "3", "description": "Chapa lateral", "type": "piezas", "amount": 200.0}
            ],
            "photos": [],
            "status": "pendiente"
        }
        response = api_client.post(
            f"{base_url}/api/orders",
            json=order_data
        )
        assert response.status_code == 200, f"Full order creation failed: {response.text}"

        data = response.json()
        assert len(data["budget_items"]) == 3
        assert data["budget_total"] == 700.0
        assert data["vehicle_make"] == "Seat"
        assert data["vehicle_color"] == "Rojo"
        print(f"✓ Full order created: {data['or_number']}, Total: €{data['budget_total']}")

    def test_list_orders(self, api_client, base_url):
        """Test listing all orders"""
        response = api_client.get(f"{base_url}/api/orders")
        assert response.status_code == 200, f"List orders failed: {response.text}"
        
        data = response.json()
        assert isinstance(data, list)
        print(f"✓ Listed {len(data)} orders")

    def test_filter_orders_by_status(self, api_client, base_url):
        """Test filtering orders by status"""
        statuses = ["pendiente", "en_curso", "finalizado", "entregado"]
        
        for status in statuses:
            response = api_client.get(f"{base_url}/api/orders?status={status}")
            assert response.status_code == 200, f"Filter by {status} failed"
            data = response.json()
            # All returned orders should have the requested status
            for order in data:
                assert order["status"] == status, f"Order has wrong status: {order['status']}"
            print(f"✓ Filtered {status}: {len(data)} orders")

    def test_get_single_order(self, api_client, base_url):
        """Test retrieving single order by ID"""
        # First get list of orders
        list_response = api_client.get(f"{base_url}/api/orders")
        orders = list_response.json()
        
        if len(orders) == 0:
            pytest.skip("No orders to test retrieval")
        
        order_id = orders[0]["id"]
        response = api_client.get(f"{base_url}/api/orders/{order_id}")
        assert response.status_code == 200, f"Get order failed: {response.text}"
        
        data = response.json()
        assert data["id"] == order_id
        print(f"✓ Retrieved order: {data['or_number']}")

    def test_update_order_status(self, api_client, base_url):
        """Test updating order status"""
        # Create a test order first
        import os
        order_data = {
            "client_name": "TEST_Update Status",
            "vehicle_plate": f"TESTUP{os.urandom(2).hex().upper()}",
            "work_description": "Test update",
            "status": "pendiente"
        }
        create_response = api_client.post(f"{base_url}/api/orders", json=order_data)
        order_id = create_response.json()["id"]
        
        # Update status
        update_data = {"status": "en_curso"}
        response = api_client.put(
            f"{base_url}/api/orders/{order_id}",
            json=update_data
        )
        assert response.status_code == 200, f"Update failed: {response.text}"
        
        data = response.json()
        assert data["status"] == "en_curso"
        print(f"✓ Status updated to en_curso")
        
        # Verify with GET
        get_response = api_client.get(f"{base_url}/api/orders/{order_id}")
        assert get_response.json()["status"] == "en_curso"
        print("✓ Status update persisted")

    def test_delete_order(self, api_client, base_url):
        """Test deleting an order"""
        # Create a test order to delete
        import os
        order_data = {
            "client_name": "TEST_To Delete",
            "vehicle_plate": f"TESTDEL{os.urandom(2).hex().upper()}",
            "work_description": "Test deletion",
            "status": "pendiente"
        }
        create_response = api_client.post(f"{base_url}/api/orders", json=order_data)
        order_id = create_response.json()["id"]
        
        # Delete
        response = api_client.delete(f"{base_url}/api/orders/{order_id}")
        assert response.status_code == 200, f"Delete failed: {response.text}"
        
        data = response.json()
        assert "message" in data
        print(f"✓ Order deleted: {order_id}")
        
        # Verify deletion with GET (should return 404)
        get_response = api_client.get(f"{base_url}/api/orders/{order_id}")
        assert get_response.status_code == 404
        print("✓ Order deletion verified (404)")

    def test_get_nonexistent_order(self, api_client, base_url):
        """Test getting non-existent order returns 404"""
        response = api_client.get(f"{base_url}/api/orders/nonexistent-id-12345")
        assert response.status_code == 404
        print("✓ Non-existent order returns 404")
