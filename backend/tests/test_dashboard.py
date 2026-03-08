import pytest
import requests

class TestDashboard:
    """Dashboard statistics and recent orders tests"""

    def test_dashboard_stats(self, api_client, base_url):
        """Test dashboard returns all required statistics"""
        response = api_client.get(f"{base_url}/api/dashboard")
        assert response.status_code == 200, f"Dashboard failed: {response.text}"
        
        data = response.json()
        
        # Check all required fields
        required_fields = [
            "total_orders",
            "pendiente",
            "en_curso",
            "finalizado",
            "entregado",
            "total_revenue",
            "recent_orders"
        ]
        
        for field in required_fields:
            assert field in data, f"Missing field: {field}"
        
        # Check data types
        assert isinstance(data["total_orders"], int)
        assert isinstance(data["pendiente"], int)
        assert isinstance(data["en_curso"], int)
        assert isinstance(data["finalizado"], int)
        assert isinstance(data["entregado"], int)
        assert isinstance(data["total_revenue"], (int, float))
        assert isinstance(data["recent_orders"], list)
        
        print(f"✓ Dashboard stats:")
        print(f"  Total orders: {data['total_orders']}")
        print(f"  Pendiente: {data['pendiente']}")
        print(f"  En curso: {data['en_curso']}")
        print(f"  Finalizado: {data['finalizado']}")
        print(f"  Entregado: {data['entregado']}")
        print(f"  Revenue: €{data['total_revenue']}")
        print(f"  Recent orders: {len(data['recent_orders'])}")

    def test_dashboard_recent_orders_limit(self, api_client, base_url):
        """Test that recent orders are limited to 5"""
        response = api_client.get(f"{base_url}/api/dashboard")
        data = response.json()
        
        assert len(data["recent_orders"]) <= 5, "Recent orders should be limited to 5"
        print(f"✓ Recent orders count: {len(data['recent_orders'])} (max 5)")

    def test_dashboard_recent_orders_structure(self, api_client, base_url):
        """Test recent orders have correct structure"""
        response = api_client.get(f"{base_url}/api/dashboard")
        data = response.json()
        
        if len(data["recent_orders"]) > 0:
            order = data["recent_orders"][0]
            required_fields = [
                "id", "or_number", "client_name", "status",
                "vehicle_make", "vehicle_model", "vehicle_plate"
            ]
            for field in required_fields:
                assert field in order, f"Recent order missing field: {field}"
            
            # Should NOT include photos in recent orders
            assert "photos" not in order, "Photos should be excluded from recent orders"
            print(f"✓ Recent order structure correct: {order['or_number']}")
        else:
            print("✓ No recent orders (empty state correct)")

    def test_dashboard_stats_sum(self, api_client, base_url):
        """Test that status counts sum to total_orders"""
        response = api_client.get(f"{base_url}/api/dashboard")
        data = response.json()
        
        status_sum = (
            data["pendiente"] +
            data["en_curso"] +
            data["finalizado"] +
            data["entregado"]
        )
        
        assert status_sum == data["total_orders"], \
            f"Status counts ({status_sum}) don't match total_orders ({data['total_orders']})"
        print(f"✓ Status counts sum correctly: {status_sum}")
