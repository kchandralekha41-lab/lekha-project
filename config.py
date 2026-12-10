import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "findora.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
SECRET_KEY_FILE = os.path.join(BASE_DIR, ".secret_key")

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload

CATEGORIES = [
    "Bags & Backpacks",
    "Electronics",
    "ID Cards & Wallets",
    "Keys & Accessories",
    "Books & Stationery",
    "Clothing & Wearables",
    "Other",
]

RELATED_CATEGORIES = {
    "Bags & Backpacks": {"Books & Stationery", "Clothing & Wearables"},
    "Books & Stationery": {"Bags & Backpacks"},
    "Electronics": {"Keys & Accessories", "Bags & Backpacks"},
    "ID Cards & Wallets": {"Keys & Accessories", "Bags & Backpacks"},
    "Keys & Accessories": {"ID Cards & Wallets", "Electronics"},
    "Clothing & Wearables": {"Bags & Backpacks"},
}

CAMPUS_ZONES = [
    {"name": "Central Library", "x": 240, "y": 170, "code": "LIB"},
    {"name": "Main Quad", "x": 400, "y": 230, "code": "QUAD"},
    {"name": "Science & Engineering Block", "x": 160, "y": 315, "code": "SCI"},
    {"name": "Student Cafeteria", "x": 430, "y": 105, "code": "CAFE"},
    {"name": "Hostel / Dormitory Wing", "x": 640, "y": 150, "code": "DORM"},
    {"name": "Sports Complex", "x": 645, "y": 345, "code": "SPRT"},
    {"name": "Auditorium & Innovation Hub", "x": 355, "y": 365, "code": "AUDI"},
    {"name": "Campus Bus Bay & Gate", "x": 115, "y": 95, "code": "GATE"},
]

ZONE_COORDS = {z["name"]: (z["x"], z["y"]) for z in CAMPUS_ZONES}

RECOVERY_STAGES = [
    "ai_matched",
    "verification_pending",
    "verified",
    "handover_scheduled",
    "recovered",
]


def get_secret_key() -> str:
    """Load secret key from env or local untracked .secret_key file."""
    env_key = os.environ.get("FINDORA_SECRET_KEY")
    if env_key:
        return env_key
    if os.path.exists(SECRET_KEY_FILE):
        with open(SECRET_KEY_FILE, "r", encoding="utf-8") as f:
            key = f.read().strip()
            if key:
                return key
    key = secrets.token_hex(32)
    with open(SECRET_KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key)
    return key
