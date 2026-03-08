"""
Complete backend API tests for Taller App V2
Tests: Auth, Tasks, Employees (admin), Orders, Clock, Dashboard
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('EXPO_PUBLIC_BACKEND_URL', '').rstrip('/')

class TestAuth:
    """Authentication tests - admin and employee login"""
    
    def test_admin_login(self):
        """Test admin login with master account"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "administrador00", "password": "usuarioadmin00"}
        )
        assert response.status_code == 200, f"Admin login failed: {response.text}"
        data = response.json()
        assert "token" in data
        assert "employee" in data
        assert data["employee"]["role"] == "admin"
        assert data["employee"]["username"] == "administrador00"
        print(f"✓ Admin login successful: {data['employee']['name']}")
    
    def test_employee_login(self):
        """Test employee login with pedro account"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "pedro", "password": "pedro123"}
        )
        assert response.status_code == 200, f"Employee login failed: {response.text}"
        data = response.json()
        assert "token" in data
        assert "employee" in data
        assert data["employee"]["username"] == "pedro"
        print(f"✓ Employee login successful: {data['employee']['name']}")
    
    def test_invalid_login(self):
        """Test login with invalid credentials"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "invaliduser", "password": "wrongpass"}
        )
        assert response.status_code == 401, "Should fail with invalid credentials"
        print("✓ Invalid login rejected correctly")


