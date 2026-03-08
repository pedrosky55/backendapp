from fastapi import FastAPI, APIRouter, HTTPException, Header
from fastapi.responses import Response
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
import uuid
from datetime import datetime, timezone, timedelta
import bcrypt
import jwt
from fpdf import FPDF

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

JWT_SECRET = os.environ.get('JWT_SECRET', 'taller-master-secret-key-2026-secure')
JWT_ALGORITHM = "HS256"
DEFAULT_IVA_RATE = 21
DEFAULT_HOURLY_RATE = 40

app = FastAPI()
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ─── Models ───

class RolePermissions(BaseModel):
    puede_fichar: bool = True
    puede_ver_ordenes: bool = True
    puede_crear_ordenes: bool = False
    puede_editar_ordenes: bool = False
    puede_asignar_materiales: bool = True
    puede_ver_precios: bool = False
    puede_ver_finalizadas: bool = False
    puede_añadir_fotos: bool = True
    es_admin: bool = False

class EmployeeCreate(BaseModel):
    name: str
    username: str
    password: str
    role: str = "mecanico"
    permissions: Optional[Dict] = None

class EmployeeLogin(BaseModel):
    username: str
    password: str

class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    permissions: Optional[Dict] = None

class PasswordChange(BaseModel):
    old_password: str
    new_password: str

class SettingsUpdate(BaseModel):
    theme: Optional[str] = None
    language: Optional[str] = None

class SystemConfigUpdate(BaseModel):
    iva_rate: Optional[float] = None
    hourly_rate: Optional[float] = None
    company_name: Optional[str] = None
    company_address: Optional[str] = None
    company_phone: Optional[str] = None

class RoleConfigUpdate(BaseModel):
    role: str
    permissions: Dict

class TaskCatalogCreate(BaseModel):
    name: str
    category: str
    price: float
    price_type: str = "fijo"
    estimated_hours: float = 0

class TaskCatalogUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    price: Optional[float] = None
    price_type: Optional[str] = None
    estimated_hours: Optional[float] = None

class OrderTask(BaseModel):
    task_id: str = ""
    name: str
    category: str = ""
    price: float
    price_type: str = "fijo"
    hours: float = 0
    total: float = 0

