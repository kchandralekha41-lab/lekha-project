import json
import os
from datetime import date, timedelta
from PIL import Image, ImageDraw
from werkzeug.security import generate_password_hash
from config import UPLOAD_FOLDER
from database import get_db, now_iso
from agents.investigator import ReportInvestigatorAgent
from agents.visual_detective import extract_image_signature
from agents.orchestrator import log_agent_action, run_matching_for_report


def _generate_demo_image(filename: str, bg_color: tuple, shape_fn) -> str:
    """Create a tiny (<8 KB) procedural illustration for demo seed items."""
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    abs_path = os.path.join(UPLOAD_FOLDER, filename)
    if not os.path.exists(abs_path):
        img = Image.new("RGB", (320, 240), bg_color)
        draw = ImageDraw.Draw(img)
        shape_fn(draw)
        img.save(abs_path, format="JPEG", quality=80, optimize=True)
    return f"uploads/{filename}"


def _draw_airpods(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle([105, 55, 215, 185], radius=28, fill=(242, 245, 250), outline=(148, 163, 184), width=3)
    draw.line([105, 100, 215, 100], fill=(148, 163, 184), width=3)
    draw.ellipse([154, 128, 166, 140], fill=(34, 211, 238))
    draw.ellipse([115, 68, 130, 83], fill=(139, 92, 246))


def _draw_wallet(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle([70, 65, 250, 175], radius=14, fill=(132, 78, 42), outline=(88, 48, 24), width=4)
    draw.rectangle([75, 115, 245, 125], fill=(95, 52, 26))
    draw.rounded_rectangle([185, 98, 255, 142], radius=8, fill=(110, 62, 32), outline=(234, 179, 8), width=2)


def _draw_calculator(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle([105, 32, 215, 208], radius=12, fill=(45, 55, 72), outline=(148, 163, 184), width=3)
    draw.rectangle([120, 48, 200, 86], fill=(163, 210, 185))
    for r in range(4):
        for c in range(4):
            x = 122 + c * 20
            y = 102 + r * 24
            fill = (6, 182, 212) if (r == 3 and c == 3) else (100, 116, 139)
            draw.rounded_rectangle([x, y, x + 15, y + 16], radius=3, fill=fill)


def _draw_bottle(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle([136, 30, 184, 58], radius=6, fill=(30, 41, 59))
    draw.rounded_rectangle([124, 56, 196, 206], radius=22, fill=(195, 206, 220), outline=(100, 116, 139), width=3)
    draw.rectangle([124, 108, 196, 144], fill=(6, 182, 212))


def seed_database_if_empty() -> None:
    """Populate initial demo accounts and sample campus items only when database is empty."""
    conn = get_db()
    try:
        user_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if user_count > 0:
            return

        now = now_iso()
        demo_users = [
            ("STU2026101", "Aarav Mehta", "aarav@campus.edu", generate_password_hash("student123", method="pbkdf2:sha256"), "Computer Science", "+91-98100-11223", "student", 1),
            ("STU2026102", "Priya Nair", "priya@campus.edu", generate_password_hash("student123", method="pbkdf2:sha256"), "Electronics & Comm.", "+91-98100-44556", "student", 1),
            ("STU2026103", "Rohan Verma", "rohan@campus.edu", generate_password_hash("student123", method="pbkdf2:sha256"), "Mechanical Eng.", "+91-98100-77889", "student", 1),
            ("ADM2026001", "Inspector Maya Rao", "admin@findora.edu", generate_password_hash("admin123", method="pbkdf2:sha256"), "Campus Security & AI Ops", "+91-98100-00001", "admin", 1),
        ]
        conn.executemany(
            """
            INSERT INTO users (student_id, full_name, email, password_hash, department, phone, role, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(sid, name, email, pw, dept, phone, role, demo, now) for sid, name, email, pw, dept, phone, role, demo in demo_users],
        )
        conn.commit()

        users = {r["email"]: r["id"] for r in conn.execute("SELECT id, email FROM users").fetchall()}

        img_airpods = _generate_demo_image("demo_airpods.jpg", (15, 23, 42), _draw_airpods)
        img_wallet = _generate_demo_image("demo_wallet.jpg", (24, 24, 38), _draw_wallet)
        img_calc = _generate_demo_image("demo_calculator.jpg", (17, 24, 39), _draw_calculator)
        img_bottle = _generate_demo_image("demo_bottle.jpg", (15, 28, 46), _draw_bottle)

        today = date.today()
        d_2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")
        d_1 = (today - timedelta(days=1)).strftime("%Y-%m-%d")
        d_0 = today.strftime("%Y-%m-%d")

        investigator = ReportInvestigatorAgent()

        sample_reports = [
            {
                "report_code": "L-1001",
                "user_id": users["aarav@campus.edu"],
                "report_type": "lost",
                "item_name": "White Wireless Earbuds Case",
                "category": "Electronics",
                "description": "White compact wireless earbuds charging case lost after the afternoon algorithms lecture. Has a small purple galaxy sticker on the lid.",
                "unique_features": "Purple galaxy sticker on top lid, faint scratch near USB-C port",
                "brand_color": "White / Apple AirPods",
                "private_secret": "Engraved initials A.M. inside the lid hinge",
                "event_date": d_2,
                "location_zone": "Central Library",
                "location_detail": "2nd Floor Quiet Study Desk #14",
                "image_path": img_airpods,
            },
            {
                "report_code": "F-1002",
                "user_id": users["priya@campus.edu"],
                "report_type": "found",
                "item_name": "White Earbuds Charging Case",
                "category": "Electronics",
                "description": "Found a white earbuds charging case near the library reading tables. Noticeable purple sticker on the upper cover.",
                "unique_features": "Purple sticker on lid, cyan LED indicator lights up",
                "brand_color": "White",
                "private_secret": "Initials A.M. visible inside the lid hinge",
                "event_date": d_1,
                "location_zone": "Central Library",
                "location_detail": "Returned to 2nd Floor Help Counter",
                "image_path": img_airpods,
            },
            {
                "report_code": "F-1003",
                "user_id": users["rohan@campus.edu"],
                "report_type": "found",
                "item_name": "Brown Leather Bi-Fold Wallet",
                "category": "ID Cards & Wallets",
                "description": "Found a brown leather wallet on a bench outside the cafeteria during lunch hour. Contains student library slip and transit card.",
                "unique_features": "Gold clasp trim, small embossed compass logo",
                "brand_color": "Brown Leather",
                "private_secret": "Contains blue metro card ending 4421 and gym locker key",
                "event_date": d_1,
                "location_zone": "Student Cafeteria",
                "location_detail": "Outdoor shaded seating bench",
                "image_path": img_wallet,
            },
            {
                "report_code": "L-1004",
                "user_id": users["priya@campus.edu"],
                "report_type": "lost",
                "item_name": "Casio Scientific Calculator fx-991EX",
                "category": "Books & Stationery",
                "description": "Dark grey scientific calculator left behind after the Digital Signal Processing lab quiz.",
                "unique_features": "Cyan '=' button, yellow neon tape on back cover",
                "brand_color": "Dark Grey / Casio",
                "private_secret": "Name 'PRIYA N' written in silver marker under slide cover",
                "event_date": d_1,
                "location_zone": "Science & Engineering Block",
                "location_detail": "Lab Room 304",
                "image_path": img_calc,
            },
            {
                "report_code": "F-1005",
                "user_id": users["aarav@campus.edu"],
                "report_type": "found",
                "item_name": "Silver Insulated Steel Water Bottle",
                "category": "Other",
                "description": "Found a tall silver insulated flask near the basketball court bleachers after evening practice.",
                "unique_features": "Cyan rubber grip band around the middle",
                "brand_color": "Silver / Cyan",
                "private_secret": "Has a tiny dent on the bottom base",
                "event_date": d_0,
                "location_zone": "Sports Complex",
                "location_detail": "Main Basketball Court Bleachers",
                "image_path": img_bottle,
            },
        ]

        inserted_ids = []
        for rep in sample_reports:
            inv = investigator.investigate(rep)
            abs_img = os.path.join(UPLOAD_FOLDER, os.path.basename(rep["image_path"]))
            sig = extract_image_signature(abs_img)
            cur = conn.execute(
                """
                INSERT INTO reports (
                    report_code, user_id, report_type, item_name, category, description,
                    unique_features, brand_color, private_secret, event_date, location_zone,
                    location_detail, image_path, image_signature, extracted_tokens,
                    status, suspicious_flag, suspicion_score, suspicion_reason, is_demo, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 1, ?)
                """,
                (
                    rep["report_code"],
                    rep["user_id"],
                    rep["report_type"],
                    rep["item_name"],
                    rep["category"],
                    rep["description"],
                    rep["unique_features"],
                    rep["brand_color"],
                    rep["private_secret"],
                    rep["event_date"],
                    rep["location_zone"],
                    rep["location_detail"],
                    rep["image_path"],
                    json.dumps(sig),
                    json.dumps(inv["extracted_tokens"]),
                    inv["suspicious_flag"],
                    inv["suspicion_score"],
                    inv["suspicion_reason"],
                    now,
                ),
            )
            rid = cur.lastrowid
            inserted_ids.append(rid)
            log_agent_action(
                conn,
                investigator.NAME,
                inv["log_status"],
                inv["log_summary"],
                inv["log_details"],
                report_id=rid,
            )

        conn.commit()
        # Run genuine AI matching on seeded reports so initial Digital Case File (AirPods) is produced by real logic!
        run_matching_for_report(conn, inserted_ids[0])
        conn.commit()
    finally:
        conn.close()