class TestTaskCatalog:
    """Task catalog tests - public list and admin CRUD"""
    
    def test_list_tasks_public(self):
        """Test public task catalog listing (should have 12 items)"""
        response = requests.get(f"{BASE_URL}/api/tasks")
        assert response.status_code == 200, f"List tasks failed: {response.text}"
        tasks = response.json()
        assert isinstance(tasks, list)
        assert len(tasks) >= 12, f"Expected 12+ tasks, got {len(tasks)}"
        
        # Verify task structure
        task = tasks[0]
        assert "id" in task
        assert "name" in task
        assert "category" in task
        assert "price" in task
        assert "price_type" in task
        print(f"✓ Task catalog retrieved: {len(tasks)} tasks")
    
    def test_admin_create_task(self):
        """Test admin creating new task"""
        # Get admin token
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "administrador00", "password": "usuarioadmin00"}
        )
        token = login.json()["token"]
        
        task_data = {
            "name": f"TEST_Tarea_Prueba_{os.urandom(3).hex()}",
            "category": "mecanica",
            "price": 75.0,
            "price_type": "hora",
            "estimated_hours": 2.0
        }
        response = requests.post(
            f"{BASE_URL}/api/admin/tasks",
            json=task_data,
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200, f"Create task failed: {response.text}"
        data = response.json()
        assert data["name"] == task_data["name"]
        assert data["price"] == task_data["price"]
        print(f"✓ Admin created task: {data['name']} (ID: {data['id']})")
        return data["id"]
    
    def test_admin_delete_task(self):
        """Test admin deleting task"""
        # Create task first
        task_id = self.test_admin_create_task()
        
        # Get admin token
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "administrador00", "password": "usuarioadmin00"}
        )
        token = login.json()["token"]
        
        # Delete
        response = requests.delete(
            f"{BASE_URL}/api/admin/tasks/{task_id}",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200, f"Delete task failed: {response.text}"
        print(f"✓ Admin deleted task: {task_id}")


class TestEmployees:
    """Employee management tests - admin only"""
    
    def test_list_employees(self):
        """Test listing all employees"""
        response = requests.get(f"{BASE_URL}/api/employees")
        assert response.status_code == 200, f"List employees failed: {response.text}"
        employees = response.json()
        assert isinstance(employees, list)
        assert len(employees) > 0, "Should have at least admin"
        
        # Check admin exists
        admin = next((e for e in employees if e["username"] == "administrador00"), None)
        assert admin is not None, "Admin account not found"
        assert admin["role"] == "admin"
        print(f"✓ Employee list retrieved: {len(employees)} employees")
    
    def test_admin_create_employee(self):
        """Test admin creating new employee account"""
        # Get admin token
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "administrador00", "password": "usuarioadmin00"}
        )
        token = login.json()["token"]
        
        emp_data = {
            "name": f"TEST_Employee_{os.urandom(3).hex()}",
            "username": f"test_emp_{os.urandom(4).hex()}",
            "password": "testpass123",
            "role": "mecanico"
        }
        response = requests.post(
            f"{BASE_URL}/api/admin/employees/create",
            json=emp_data,
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200, f"Create employee failed: {response.text}"
        data = response.json()
        assert data["name"] == emp_data["name"]
        assert data["username"] == emp_data["username"]
        assert data["role"] == emp_data["role"]
        print(f"✓ Admin created employee: {data['name']} (@{data['username']})")
        return data["id"]
    
    def test_admin_delete_employee(self):
        """Test admin deleting employee"""
        # Create employee first
        emp_id = self.test_admin_create_employee()
        
        # Get admin token
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "administrador00", "password": "usuarioadmin00"}
        )
        token = login.json()["token"]
        
        # Delete
        response = requests.delete(
            f"{BASE_URL}/api/admin/employees/{emp_id}",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200, f"Delete employee failed: {response.text}"
        print(f"✓ Admin deleted employee: {emp_id}")


class TestOrders:
    """Work orders CRUD with tasks, materials, employees, observations"""
    
    def test_create_order_full(self):
        """Test creating full order with tasks, materials, employees, observations"""
        order_data = {
            "client_name": "TEST_Cliente Completo",
            "client_phone": "612345678",
            "vehicle_make": "Seat",
            "vehicle_model": "Ibiza",
            "vehicle_plate": f"TEST{os.urandom(2).hex().upper()}",
            "vehicle_color": "Rojo",
            "vehicle_year": "2020",
            "work_description": "Reparación completa con tareas y materiales",
            "tasks": [
                {
                    "task_id": "task1",
                    "name": "Mecánica general",
                    "category": "mecanica",
                    "price": 60.0,
                    "price_type": "hora",
                    "hours": 3.0,
                    "total": 180.0
                }
            ],
            "materials": [
                {
                    "name": "Aceite motor 5W30",
                    "quantity": 5.0,
                    "unit_price": 12.0,
                    "total": 60.0
                }
            ],
            "assigned_employees": [
                {
                    "employee_id": "emp123",
                    "employee_name": "Pedro",
                    "role": "mecanico"
                }
            ],
            "observations": "Cliente solicita revisión completa del motor",
            "photos": [],
            "status": "pendiente"
        }
        response = requests.post(f"{BASE_URL}/api/orders", json=order_data)
        assert response.status_code == 200, f"Order creation failed: {response.text}"
        
        data = response.json()
        assert "id" in data
        assert "or_number" in data
        assert data["client_name"] == order_data["client_name"]
        assert len(data["tasks"]) == 1
        assert len(data["materials"]) == 1
        assert len(data["assigned_employees"]) == 1
        assert data["observations"] == order_data["observations"]
        assert data["tasks_total"] == 180.0
        assert data["materials_total"] == 60.0
        assert data["budget_total"] == 240.0
        print(f"✓ Full order created: {data['or_number']}, Total: €{data['budget_total']}")
        
        # Verify persistence
        get_resp = requests.get(f"{BASE_URL}/api/orders/{data['id']}")
        assert get_resp.status_code == 200
        print("✓ Order persisted correctly")
        return data["id"]
    
    def test_list_orders(self):
        """Test listing all orders"""
        response = requests.get(f"{BASE_URL}/api/orders")
        assert response.status_code == 200, f"List orders failed: {response.text}"
        orders = response.json()
        assert isinstance(orders, list)
        print(f"✓ Listed {len(orders)} orders")
    
    def test_filter_orders_by_status(self):
        """Test filtering orders by status"""
        for status in ["pendiente", "en_curso", "finalizado", "entregado"]:
            response = requests.get(f"{BASE_URL}/api/orders?status={status}")
            assert response.status_code == 200, f"Filter {status} failed"
            orders = response.json()
            for order in orders:
                assert order["status"] == status
            print(f"✓ Filter {status}: {len(orders)} orders")
    
    def test_get_single_order(self):
        """Test retrieving single order"""
        order_id = self.test_create_order_full()
        response = requests.get(f"{BASE_URL}/api/orders/{order_id}")
        assert response.status_code == 200, f"Get order failed: {response.text}"
        data = response.json()
        assert data["id"] == order_id
        assert "tasks" in data
        assert "materials" in data
        assert "assigned_employees" in data
        assert "observations" in data
        print(f"✓ Retrieved order: {data['or_number']}")
    
    def test_update_order_status(self):
        """Test updating order status"""
        order_id = self.test_create_order_full()
        
        update_data = {"status": "en_curso"}
        response = requests.put(f"{BASE_URL}/api/orders/{order_id}", json=update_data)
        assert response.status_code == 200, f"Update failed: {response.text}"
        
        data = response.json()
        assert data["status"] == "en_curso"
        print(f"✓ Status updated to en_curso")
        
        # Verify persistence
        get_resp = requests.get(f"{BASE_URL}/api/orders/{order_id}")
        assert get_resp.json()["status"] == "en_curso"
        print("✓ Status update persisted")
    
    def test_order_pdf_endpoint(self):
        """Test PDF generation endpoint"""
        order_id = self.test_create_order_full()
        response = requests.get(f"{BASE_URL}/api/orders/{order_id}/pdf")
        assert response.status_code == 200, f"PDF generation failed: {response.text}"
        assert response.headers.get('Content-Type') == 'application/pdf'
        assert len(response.content) > 0, "PDF content is empty"
        print(f"✓ PDF generated successfully ({len(response.content)} bytes)")


class TestClock:
    """Clock in/out (fichaje) functionality"""
    
    def test_clock_action(self):
        """Test clock in/out action"""
        # Login as employee
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "pedro", "password": "pedro123"}
        )
        employee = login.json()["employee"]
        
        clock_data = {
            "employee_id": employee["id"],
            "employee_name": employee["name"]
        }
        response = requests.post(f"{BASE_URL}/api/clock", json=clock_data)
        assert response.status_code == 200, f"Clock action failed: {response.text}"
        
        data = response.json()
        assert "id" in data
        assert data["employee_id"] == employee["id"]
        assert data["action_type"] in ["entrada", "salida"]
        assert "timestamp" in data
        print(f"✓ Clock action: {data['action_type']}")
    
    def test_clock_status(self):
        """Test getting employee clock status"""
        # Login as employee
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "pedro", "password": "pedro123"}
        )
        employee = login.json()["employee"]
        
        response = requests.get(f"{BASE_URL}/api/clock/status/{employee['id']}")
        assert response.status_code == 200, f"Clock status failed: {response.text}"
        
        data = response.json()
        assert "is_clocked_in" in data
        assert isinstance(data["is_clocked_in"], bool)
        print(f"✓ Clock status retrieved: {'IN' if data['is_clocked_in'] else 'OUT'}")
    
    def test_clock_records(self):
        """Test retrieving clock records history"""
        # Login as employee
        login = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "pedro", "password": "pedro123"}
        )
        employee = login.json()["employee"]
        
        response = requests.get(f"{BASE_URL}/api/clock/records/{employee['id']}")
        assert response.status_code == 200, f"Clock records failed: {response.text}"
        
        records = response.json()
        assert isinstance(records, list)
        if len(records) > 0:
            assert "id" in records[0]
            assert "action_type" in records[0]
            assert records[0]["action_type"] in ["entrada", "salida"]
        print(f"✓ Clock records retrieved: {len(records)} records")


class TestDashboard:
    """Dashboard statistics endpoint"""
    
    def test_dashboard_stats(self):
        """Test dashboard statistics retrieval"""
        response = requests.get(f"{BASE_URL}/api/dashboard")
        assert response.status_code == 200, f"Dashboard failed: {response.text}"
        
        data = response.json()
        assert "total_orders" in data
        assert "pendiente" in data
        assert "en_curso" in data
        assert "finalizado" in data
        assert "entregado" in data
        assert "total_revenue" in data
        assert "recent_orders" in data
        assert isinstance(data["recent_orders"], list)
        
        print(f"✓ Dashboard stats:")
        print(f"  Total orders: {data['total_orders']}")
        print(f"  Pendiente: {data['pendiente']}")
        print(f"  En curso: {data['en_curso']}")
        print(f"  Finalizado: {data['finalizado']}")
        print(f"  Entregado: {data['entregado']}")
        print(f"  Revenue: €{data['total_revenue']:.2f}")
        print(f"  Recent: {len(data['recent_orders'])} orders")
