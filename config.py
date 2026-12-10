import hashlib
import os
import secrets
import tempfile

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
IS_WRITABLE_ROOT = (not IS_SERVERLESS) and os.access(BASE_DIR, os.W_OK)

DATA_DIR = os.environ.get("FINDORA_DATA_DIR") or (
    BASE_DIR if IS_WRITABLE_ROOT else os.path.join(tempfile.gettempdir(), "findora_data")
)
os.makedirs(DATA_DIR, exist_ok=True)

DB_PATH = os.path.join(DATA_DIR, "findora.db")
UPLOAD_FOLDER = (
    os.path.join(BASE_DIR, "static", "uploads")
    if IS_WRITABLE_ROOT
    else os.path.join(DATA_DIR, "uploads")
)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
SECRET_KEY_FILE = os.path.join(DATA_DIR, ".secret_key")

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
    """Load secret key from env, writable local file, or deterministic serverless fallback."""
    env_key = os.environ.get("FINDORA_SECRET_KEY")
    if env_key:
        return env_key
    if os.path.exists(SECRET_KEY_FILE):
        try:
            with open(SECRET_KEY_FILE, "r", encoding="utf-8") as f:
                key = f.read().strip()
                if key:
                    return key
        except OSError:
            pass
    if IS_SERVERLESS:
        seed_src = "|".join(
            [
                os.environ.get("VERCEL_PROJECT_ID", "findora-project"),
                os.environ.get("VERCEL_GIT_COMMIT_SHA", "findora-commit"),
                "findora-serverless-key-v1",
            ]
        )
        return hashlib.sha256(seed_src.encode("utf-8")).hexdigest()
    key = secrets.token_hex(32)
    try:
        with open(SECRET_KEY_FILE, "w", encoding="utf-8") as f:
            f.write(key)
    except OSError:
        pass
    return key