class OrderMaterial(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    quantity: float = 1
    unit_price: float = 0
    total: float = 0

class AssignedEmployee(BaseModel):
    employee_id: str
    employee_name: str
    role: str = ""

class WorkOrderCreate(BaseModel):
    client_name: str
    client_phone: str = ""
    client_dni: str = ""
    client_type: str = "particular"  # particular / seguro
    vehicle_make: str = ""
    vehicle_model: str = ""
    vehicle_plate: str
    vehicle_color: str = ""
    vehicle_year: str = ""
    work_description: str = ""
    tasks: List[OrderTask] = []
    materials: List[OrderMaterial] = []
    assigned_employees: List[AssignedEmployee] = []
    observations: str = ""
    photos: List[str] = []
    status: str = "pendiente"
    payment_method: str = ""  # efectivo / tarjeta / transferencia
    payment_status: str = "pendiente"  # pendiente / pagado

class WorkOrderUpdate(BaseModel):
    client_name: Optional[str] = None
    client_phone: Optional[str] = None
    client_dni: Optional[str] = None
    client_type: Optional[str] = None
    vehicle_make: Optional[str] = None
    vehicle_model: Optional[str] = None
    vehicle_plate: Optional[str] = None
    vehicle_color: Optional[str] = None
    vehicle_year: Optional[str] = None
    work_description: Optional[str] = None
    tasks: Optional[List[OrderTask]] = None
    materials: Optional[List[OrderMaterial]] = None
    assigned_employees: Optional[List[AssignedEmployee]] = None
    observations: Optional[str] = None
    photos: Optional[List[str]] = None
    status: Optional[str] = None
    payment_method: Optional[str] = None
    payment_status: Optional[str] = None

class ClockAction(BaseModel):
    employee_id: str
    employee_name: str
    clock_type: str = "no_productivo"  # comida / fin_jornada / no_productivo

class WorkLogStart(BaseModel):
    employee_id: str
    employee_name: str

# ─── Helpers ───

def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()

def verify_password(p: str, h: str) -> bool:
    return bcrypt.checkpw(p.encode(), h.encode())

def create_token(eid: str, name: str, role: str, permissions: dict) -> str:
    return jwt.encode({"sub": eid, "name": name, "role": role, "permissions": permissions}, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None

async def verify_admin(authorization: str = Header(None)):
    if not authorization:
        raise HTTPException(401, "Token requerido")
    payload = decode_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(401, "Token inválido")
    perms = payload.get("permissions", {})
    if not perms.get("es_admin") and payload.get("role") != "admin":
        raise HTTPException(403, "Acceso solo para administrador")
    return payload

async def get_current_user(authorization: str = Header(None)):
    if not authorization:
        raise HTTPException(401, "Token requerido")
    payload = decode_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(401, "Token inválido")
    return payload

async def get_employee_permissions(employee_id: str) -> dict:
    emp = await db.employees.find_one({"id": employee_id})
    if not emp:
        return {}
    return emp.get("permissions", get_default_permissions(emp.get("role", "mecanico")))

def get_default_permissions(role: str) -> dict:
    defaults = {
        "admin": {"puede_fichar": True, "puede_ver_ordenes": True, "puede_crear_ordenes": True, "puede_editar_ordenes": True, "puede_asignar_materiales": True, "puede_ver_precios": True, "puede_ver_finalizadas": True, "puede_añadir_fotos": True, "es_admin": True},
        "jefe": {"puede_fichar": True, "puede_ver_ordenes": True, "puede_crear_ordenes": True, "puede_editar_ordenes": True, "puede_asignar_materiales": True, "puede_ver_precios": True, "puede_ver_finalizadas": True, "puede_añadir_fotos": True, "es_admin": False},
        "mecanico": {"puede_fichar": True, "puede_ver_ordenes": True, "puede_crear_ordenes": False, "puede_editar_ordenes": False, "puede_asignar_materiales": True, "puede_ver_precios": False, "puede_ver_finalizadas": False, "puede_añadir_fotos": True, "es_admin": False},
        "chapista": {"puede_fichar": True, "puede_ver_ordenes": True, "puede_crear_ordenes": False, "puede_editar_ordenes": False, "puede_asignar_materiales": True, "puede_ver_precios": False, "puede_ver_finalizadas": False, "puede_añadir_fotos": True, "es_admin": False},
        "pintor": {"puede_fichar": True, "puede_ver_ordenes": True, "puede_crear_ordenes": False, "puede_editar_ordenes": False, "puede_asignar_materiales": True, "puede_ver_precios": False, "puede_ver_finalizadas": False, "puede_añadir_fotos": True, "es_admin": False},
    }
    return defaults.get(role, defaults["mecanico"])

def safe_text(text):
    if not text:
        return ""
    return str(text).encode('latin-1', 'replace').decode('latin-1')

async def get_config():
    config = await db.system_config.find_one({"name": "main"})
    if not config:
        return {"iva_rate": DEFAULT_IVA_RATE, "hourly_rate": DEFAULT_HOURLY_RATE, "company_name": "Taller Mecánico"}
    return config

# ─── Startup ───

@app.on_event("startup")
async def seed_data():
    admin_perms = get_default_permissions("admin")
    admin = await db.employees.find_one({"username": "administrador00"})
    if not admin:
        await db.employees.insert_one({
            "id": str(uuid.uuid4()), "name": "Administrador",
            "username": "administrador00", "password_hash": hash_password("usuarioadmin00"),
            "role": "admin", "permissions": admin_perms,
            "settings": {"theme": "dark", "language": "es"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        logger.info("Admin account seeded")
    else:
        await db.employees.update_one({"username": "administrador00"}, {"$set": {"permissions": admin_perms}})

    count = await db.task_catalog.count_documents({})
    if count == 0:
        tasks = [
            {"name": "Mecánica general", "category": "mecanica", "price": 60, "price_type": "hora", "estimated_hours": 1},
            {"name": "Chapa y desabollado", "category": "chapa", "price": 50, "price_type": "hora", "estimated_hours": 2},
            {"name": "Pintura completa", "category": "pintura", "price": 45, "price_type": "hora", "estimated_hours": 3},
            {"name": "Reparar puerta", "category": "chapa", "price": 150, "price_type": "fijo", "estimated_hours": 0},
            {"name": "Cambio aceite y filtros", "category": "mecanica", "price": 80, "price_type": "fijo", "estimated_hours": 0},
            {"name": "Diagnóstico electrónico", "category": "electricidad", "price": 30, "price_type": "fijo", "estimated_hours": 0},
        ]
        for t in tasks:
            t["id"] = str(uuid.uuid4())
        await db.task_catalog.insert_many(tasks)
        logger.info("Task catalog seeded")

    counter = await db.counters.find_one({"name": "or_number"})
    if not counter:
        existing = await db.orders.count_documents({})
        await db.counters.insert_one({"name": "or_number", "seq": existing})
    
    config = await db.system_config.find_one({"name": "main"})
    if not config:
        await db.system_config.insert_one({
            "name": "main",
            "iva_rate": DEFAULT_IVA_RATE,
            "hourly_rate": DEFAULT_HOURLY_RATE,
            "company_name": "Taller Mecánico",
            "company_address": "",
            "company_phone": "",
        })
        logger.info("System config seeded")

    # Seed role configs
    roles = ["mecanico", "chapista", "pintor", "jefe", "admin"]
    for role in roles:
        existing = await db.role_configs.find_one({"role": role})
        if not existing:
            await db.role_configs.insert_one({"role": role, "permissions": get_default_permissions(role)})

# ─── Auth ───

@api_router.post("/auth/login")
async def login(data: EmployeeLogin):
    emp = await db.employees.find_one({"username": data.username})
    if not emp or not verify_password(data.password, emp["password_hash"]):
        raise HTTPException(401, "Credenciales incorrectas")
    
    perms = emp.get("permissions", get_default_permissions(emp.get("role", "mecanico")))
    token = create_token(emp["id"], emp["name"], emp["role"], perms)
    settings = emp.get("settings", {"theme": "dark", "language": "es"})
    
    return {
        "token": token,
        "employee": {
            "id": emp["id"], "name": emp["name"], "username": emp["username"],
            "role": emp["role"], "permissions": perms,
            "settings": settings, "created_at": emp.get("created_at", ""),
        },
    }

@api_router.post("/auth/change-password")
async def change_password(data: PasswordChange, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    emp = await db.employees.find_one({"id": user["sub"]})
    if not emp or not verify_password(data.old_password, emp["password_hash"]):
        raise HTTPException(400, "Contraseña actual incorrecta")
    await db.employees.update_one({"id": user["sub"]}, {"$set": {"password_hash": hash_password(data.new_password)}})
    return {"message": "Contraseña actualizada"}

@api_router.put("/auth/settings")
async def update_settings(data: SettingsUpdate, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    update = {f"settings.{k}": v for k, v in data.dict().items() if v is not None}
    await db.employees.update_one({"id": user["sub"]}, {"$set": update})
    emp = await db.employees.find_one({"id": user["sub"]}, {"_id": 0, "password_hash": 0})
    return emp.get("settings", {})

# ─── System Config ───

@api_router.get("/config")
async def get_system_config():
    config = await db.system_config.find_one({"name": "main"}, {"_id": 0})
    if not config:
        return {"iva_rate": DEFAULT_IVA_RATE, "hourly_rate": DEFAULT_HOURLY_RATE, "company_name": "Taller Mecánico"}
    return config

@api_router.put("/admin/config")
async def update_system_config(data: SystemConfigUpdate, authorization: str = Header(None)):
    await verify_admin(authorization)
    update = {k: v for k, v in data.dict().items() if v is not None}
    if not update:
        raise HTTPException(400, "Nada que actualizar")
    await db.system_config.update_one({"name": "main"}, {"$set": update}, upsert=True)
    return await db.system_config.find_one({"name": "main"}, {"_id": 0})

# ─── Role Configs ───

@api_router.get("/admin/roles")
async def get_role_configs(authorization: str = Header(None)):
    await verify_admin(authorization)
    roles = await db.role_configs.find({}, {"_id": 0}).to_list(20)
    return roles

@api_router.put("/admin/roles")
async def update_role_config(data: RoleConfigUpdate, authorization: str = Header(None)):
    await verify_admin(authorization)
    await db.role_configs.update_one({"role": data.role}, {"$set": {"permissions": data.permissions}}, upsert=True)
    # Update all employees with this role
    await db.employees.update_many({"role": data.role}, {"$set": {"permissions": data.permissions}})
    return {"message": f"Permisos de {data.role} actualizados"}

# ─── Admin Employees ───

@api_router.post("/admin/employees/create")
async def admin_create_employee(data: EmployeeCreate, authorization: str = Header(None)):
    await verify_admin(authorization)
    if await db.employees.find_one({"username": data.username}):
        raise HTTPException(400, "El usuario ya existe")
    
    # Get permissions from role config or use provided
    if data.permissions:
        perms = data.permissions
    else:
        role_config = await db.role_configs.find_one({"role": data.role})
        perms = role_config["permissions"] if role_config else get_default_permissions(data.role)
    
    emp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": emp_id, "name": data.name, "username": data.username,
        "password_hash": hash_password(data.password), "role": data.role,
        "permissions": perms,
        "settings": {"theme": "dark", "language": "es"}, "created_at": now,
    }
    await db.employees.insert_one(doc)
    return {"id": emp_id, "name": data.name, "username": data.username, "role": data.role, "permissions": perms, "created_at": now}

@api_router.put("/admin/employees/{employee_id}")
async def admin_update_employee(employee_id: str, data: EmployeeUpdate, authorization: str = Header(None)):
    await verify_admin(authorization)
    update = {}
    if data.name: update["name"] = data.name
    if data.role:
        update["role"] = data.role
        # If no permissions provided, get from role config
        if not data.permissions:
            role_config = await db.role_configs.find_one({"role": data.role})
            if role_config:
                update["permissions"] = role_config["permissions"]
    if data.permissions:
        update["permissions"] = data.permissions
    
    if not update:
        raise HTTPException(400, "Nada que actualizar")
    result = await db.employees.update_one({"id": employee_id}, {"$set": update})
    if result.matched_count == 0:
        raise HTTPException(404, "Empleado no encontrado")
    emp = await db.employees.find_one({"id": employee_id}, {"_id": 0, "password_hash": 0})
    return emp

@api_router.delete("/admin/employees/{employee_id}")
async def delete_employee(employee_id: str, authorization: str = Header(None)):
    await verify_admin(authorization)
    result = await db.employees.delete_one({"id": employee_id})
    if result.deleted_count == 0:
        raise HTTPException(404, "Empleado no encontrado")
    return {"message": "Empleado eliminado"}

# ─── Employees ───

@api_router.get("/employees")
async def list_employees():
    return await db.employees.find({}, {"_id": 0, "password_hash": 0}).to_list(100)

# ─── Tasks Catalog ───

@api_router.get("/tasks")
async def list_tasks():
    return await db.task_catalog.find({}, {"_id": 0}).to_list(100)

@api_router.post("/admin/tasks")
async def create_task(data: TaskCatalogCreate, authorization: str = Header(None)):
    await verify_admin(authorization)
    doc = {"id": str(uuid.uuid4()), **data.dict()}
    await db.task_catalog.insert_one(doc)
    doc.pop("_id", None)
    return doc

@api_router.put("/admin/tasks/{task_id}")
async def update_task(task_id: str, data: TaskCatalogUpdate, authorization: str = Header(None)):
    await verify_admin(authorization)
    update = {k: v for k, v in data.dict().items() if v is not None}
    await db.task_catalog.update_one({"id": task_id}, {"$set": update})
    return await db.task_catalog.find_one({"id": task_id}, {"_id": 0})

@api_router.delete("/admin/tasks/{task_id}")
async def delete_task(task_id: str, authorization: str = Header(None)):
    await verify_admin(authorization)
    await db.task_catalog.delete_one({"id": task_id})
    return {"message": "Tarea eliminada"}

# ─── Orders ───

async def get_next_or():
    from pymongo import ReturnDocument
    r = await db.counters.find_one_and_update({"name": "or_number"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return f"OR-{r['seq']:04d}"

async def calculate_labor_total(order_id: str) -> float:
    """Calculate total labor cost from worklogs"""
    config = await get_config()
    hourly_rate = config.get("hourly_rate", DEFAULT_HOURLY_RATE)
    
    worklogs = await db.order_worklogs.find({"order_id": order_id, "end_time": {"$ne": None}}).to_list(500)
    total_minutes = sum(w.get("duration_minutes", 0) for w in worklogs)
    return round((total_minutes / 60) * hourly_rate, 2)

async def recalculate_order_totals(order_id: str):
    """Recalculate all totals for an order"""
    order = await db.orders.find_one({"id": order_id})
    if not order:
        return
    
    tasks_total = sum(t.get("total", 0) for t in order.get("tasks", []))
    materials_total = sum(m.get("total", 0) for m in order.get("materials", []))
    labor_total = await calculate_labor_total(order_id)
    budget_total = tasks_total + materials_total + labor_total
    
    await db.orders.update_one({"id": order_id}, {"$set": {
        "tasks_total": tasks_total,
        "materials_total": materials_total,
        "labor_total": labor_total,
        "budget_total": budget_total,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }})

@api_router.post("/orders")
async def create_order(data: WorkOrderCreate, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    if not perms.get("puede_crear_ordenes") and not perms.get("es_admin") and user.get("role") != "admin":
        raise HTTPException(403, "No tienes permiso para crear órdenes")
    
    or_number = await get_next_or()
    order_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    tt = sum(t.total for t in data.tasks)
    mt = sum(m.total for m in data.materials)
    doc = {
        "id": order_id, "or_number": or_number,
        "client_name": data.client_name, "client_phone": data.client_phone,
        "client_dni": data.client_dni, "client_type": data.client_type,
        "vehicle_make": data.vehicle_make, "vehicle_model": data.vehicle_model,
        "vehicle_plate": data.vehicle_plate, "vehicle_color": data.vehicle_color,
        "vehicle_year": data.vehicle_year, "work_description": data.work_description,
        "tasks": [t.dict() for t in data.tasks],
        "materials": [m.dict() for m in data.materials],
        "assigned_employees": [e.dict() for e in data.assigned_employees],
        "observations": data.observations, "photos": data.photos,
        "tasks_total": tt, "materials_total": mt, "labor_total": 0, "budget_total": tt + mt,
        "status": data.status,
        "payment_method": data.payment_method, "payment_status": data.payment_status,
        "created_at": now, "updated_at": now,
        "created_by": user["sub"],
    }
    await db.orders.insert_one(doc)
    doc.pop("_id", None)
    return doc

@api_router.get("/orders")
async def list_orders(status: Optional[str] = None, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    
    q = {}
    if status and status != "todos":
        q["status"] = status
    
    # Filter finalized/delivered orders for non-authorized users
    if not perms.get("puede_ver_finalizadas") and not perms.get("es_admin") and user.get("role") != "admin":
        q["status"] = {"$nin": ["finalizado", "entregado"]}
    
    orders = await db.orders.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    
    # Remove prices for non-authorized users
    if not perms.get("puede_ver_precios") and not perms.get("es_admin") and user.get("role") != "admin":
        for o in orders:
            o.pop("tasks_total", None)
            o.pop("materials_total", None)
            o.pop("labor_total", None)
            o.pop("budget_total", None)
            for t in o.get("tasks", []):
                t.pop("price", None)
                t.pop("total", None)
            for m in o.get("materials", []):
                m.pop("unit_price", None)
                m.pop("total", None)
    
    return orders

@api_router.get("/orders/{order_id}")
async def get_order(order_id: str, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Orden no encontrada")
    
    # Check if user can see finalized orders
    if o.get("status") in ["finalizado", "entregado"]:
        if not perms.get("puede_ver_finalizadas") and not perms.get("es_admin") and user.get("role") != "admin":
            raise HTTPException(403, "No tienes permiso para ver órdenes finalizadas")
    
    # Remove prices for non-authorized users
    if not perms.get("puede_ver_precios") and not perms.get("es_admin") and user.get("role") != "admin":
        o.pop("tasks_total", None)
        o.pop("materials_total", None)
        o.pop("labor_total", None)
        o.pop("budget_total", None)
        for t in o.get("tasks", []):
            t.pop("price", None)
            t.pop("total", None)
        for m in o.get("materials", []):
            m.pop("unit_price", None)
            m.pop("total", None)
    
    return o

@api_router.put("/orders/{order_id}")
async def update_order(order_id: str, data: WorkOrderUpdate, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    
    ud = {k: v for k, v in data.dict().items() if v is not None}
    
    # Check photo permission
    if "photos" in ud:
        if not perms.get("puede_añadir_fotos") and not perms.get("es_admin") and user.get("role") != "admin":
            raise HTTPException(403, "No tienes permiso para añadir fotos")
    
    # Check materials permission
    if "materials" in ud:
        if not perms.get("puede_asignar_materiales") and not perms.get("es_admin") and user.get("role") != "admin":
            raise HTTPException(403, "No tienes permiso para asignar materiales")
    
    if "tasks" in ud:
        ud["tasks_total"] = sum(t.get("total", 0) for t in ud["tasks"])
    if "materials" in ud:
        ud["materials_total"] = sum(m.get("total", 0) for m in ud["materials"])
    
    # Recalculate budget
    ex = await db.orders.find_one({"id": order_id})
    if ex:
        tt = ud.get("tasks_total", ex.get("tasks_total", 0))
        mt = ud.get("materials_total", ex.get("materials_total", 0))
        lt = ex.get("labor_total", 0)
        ud["budget_total"] = tt + mt + lt
    
    ud["updated_at"] = datetime.now(timezone.utc).isoformat()
    r = await db.orders.update_one({"id": order_id}, {"$set": ud})
    if r.matched_count == 0:
        raise HTTPException(404, "Orden no encontrada")
    return await db.orders.find_one({"id": order_id}, {"_id": 0})

@api_router.post("/orders/{order_id}/finalize")
async def finalize_order(order_id: str, authorization: str = Header(None)):
    """Finalize an order - stops all worklogs and sets status to finalizado"""
    user = await get_current_user(authorization)
    
    # Stop all active worklogs for this order
    now = datetime.now(timezone.utc)
    active = await db.order_worklogs.find({"order_id": order_id, "end_time": None}).to_list(100)
    for wl in active:
        start = datetime.fromisoformat(wl["start_time"])
        duration = (now - start).total_seconds() / 60
        await db.order_worklogs.update_one({"id": wl["id"]}, {"$set": {"end_time": now.isoformat(), "duration_minutes": round(duration, 1)}})
    
    # Recalculate totals and update status
    await recalculate_order_totals(order_id)
    await db.orders.update_one({"id": order_id}, {"$set": {"status": "finalizado", "updated_at": now.isoformat()}})
    
    return await db.orders.find_one({"id": order_id}, {"_id": 0})

@api_router.post("/orders/{order_id}/deliver")
async def deliver_order(order_id: str, authorization: str = Header(None)):
    """Mark order as delivered"""
    await get_current_user(authorization)
    now = datetime.now(timezone.utc).isoformat()
    await db.orders.update_one({"id": order_id}, {"$set": {"status": "entregado", "updated_at": now}})
    return await db.orders.find_one({"id": order_id}, {"_id": 0})

@api_router.delete("/orders/{order_id}")
async def delete_order(order_id: str, authorization: str = Header(None)):
    await verify_admin(authorization)
    r = await db.orders.delete_one({"id": order_id})
    if r.deleted_count == 0:
        raise HTTPException(404)
    return {"message": "Orden eliminada"}

# ─── Per-Order Work Log (Fichaje en OR) ───

@api_router.post("/orders/{order_id}/worklog/start")
async def start_worklog(order_id: str, data: WorkLogStart, authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    
    if not perms.get("puede_fichar") and not perms.get("es_admin") and user.get("role") != "admin":
        raise HTTPException(403, "No tienes permiso para fichar")
    
    # Check if already clocked in this order
    active = await db.order_worklogs.find_one({"order_id": order_id, "employee_id": data.employee_id, "end_time": None})
    if active:
        raise HTTPException(400, "Ya estás fichado en esta orden")
    
    # Auto-close any other active worklogs for this employee
    now = datetime.now(timezone.utc)
    other_active = await db.order_worklogs.find({"employee_id": data.employee_id, "end_time": None}).to_list(100)
    for wl in other_active:
        start = datetime.fromisoformat(wl["start_time"])
        duration = (now - start).total_seconds() / 60
        await db.order_worklogs.update_one({"id": wl["id"]}, {"$set": {"end_time": now.isoformat(), "duration_minutes": round(duration, 1)}})
        # Recalculate that order's totals
        await recalculate_order_totals(wl["order_id"])
    
    # Start new worklog
    wl_id = str(uuid.uuid4())
    doc = {"id": wl_id, "order_id": order_id, "employee_id": data.employee_id, "employee_name": data.employee_name, "start_time": now.isoformat(), "end_time": None, "duration_minutes": 0}
    await db.order_worklogs.insert_one(doc)
    
    # Update order status to en_curso
    await db.orders.update_one({"id": order_id}, {"$set": {"status": "en_curso", "updated_at": now.isoformat()}})
    
    doc.pop("_id", None)
    return doc

@api_router.post("/orders/{order_id}/worklog/stop")
async def stop_worklog(order_id: str, data: WorkLogStart, authorization: str = Header(None)):
    active = await db.order_worklogs.find_one({"order_id": order_id, "employee_id": data.employee_id, "end_time": None})
    if not active:
        raise HTTPException(400, "No estás fichado en esta orden")
    now = datetime.now(timezone.utc)
    start = datetime.fromisoformat(active["start_time"])
    duration = (now - start).total_seconds() / 60
    await db.order_worklogs.update_one({"id": active["id"]}, {"$set": {"end_time": now.isoformat(), "duration_minutes": round(duration, 1)}})
    
    # Recalculate order totals
    await recalculate_order_totals(order_id)
    
    # Check if any active worklogs remain - if not, set to pendiente
    remaining = await db.order_worklogs.count_documents({"order_id": order_id, "end_time": None})
    if remaining == 0:
        order = await db.orders.find_one({"id": order_id})
        if order and order.get("status") == "en_curso":
            await db.orders.update_one({"id": order_id}, {"$set": {"status": "pendiente", "updated_at": now.isoformat()}})
    
    doc = await db.order_worklogs.find_one({"id": active["id"]}, {"_id": 0})
    return doc

@api_router.get("/orders/{order_id}/worklog")
async def get_order_worklogs(order_id: str):
    logs = await db.order_worklogs.find({"order_id": order_id}, {"_id": 0}).sort("start_time", -1).to_list(200)
    return logs

@api_router.get("/orders/{order_id}/worklog/active")
async def get_active_worklogs(order_id: str):
    active = await db.order_worklogs.find({"order_id": order_id, "end_time": None}, {"_id": 0}).to_list(50)
    return active

# ─── General Clock (Fichaje General - Solo No Productivo) ───

@api_router.post("/clock")
async def clock_action(data: ClockAction):
    """General clock - for breaks, meals, end of day (non-productive only)"""
    employee_id = data.employee_id
    clock_type = data.clock_type  # comida / fin_jornada / no_productivo
    now = datetime.now(timezone.utc)
    
    # If fin_jornada or comida, close all order worklogs for this employee
    if clock_type in ["fin_jornada", "comida"]:
        active_order_wls = await db.order_worklogs.find({"employee_id": employee_id, "end_time": None}).to_list(100)
        for wl in active_order_wls:
            start = datetime.fromisoformat(wl["start_time"])
            duration = (now - start).total_seconds() / 60
            await db.order_worklogs.update_one({"id": wl["id"]}, {"$set": {"end_time": now.isoformat(), "duration_minutes": round(duration, 1)}})
            await recalculate_order_totals(wl["order_id"])
    
    # Toggle general clock
    last = await db.clock_records.find_one({"employee_id": employee_id}, sort=[("timestamp", -1)])
    action_type = "entrada" if (not last or last.get("action_type") == "salida") else "salida"
    
    doc = {"id": str(uuid.uuid4()), "employee_id": employee_id, "employee_name": data.employee_name, "action_type": action_type, "clock_type": clock_type, "timestamp": now.isoformat()}
    await db.clock_records.insert_one(doc)
    doc.pop("_id", None)
    return doc

@api_router.get("/clock/records/{employee_id}")
async def get_clock_records(employee_id: str):
    return await db.clock_records.find({"employee_id": employee_id}, {"_id": 0}).sort("timestamp", -1).to_list(100)

@api_router.get("/clock/status/{employee_id}")
async def get_clock_status(employee_id: str):
    last = await db.clock_records.find_one({"employee_id": employee_id}, {"_id": 0}, sort=[("timestamp", -1)])
    active_order = await db.order_worklogs.find_one({"employee_id": employee_id, "end_time": None}, {"_id": 0})
    return {"is_clocked_in": last is not None and last.get("action_type") == "entrada", "last_record": last, "active_order_worklog": active_order}

# ─── Registry (Registros de Horas) ───

@api_router.get("/admin/registry")
async def get_registry(start_date: Optional[str] = None, end_date: Optional[str] = None, employee_id: Optional[str] = None, authorization: str = Header(None)):
    """Get work registry for admins"""
    await verify_admin(authorization)
    
    # Default to last 30 days
    if not end_date:
        end_date = datetime.now(timezone.utc).isoformat()
    if not start_date:
        start_date = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    
    q = {"start_time": {"$gte": start_date, "$lte": end_date}}
    if employee_id:
        q["employee_id"] = employee_id
    
    # Get order worklogs
    order_worklogs = await db.order_worklogs.find(q, {"_id": 0}).sort("start_time", -1).to_list(1000)
    
    # Get general clock records
    clock_q = {"timestamp": {"$gte": start_date, "$lte": end_date}}
    if employee_id:
        clock_q["employee_id"] = employee_id
    clock_records = await db.clock_records.find(clock_q, {"_id": 0}).sort("timestamp", -1).to_list(1000)
    
    # Get employees for reference
    employees = await db.employees.find({}, {"_id": 0, "password_hash": 0}).to_list(100)
    emp_map = {e["id"]: e for e in employees}
    
    # Calculate summaries per employee
    summaries = {}
    for wl in order_worklogs:
        eid = wl["employee_id"]
        if eid not in summaries:
            summaries[eid] = {"employee_id": eid, "employee_name": wl.get("employee_name", ""), "total_productive_minutes": 0, "orders_worked": set(), "worklogs": []}
        summaries[eid]["total_productive_minutes"] += wl.get("duration_minutes", 0)
        summaries[eid]["orders_worked"].add(wl.get("order_id", ""))
        summaries[eid]["worklogs"].append(wl)
    
    # Convert sets to lists for JSON
    for s in summaries.values():
        s["orders_worked"] = list(s["orders_worked"])
        s["total_productive_hours"] = round(s["total_productive_minutes"] / 60, 2)
    
    return {
        "start_date": start_date,
        "end_date": end_date,
        "order_worklogs": order_worklogs,
        "clock_records": clock_records,
        "employee_summaries": list(summaries.values()),
        "employees": employees
    }

@api_router.get("/admin/registry/employee/{employee_id}")
async def get_employee_registry(employee_id: str, start_date: Optional[str] = None, end_date: Optional[str] = None, authorization: str = Header(None)):
    """Get detailed registry for a specific employee"""
    await verify_admin(authorization)
    
    if not end_date:
        end_date = datetime.now(timezone.utc).isoformat()
    if not start_date:
        start_date = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    
    # Get order worklogs
    order_worklogs = await db.order_worklogs.find({
        "employee_id": employee_id,
        "start_time": {"$gte": start_date, "$lte": end_date}
    }, {"_id": 0}).sort("start_time", -1).to_list(500)
    
    # Get clock records
    clock_records = await db.clock_records.find({
        "employee_id": employee_id,
        "timestamp": {"$gte": start_date, "$lte": end_date}
    }, {"_id": 0}).sort("timestamp", -1).to_list(500)
    
    # Get employee info
    employee = await db.employees.find_one({"id": employee_id}, {"_id": 0, "password_hash": 0})
    
    # Group by day
    days = {}
    for wl in order_worklogs:
        day = wl["start_time"][:10]
        if day not in days:
            days[day] = {"date": day, "productive_minutes": 0, "worklogs": [], "clock_records": []}
        days[day]["productive_minutes"] += wl.get("duration_minutes", 0)
        days[day]["worklogs"].append(wl)
    
    for cr in clock_records:
        day = cr["timestamp"][:10]
        if day not in days:
            days[day] = {"date": day, "productive_minutes": 0, "worklogs": [], "clock_records": []}
        days[day]["clock_records"].append(cr)
    
    # Calculate hours
    for d in days.values():
        d["productive_hours"] = round(d["productive_minutes"] / 60, 2)
    
    total_minutes = sum(wl.get("duration_minutes", 0) for wl in order_worklogs)
    
    return {
        "employee": employee,
        "start_date": start_date,
        "end_date": end_date,
        "total_productive_minutes": total_minutes,
        "total_productive_hours": round(total_minutes / 60, 2),
        "days": sorted(days.values(), key=lambda x: x["date"], reverse=True),
        "order_worklogs": order_worklogs,
        "clock_records": clock_records
    }

# ─── Dashboard ───

@api_router.get("/dashboard")
async def get_dashboard(authorization: str = Header(None)):
    user = await get_current_user(authorization)
    perms = user.get("permissions", {})
    
    total = await db.orders.count_documents({})
    pendiente = await db.orders.count_documents({"status": "pendiente"})
    en_curso = await db.orders.count_documents({"status": "en_curso"})
    finalizado = await db.orders.count_documents({"status": "finalizado"})
    entregado = await db.orders.count_documents({"status": "entregado"})
    
    recent = await db.orders.find({}, {"_id": 0, "photos": 0}).sort("created_at", -1).limit(5).to_list(5)
    
    # Remove prices for non-authorized users
    if not perms.get("puede_ver_precios") and not perms.get("es_admin") and user.get("role") != "admin":
        for o in recent:
            o.pop("tasks_total", None)
            o.pop("materials_total", None)
            o.pop("labor_total", None)
            o.pop("budget_total", None)
    
    result = {"total_orders": total, "pendiente": pendiente, "en_curso": en_curso, "finalizado": finalizado, "entregado": entregado, "recent_orders": recent}
    
    # Only show revenue to admins
    if perms.get("puede_ver_precios") or perms.get("es_admin") or user.get("role") == "admin":
        pipeline = [{"$match": {"status": "entregado"}}, {"$group": {"_id": None, "total": {"$sum": "$budget_total"}}}]
        rev = await db.orders.aggregate(pipeline).to_list(1)
        result["total_revenue"] = rev[0]["total"] if rev else 0
    
    return result

# ─── PDF Generation ───

CATEGORY_LABELS = {"mecanica": "Mecánica", "chapa": "Chapa", "pintura": "Pintura", "electricidad": "Electricidad"}
STATUS_LABELS_MAP = {"pendiente": "Pendiente", "en_curso": "En Curso", "finalizado": "Finalizado", "entregado": "Entregado"}
CLIENT_TYPE_LABELS = {"particular": "Particular", "seguro": "Aseguradora"}
PAYMENT_METHOD_LABELS = {"efectivo": "Efectivo", "tarjeta": "Tarjeta", "transferencia": "Transferencia", "": "No especificado"}
PAYMENT_STATUS_LABELS = {"pendiente": "Pendiente de pago", "pagado": "Pagado"}

def generate_order_pdf(order: dict) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_fill_color(30, 30, 30)
    pdf.rect(0, 0, 210, 35, 'F')
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(255, 159, 28)
    pdf.cell(0, 15, safe_text("ORDEN DE TRABAJO"), ln=True, align="C")
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 10, safe_text(order.get("or_number", "")), ln=True, align="C")
    pdf.ln(8)
    pdf.set_text_color(50, 50, 50)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, safe_text(f"Estado: {STATUS_LABELS_MAP.get(order.get('status',''), order.get('status',''))}"), ln=True)
    pdf.ln(3)
    pdf.set_fill_color(240, 240, 240)
    pdf.cell(0, 8, safe_text("  CLIENTE"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, safe_text(f"  Nombre: {order.get('client_name', '')}"), ln=True)
    if order.get("client_dni"): pdf.cell(0, 7, safe_text(f"  DNI: {order['client_dni']}"), ln=True)
    if order.get("client_phone"): pdf.cell(0, 7, safe_text(f"  Teléfono: {order['client_phone']}"), ln=True)
    pdf.cell(0, 7, safe_text(f"  Tipo: {CLIENT_TYPE_LABELS.get(order.get('client_type',''), order.get('client_type',''))}"), ln=True)
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, safe_text("  VEHÍCULO"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 11)
    v = f"{order.get('vehicle_make', '')} {order.get('vehicle_model', '')}".strip()
    if v: pdf.cell(0, 7, safe_text(f"  Marca/Modelo: {v}"), ln=True)
    pdf.cell(0, 7, safe_text(f"  Matrícula: {order.get('vehicle_plate', '')}"), ln=True)
    extras = []
    if order.get("vehicle_color"): extras.append(f"Color: {order['vehicle_color']}")
    if order.get("vehicle_year"): extras.append(f"Año: {order['vehicle_year']}")
    if extras: pdf.cell(0, 7, safe_text(f"  {' | '.join(extras)}"), ln=True)
    pdf.ln(3)
    if order.get("work_description"):
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  DESCRIPCIÓN"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, safe_text(f"  {order['work_description']}"))
        pdf.ln(3)
    tasks = order.get("tasks", [])
    if tasks:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  TAREAS"), ln=True, fill=True)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(80, 7, safe_text("  Tarea"), border=1)
        pdf.cell(25, 7, safe_text("Tipo"), border=1, align="C")
        pdf.cell(20, 7, safe_text("Horas"), border=1, align="C")
        pdf.cell(25, 7, safe_text("Precio"), border=1, align="C")
        pdf.cell(30, 7, safe_text("Total"), border=1, align="C")
        pdf.ln()
        pdf.set_font("Helvetica", "", 9)
        for t in tasks:
            pdf.cell(80, 7, safe_text(f"  {t.get('name','')}"), border=1)
            pdf.cell(25, 7, safe_text(t.get('price_type','fijo')), border=1, align="C")
            h = t.get('hours', 0)
            pdf.cell(20, 7, safe_text(f"{h}h" if h else "-"), border=1, align="C")
            pdf.cell(25, 7, safe_text(f"{t.get('price',0):.2f}"), border=1, align="C")
            pdf.cell(30, 7, safe_text(f"{t.get('total',0):.2f}"), border=1, align="C")
            pdf.ln()
        pdf.ln(3)
    materials = order.get("materials", [])
    if materials:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  MATERIALES Y PIEZAS"), ln=True, fill=True)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(70, 7, safe_text("  Material"), border=1)
        pdf.cell(20, 7, safe_text("Cant."), border=1, align="C")
        pdf.cell(30, 7, safe_text("P. Unidad"), border=1, align="C")
        pdf.cell(30, 7, safe_text("Total"), border=1, align="C")
        pdf.ln()
        pdf.set_font("Helvetica", "", 9)
        for m in materials:
            pdf.cell(70, 7, safe_text(f"  {m.get('name','')}"), border=1)
            pdf.cell(20, 7, safe_text(str(m.get('quantity',1))), border=1, align="C")
            pdf.cell(30, 7, safe_text(f"{m.get('unit_price',0):.2f}"), border=1, align="C")
            pdf.cell(30, 7, safe_text(f"{m.get('total',0):.2f}"), border=1, align="C")
            pdf.ln()
        pdf.ln(3)
    
    # Labor
    labor_total = order.get("labor_total", 0)
    if labor_total > 0:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  MANO DE OBRA"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 7, safe_text(f"  Total horas fichadas: {labor_total:.2f} EUR"), ln=True)
        pdf.ln(3)
    
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_fill_color(255, 159, 28)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(0, 10, safe_text(f"  TOTAL: {order.get('budget_total', 0):.2f} EUR"), ln=True, fill=True)
    pdf.set_text_color(50, 50, 50)
    pdf.ln(3)
    
    # Payment info
    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, safe_text("  PAGO"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, safe_text(f"  Método: {PAYMENT_METHOD_LABELS.get(order.get('payment_method',''), order.get('payment_method',''))}"), ln=True)
    pdf.cell(0, 7, safe_text(f"  Estado: {PAYMENT_STATUS_LABELS.get(order.get('payment_status',''), order.get('payment_status',''))}"), ln=True)
    pdf.ln(3)
    
    emps = order.get("assigned_employees", [])
    if emps:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  EMPLEADOS"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 11)
        for e in emps: pdf.cell(0, 7, safe_text(f"  - {e.get('employee_name','')} ({e.get('role','')})"), ln=True)
        pdf.ln(3)
    if order.get("observations"):
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, safe_text("  OBSERVACIONES"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, safe_text(f"  {order['observations']}"))
    return pdf.output()

@api_router.get("/orders/{order_id}/pdf")
async def get_order_pdf(order_id: str, authorization: str = Header(None)):
    await verify_admin(authorization)
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o: raise HTTPException(404)
    return Response(content=bytes(generate_order_pdf(o)), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename={o['or_number']}.pdf"})

def generate_invoice_pdf(order: dict, iva_rate: float = DEFAULT_IVA_RATE) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    or_num = order.get("or_number", "OR-0000")
    inv_num = or_num.replace("OR-", "FACT-")

    pdf.set_fill_color(30, 30, 30)
    pdf.rect(0, 0, 210, 40, 'F')
    pdf.set_font("Helvetica", "B", 24)
    pdf.set_text_color(255, 159, 28)
    pdf.cell(0, 18, safe_text("FACTURA"), ln=True, align="C")
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 10, safe_text(inv_num), ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 8, safe_text(f"Fecha: {datetime.now().strftime('%d/%m/%Y')}"), ln=True, align="C")
    pdf.ln(6)
    pdf.set_text_color(50, 50, 50)

    pdf.set_font("Helvetica", "B", 12)
    pdf.set_fill_color(240, 240, 240)
    pdf.cell(0, 8, safe_text("  DATOS DEL CLIENTE"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, safe_text(f"  Nombre: {order.get('client_name','')}"), ln=True)
    if order.get("client_dni"): pdf.cell(0, 7, safe_text(f"  DNI: {order['client_dni']}"), ln=True)
    if order.get("client_phone"): pdf.cell(0, 7, safe_text(f"  Teléfono: {order['client_phone']}"), ln=True)
    pdf.cell(0, 7, safe_text(f"  Tipo: {CLIENT_TYPE_LABELS.get(order.get('client_type',''), order.get('client_type',''))}"), ln=True)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, safe_text("  VEHÍCULO"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 11)
    v = f"{order.get('vehicle_make','')} {order.get('vehicle_model','')}".strip()
    if v: pdf.cell(0, 7, safe_text(f"  {v}"), ln=True)
    pdf.cell(0, 7, safe_text(f"  Matrícula: {order.get('vehicle_plate','')}"), ln=True)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, safe_text(f"  REFERENCIA: {or_num}"), ln=True, fill=True)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(50, 50, 50)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(90, 8, safe_text("  Concepto"), border=1, fill=True)
    pdf.cell(20, 8, safe_text("Cant."), border=1, align="C", fill=True)
    pdf.cell(30, 8, safe_text("P. Unitario"), border=1, align="C", fill=True)
    pdf.cell(30, 8, safe_text("Total"), border=1, align="C", fill=True)
    pdf.ln()
    pdf.set_text_color(50, 50, 50)
    pdf.set_font("Helvetica", "", 9)

    tasks = order.get("tasks", [])
    for t in tasks:
        h = t.get("hours", 0)
        qty = h if t.get("price_type") == "hora" and h > 0 else 1
        unit_p = t.get("price", 0)
        total_p = t.get("total", 0)
        label = t.get("name", "")
        if t.get("price_type") == "hora": label += f" ({h}h)"
        pdf.cell(90, 7, safe_text(f"  {label}"), border=1)
        pdf.cell(20, 7, safe_text(f"{qty}"), border=1, align="C")
        pdf.cell(30, 7, safe_text(f"{unit_p:.2f} EUR"), border=1, align="C")
        pdf.cell(30, 7, safe_text(f"{total_p:.2f} EUR"), border=1, align="C")
        pdf.ln()

    materials = order.get("materials", [])
    for m in materials:
        pdf.cell(90, 7, safe_text(f"  {m.get('name','')}"), border=1)
        pdf.cell(20, 7, safe_text(str(m.get("quantity", 1))), border=1, align="C")
        pdf.cell(30, 7, safe_text(f"{m.get('unit_price',0):.2f} EUR"), border=1, align="C")
        pdf.cell(30, 7, safe_text(f"{m.get('total',0):.2f} EUR"), border=1, align="C")
        pdf.ln()
    
    # Labor
    labor_total = order.get("labor_total", 0)
    if labor_total > 0:
        pdf.cell(90, 7, safe_text("  Mano de obra (horas fichadas)"), border=1)
        pdf.cell(20, 7, safe_text("-"), border=1, align="C")
        pdf.cell(30, 7, safe_text("-"), border=1, align="C")
        pdf.cell(30, 7, safe_text(f"{labor_total:.2f} EUR"), border=1, align="C")
        pdf.ln()

    pdf.ln(3)

    subtotal = order.get("budget_total", 0)
    iva_decimal = iva_rate / 100
    iva_amount = subtotal * iva_decimal
    total_con_iva = subtotal + iva_amount

    pdf.set_font("Helvetica", "", 11)
    pdf.cell(140, 8, safe_text("Subtotal (sin IVA):"), align="R")
    pdf.cell(30, 8, safe_text(f"{subtotal:.2f} EUR"), align="R")
    pdf.ln()
    pdf.cell(140, 8, safe_text(f"IVA ({int(iva_rate)}%):"), align="R")
    pdf.cell(30, 8, safe_text(f"{iva_amount:.2f} EUR"), align="R")
    pdf.ln()

    pdf.set_font("Helvetica", "B", 14)
    pdf.set_fill_color(255, 159, 28)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(140, 12, safe_text("TOTAL (con IVA):"), align="R", fill=True)
    pdf.cell(30, 12, safe_text(f"{total_con_iva:.2f} EUR"), align="R", fill=True)
    pdf.ln(10)
    
    # Payment info
    pdf.set_text_color(50, 50, 50)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, safe_text(f"Método de pago: {PAYMENT_METHOD_LABELS.get(order.get('payment_method',''), order.get('payment_method',''))}"), ln=True, align="C")
    pdf.cell(0, 6, safe_text(f"Estado: {PAYMENT_STATUS_LABELS.get(order.get('payment_status',''), order.get('payment_status',''))}"), ln=True, align="C")
    pdf.ln(5)

    pdf.set_text_color(130, 130, 130)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 6, safe_text(f"Factura generada el {datetime.now().strftime('%d/%m/%Y %H:%M')}"), ln=True, align="C")
    pdf.cell(0, 6, safe_text(f"Referencia: {or_num} | {inv_num}"), ln=True, align="C")

    return pdf.output()

async def get_iva_rate() -> float:
    config = await db.system_config.find_one({"name": "main"})
    return config.get("iva_rate", DEFAULT_IVA_RATE) if config else DEFAULT_IVA_RATE

@api_router.get("/orders/{order_id}/invoice-pdf")
async def get_invoice_pdf(order_id: str, authorization: str = Header(None)):
    await verify_admin(authorization)
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o: raise HTTPException(404)
    iva_rate = await get_iva_rate()
    inv_num = o.get("or_number", "").replace("OR-", "FACT-")
    return Response(content=bytes(generate_invoice_pdf(o, iva_rate)), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename={inv_num}.pdf"})

# ─── Registry PDF ───

def generate_registry_pdf(data: dict) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    
    pdf.set_fill_color(30, 30, 30)
    pdf.rect(0, 0, 210, 30, 'F')
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(255, 159, 28)
    pdf.cell(0, 20, safe_text("REGISTRO DE HORAS"), ln=True, align="C")
    pdf.ln(5)
    pdf.set_text_color(50, 50, 50)
    
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, safe_text(f"Periodo: {data.get('start_date', '')[:10]} - {data.get('end_date', '')[:10]}"), ln=True, align="C")
    pdf.ln(5)
    
    for summary in data.get("employee_summaries", []):
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_fill_color(240, 240, 240)
        pdf.cell(0, 8, safe_text(f"  {summary.get('employee_name', 'Empleado')}"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, safe_text(f"  Horas productivas: {summary.get('total_productive_hours', 0)} horas"), ln=True)
        pdf.cell(0, 6, safe_text(f"  Órdenes trabajadas: {len(summary.get('orders_worked', []))}"), ln=True)
        pdf.ln(3)
    
    pdf.ln(5)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(130, 130, 130)
    pdf.cell(0, 6, safe_text(f"Generado el {datetime.now().strftime('%d/%m/%Y %H:%M')}"), ln=True, align="C")
    
    return pdf.output()

@api_router.get("/admin/registry/pdf")
async def get_registry_pdf(start_date: Optional[str] = None, end_date: Optional[str] = None, authorization: str = Header(None)):
    await verify_admin(authorization)
    
    # Get registry data
    if not end_date:
        end_date = datetime.now(timezone.utc).isoformat()
    if not start_date:
        start_date = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    
    q = {"start_time": {"$gte": start_date, "$lte": end_date}}
    order_worklogs = await db.order_worklogs.find(q, {"_id": 0}).to_list(1000)
    
    summaries = {}
    for wl in order_worklogs:
        eid = wl["employee_id"]
        if eid not in summaries:
            summaries[eid] = {"employee_id": eid, "employee_name": wl.get("employee_name", ""), "total_productive_minutes": 0, "orders_worked": set()}
        summaries[eid]["total_productive_minutes"] += wl.get("duration_minutes", 0)
        summaries[eid]["orders_worked"].add(wl.get("order_id", ""))
    
    for s in summaries.values():
        s["orders_worked"] = list(s["orders_worked"])
        s["total_productive_hours"] = round(s["total_productive_minutes"] / 60, 2)
    
    data = {
        "start_date": start_date,
        "end_date": end_date,
        "employee_summaries": list(summaries.values())
    }
    
    return Response(content=bytes(generate_registry_pdf(data)), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename=registro_horas.pdf"})

@api_router.get("/")
async def root():
    return {"message": "Taller API v4"}

app.include_router(api_router)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
