import json
import os
import uuid
from functools import wraps
from flask import Flask, jsonify, render_template, request, send_from_directory, session
from itsdangerous import BadSignature, URLSafeSerializer
from werkzeug.security import check_password_hash, generate_password_hash

import config
from config import (
    ALLOWED_EXTENSIONS,
    CAMPUS_ZONES,
    CATEGORIES,
    MAX_CONTENT_LENGTH,
    RECOVERY_STAGES,
    UPLOAD_FOLDER,
    get_secret_key,
)
from database import get_db, init_db, now_iso
from seed import seed_database_if_empty
from agents.orchestrator import (
    investigator,
    log_agent_action,
    recovery_coordinator,
    run_full_scan,
    run_matching_for_report,
    verification_agent,
)
from agents.visual_detective import extract_image_signature, optimize_and_save_image

app = Flask(__name__)
app.config["SECRET_KEY"] = get_secret_key()
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


def ensure_initialized() -> None:
    """Ensure upload folder, SQLite schema, and seed data exist (safe on cold serverless starts)."""
    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    init_db()
    seed_database_if_empty()


ensure_initialized()


@app.before_request
def _ensure_ready_on_request():
    if not os.path.exists(config.DB_PATH):
        ensure_initialized()


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _token_serializer() -> URLSafeSerializer:
    return URLSafeSerializer(app.config["SECRET_KEY"], salt="findora-demo-auth-v1")


def _create_demo_auth_token(user_row: dict) -> str:
    """Create a server-signed token holding ONLY hashed credentials (never plain-text password)."""
    payload = {
        "student_id": user_row["student_id"],
        "full_name": user_row["full_name"],
        "email": user_row["email"],
        "password_hash": user_row["password_hash"],
        "department": user_row.get("department", ""),
        "phone": user_row.get("phone", ""),
        "role": user_row.get("role", "student"),
        "is_demo": user_row.get("is_demo", 0),
        "created_at": user_row.get("created_at", now_iso()),
    }
    return _token_serializer().dumps(payload)


def _verify_demo_auth_token(token: str) -> dict | None:
    if not token or not isinstance(token, str):
        return None
    try:
        data = _token_serializer().loads(token)
        if isinstance(data, dict) and data.get("email") and data.get("password_hash"):
            return data
    except BadSignature:
        return None
    return None


def _rehydrate_user_from_payload(conn, payload: dict) -> dict | None:
    """Restore a signed user record into an ephemeral serverless SQLite instance."""
    existing = conn.execute("SELECT * FROM users WHERE email = ?", (payload["email"],)).fetchone()
    if existing:
        return dict(existing)
    sid = payload["student_id"]
    if conn.execute("SELECT id FROM users WHERE student_id = ?", (sid,)).fetchone():
        sid = f"{sid}_{uuid.uuid4().hex[:4].upper()}"
    cur = conn.execute(
        """
        INSERT INTO users (student_id, full_name, email, password_hash, department, phone, role, is_active, is_demo, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        """,
        (
            sid,
            payload["full_name"],
            payload["email"],
            payload["password_hash"],
            payload.get("department", ""),
            payload.get("phone", ""),
            payload.get("role", "student"),
            payload.get("is_demo", 0),
            payload.get("created_at", now_iso()),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row) if row else None


def current_user_row(conn=None):
    uid = session.get("user_id")
    if not uid:
        return None
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True
    try:
        row = conn.execute(
            "SELECT id, student_id, full_name, email, department, phone, role, is_active, is_demo, created_at FROM users WHERE id = ?",
            (uid,),
        ).fetchone()

        # Guard against ephemeral serverless container resets where user_id is missing or shifted
        sess_email = session.get("user_email")
        if (not row or (sess_email and row["email"] != sess_email)) and session.get("demo_auth_token"):
            payload = _verify_demo_auth_token(session.get("demo_auth_token"))
            if payload and (not sess_email or payload["email"] == sess_email):
                restored = _rehydrate_user_from_payload(conn, payload)
                if restored:
                    session["user_id"] = restored["id"]
                    row = conn.execute(
                        "SELECT id, student_id, full_name, email, department, phone, role, is_active, is_demo, created_at FROM users WHERE id = ?",
                        (restored["id"],),
                    ).fetchone()

        if not row or not row["is_active"]:
            session.clear()
            return None
        return dict(row)
    finally:
        if close_after:
            conn.close()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user_row()
        if not user:
            return jsonify({"error": "Authentication required. Please log in."}), 401
        return fn(user, *args, **kwargs)

    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user_row()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] != "admin":
            return jsonify({"error": "Admin privileges required."}), 403
        return fn(user, *args, **kwargs)

    return wrapper


def _sanitize_report(row: dict, viewer: dict | None, expose_contact: bool = False) -> dict:
    """Protect user privacy: hide private_secret and reporter contact unless authorized."""
    is_owner = viewer is not None and viewer["id"] == row["user_id"]
    is_admin = viewer is not None and viewer["role"] == "admin"

    sig = {}
    try:
        sig = json.loads(row.get("image_signature") or "{}")
    except Exception:
        sig = {}

    tokens = {}
    try:
        tokens = json.loads(row.get("extracted_tokens") or "{}")
    except Exception:
        tokens = {}

    data = {
        "id": row["id"],
        "report_code": row["report_code"],
        "user_id": row["user_id"],
        "reporter_name": row.get("reporter_name", "Campus Student"),
        "reporter_department": row.get("reporter_department", ""),
        "report_type": row["report_type"],
        "item_name": row["item_name"],
        "category": row["category"],
        "description": row["description"],
        "unique_features": row["unique_features"],
        "brand_color": row["brand_color"],
        "event_date": row["event_date"],
        "location_zone": row["location_zone"],
        "location_detail": row["location_detail"],
        "image_url": f"/uploads/{os.path.basename(row['image_path'])}" if row.get("image_path") else "",
        "dominant_color": sig.get("dominant_color", ""),
        "dominant_hex": sig.get("dominant_hex", ""),
        "extracted_keywords": tokens.get("tokens", [])[:10],
        "status": row["status"],
        "suspicious_flag": bool(row["suspicious_flag"]),
        "suspicion_score": row["suspicion_score"],
        "suspicion_reason": row["suspicion_reason"] if (is_admin or is_owner) else "",
        "is_demo": bool(row["is_demo"]),
        "created_at": row["created_at"],
        "is_owner": is_owner,
    }
    if is_owner or is_admin:
        data["private_secret"] = row.get("private_secret", "")
    if is_owner or is_admin or expose_contact:
        data["reporter_email"] = row.get("reporter_email", "")
        data["reporter_phone"] = row.get("reporter_phone", "")
    return data


@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    safe_name = os.path.basename(filename)
    primary = os.path.join(config.UPLOAD_FOLDER, safe_name)
    if os.path.exists(primary):
        return send_from_directory(config.UPLOAD_FOLDER, safe_name)
    fallback_dir = os.path.join(app.root_path, "static", "uploads")
    return send_from_directory(fallback_dir, safe_name)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/bootstrap")
def api_bootstrap():
    conn = get_db()
    try:
        user = current_user_row(conn)
        stats = {
            "total_reports": conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
            "active_lost": conn.execute("SELECT COUNT(*) FROM reports WHERE report_type='lost' AND status != 'recovered'").fetchone()[0],
            "active_found": conn.execute("SELECT COUNT(*) FROM reports WHERE report_type='found' AND status != 'recovered'").fetchone()[0],
            "total_cases": conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0],
            "recovered_count": conn.execute("SELECT COUNT(*) FROM matches WHERE recovery_stage='recovered'").fetchone()[0],
        }
        return jsonify(
            {
                "user": user,
                "ephemeral_storage": config.IS_SERVERLESS,
                "categories": CATEGORIES,
                "campus_zones": CAMPUS_ZONES,
                "recovery_stages": RECOVERY_STAGES,
                "stats": stats,
            }
        )
    finally:
        conn.close()


# -------------------- AUTH & PROFILE --------------------

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    student_id = (data.get("student_id") or "").strip().upper()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    department = (data.get("department") or "").strip()
    phone = (data.get("phone") or "").strip()

    if student_id:
        if len(student_id) < 4 or len(student_id) > 24:
            return jsonify({"error": "Account ID must be 4–24 characters."}), 400
    else:
        student_id = f"USR-{uuid.uuid4().hex[:6].upper()}"

    if len(full_name) < 2:
        return jsonify({"error": "Please enter your full name."}), 400
    if "@" not in email or "." not in email:
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    conn = get_db()
    try:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ? OR student_id = ?",
            (email, student_id),
        ).fetchone()
        if existing:
            return jsonify({"error": "An account with this email or Account ID already exists."}), 409

        now = now_iso()
        pw_hash = generate_password_hash(password, method="pbkdf2:sha256")
        cur = conn.execute(
            """
            INSERT INTO users (student_id, full_name, email, password_hash, department, phone, role, is_active, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'user', 1, 0, ?)
            """,
            (student_id, full_name, email, pw_hash, department, phone, now),
        )
        uid = cur.lastrowid
        recovery_coordinator.send_notification(
            conn,
            uid,
            "Welcome to FINDORA Detective Network",
            "Your account is ready. Report lost or found items and let our 4 AI agents track matches.",
            notif_type="info",
        )
        conn.commit()

        full_row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
        demo_token = _create_demo_auth_token(full_row)

        session["user_id"] = uid
        session["user_email"] = email
        session["demo_auth_token"] = demo_token
        user = current_user_row(conn)
        return jsonify(
            {
                "message": "Account created! Welcome to FINDORA.",
                "user": user,
                "demo_auth_token": demo_token,
                "ephemeral_storage": config.IS_SERVERLESS,
            }
        ), 201
    finally:
        conn.close()


@app.route("/api/auth/quick-access", methods=["POST"])
def api_quick_access():
    """Simple instant sign-in accessible to anyone (creates an isolated guest session)."""
    data = request.get_json(silent=True) or {}
    raw_name = (data.get("full_name") or "").strip()
    full_name = raw_name[:60] if len(raw_name) >= 2 else "Guest User"

    conn = get_db()
    try:
        guest_tag = uuid.uuid4().hex[:8].upper()
        guest_email = f"guest.{guest_tag.lower()}@findora.guest"
        guest_id = f"GUEST-{guest_tag}"
        pw_hash = generate_password_hash(uuid.uuid4().hex, method="pbkdf2:sha256")
        now = now_iso()

        cur = conn.execute(
            """
            INSERT INTO users (student_id, full_name, email, password_hash, department, phone, role, is_active, is_demo, created_at)
            VALUES (?, ?, ?, ?, 'Public Visitor', '', 'user', 1, 1, ?)
            """,
            (guest_id, full_name, guest_email, pw_hash, now),
        )
        uid = cur.lastrowid
        recovery_coordinator.send_notification(
            conn,
            uid,
            "Quick Sign-In Active",
            f"Welcome, {full_name}! You can report lost/found items, inspect AI Case Files, and verify ownership.",
            notif_type="info",
        )
        conn.commit()

        full_row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
        demo_token = _create_demo_auth_token(full_row)
        session["user_id"] = uid
        session["user_email"] = guest_email
        session["demo_auth_token"] = demo_token
        user = current_user_row(conn)
        return jsonify(
            {
                "message": f"Signed in as {user['full_name']}!",
                "user": user,
                "demo_auth_token": demo_token,
            }
        )
    finally:
        conn.close()


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    demo_token = data.get("demo_auth_token") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row:
            row_dict = dict(row)
            if not check_password_hash(row_dict["password_hash"], password):
                return jsonify({"error": "Invalid email or password."}), 401
        else:
            # In ephemeral serverless environments (no external DB), verify signed hash-only continuity token
            payload = _verify_demo_auth_token(demo_token)
            if not payload or payload.get("email") != email:
                return jsonify({"error": "Invalid email or password."}), 401
            if not check_password_hash(payload["password_hash"], password):
                return jsonify({"error": "Invalid email or password."}), 401
            row_dict = _rehydrate_user_from_payload(conn, payload)
            if not row_dict:
                return jsonify({"error": "Invalid email or password."}), 401

        if not row_dict["is_active"]:
            return jsonify({"error": "This account has been deactivated by an administrator."}), 403

        refreshed_token = _create_demo_auth_token(row_dict)
        session["user_id"] = row_dict["id"]
        session["user_email"] = row_dict["email"]
        session["demo_auth_token"] = refreshed_token
        user = current_user_row(conn)
        return jsonify(
            {
                "message": f"Welcome back, {user['full_name']}!",
                "user": user,
                "demo_auth_token": refreshed_token,
            }
        )
    finally:
        conn.close()


@app.route("/api/auth/demo-login", methods=["POST"])
def api_demo_login():
    """Explicit Demo Mode one-click login for hackathon demonstration."""
    data = request.get_json(silent=True) or {}
    preset = (data.get("preset") or "").strip()
    email_map = {
        "aarav": "aarav@campus.edu",
        "priya": "priya@campus.edu",
        "admin": "admin@findora.edu",
    }
    target_email = email_map.get(preset)
    if not target_email:
        return jsonify({"error": "Invalid demo preset."}), 400

    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ? AND is_demo = 1", (target_email,)).fetchone()
        if not row:
            return jsonify({"error": "Demo account not available."}), 404
        row_dict = dict(row)
        session["user_id"] = row_dict["id"]
        session["user_email"] = row_dict["email"]
        session["demo_auth_token"] = _create_demo_auth_token(row_dict)
        user = current_user_row(conn)
        return jsonify({"message": f"Demo Mode active: signed in as {user['full_name']}", "user": user})
    finally:
        conn.close()


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out safely."})


@app.route("/api/profile", methods=["GET", "PUT"])
@login_required
def api_profile(user):
    if request.method == "GET":
        return jsonify({"user": user})

    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    department = (data.get("department") or "").strip()
    phone = (data.get("phone") or "").strip()
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400

    conn = get_db()
    try:
        if new_pw:
            if len(new_pw) < 6:
                return jsonify({"error": "New password must be at least 6 characters."}), 400
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
            if not check_password_hash(row["password_hash"], current_pw):
                return jsonify({"error": "Current password is incorrect."}), 400
            conn.execute(
                "UPDATE users SET full_name = ?, department = ?, phone = ?, password_hash = ? WHERE id = ?",
                (full_name, department, phone, generate_password_hash(new_pw, method="pbkdf2:sha256"), user["id"]),
            )
        else:
            conn.execute(
                "UPDATE users SET full_name = ?, department = ?, phone = ? WHERE id = ?",
                (full_name, department, phone, user["id"]),
            )
        conn.commit()
        full_row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
        refreshed_token = _create_demo_auth_token(full_row)
        session["demo_auth_token"] = refreshed_token
        updated = current_user_row(conn)
        return jsonify(
            {
                "message": "Profile updated successfully.",
                "user": updated,
                "demo_auth_token": refreshed_token,
            }
        )
    finally:
        conn.close()


# -------------------- REPORTS & CAMPUS RADAR --------------------

@app.route("/api/reports", methods=["GET"])
def api_list_reports():
    conn = get_db()
    try:
        viewer = current_user_row(conn)
        report_type = (request.args.get("type") or "").strip().lower()
        category = (request.args.get("category") or "").strip()
        zone = (request.args.get("zone") or "").strip()
        status = (request.args.get("status") or "").strip().lower()
        q = (request.args.get("q") or "").strip().lower()
        mine = request.args.get("mine") == "1"

        sql = """
            SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
                   u.email AS reporter_email, u.phone AS reporter_phone
            FROM reports r
            JOIN users u ON u.id = r.user_id
            WHERE 1=1
        """
        params = []
        if report_type in ("lost", "found"):
            sql += " AND r.report_type = ?"
            params.append(report_type)
        if category and category != "all":
            sql += " AND r.category = ?"
            params.append(category)
        if zone and zone != "all":
            sql += " AND r.location_zone = ?"
            params.append(zone)
        if status and status != "all":
            sql += " AND r.status = ?"
            params.append(status)
        if mine:
            if not viewer:
                return jsonify({"error": "Login required to view your reports."}), 401
            sql += " AND r.user_id = ?"
            params.append(viewer["id"])
        if q:
            like = f"%{q}%"
            sql += """
                AND (
                    LOWER(r.item_name) LIKE ?
                    OR LOWER(r.description) LIKE ?
                    OR LOWER(r.unique_features) LIKE ?
                    OR LOWER(r.brand_color) LIKE ?
                    OR LOWER(r.location_zone) LIKE ?
                    OR LOWER(r.report_code) LIKE ?
                )
            """
            params.extend([like] * 6)

        sql += " ORDER BY r.id DESC"
        rows = conn.execute(sql, params).fetchall()

        results = []
        for row in rows:
            d = dict(row)
            sanitized = _sanitize_report(d, viewer)
            col = "lost_report_id" if d["report_type"] == "lost" else "found_report_id"
            m_info = conn.execute(
                f"SELECT COUNT(*) AS cnt, COALESCE(MAX(confidence_score), 0) AS top_conf FROM matches WHERE {col} = ?",
                (d["id"],),
            ).fetchone()
            sanitized["match_count"] = m_info["cnt"]
            sanitized["top_confidence"] = m_info["top_conf"]
            results.append(sanitized)

        return jsonify({"reports": results})
    finally:
        conn.close()


@app.route("/api/reports", methods=["POST"])
@login_required
def api_create_report(user):
    if request.content_type and "multipart/form-data" in request.content_type:
        form = request.form
        file_obj = request.files.get("image")
    else:
        form = request.get_json(silent=True) or {}
        file_obj = None

    payload = {
        "report_type": (form.get("report_type") or "").strip().lower(),
        "item_name": (form.get("item_name") or "").strip(),
        "category": (form.get("category") or "").strip(),
        "description": (form.get("description") or "").strip(),
        "unique_features": (form.get("unique_features") or "").strip(),
        "brand_color": (form.get("brand_color") or "").strip(),
        "private_secret": (form.get("private_secret") or "").strip(),
        "event_date": (form.get("event_date") or "").strip(),
        "location_zone": (form.get("location_zone") or "").strip(),
        "location_detail": (form.get("location_detail") or "").strip(),
    }

    ok, err = investigator.validate_report(payload)
    if not ok:
        return jsonify({"error": err}), 400

    image_rel_path = ""
    image_sig = {}
    if file_obj and file_obj.filename:
        if not _allowed_file(file_obj.filename):
            return jsonify({"error": "Unsupported image format. Please upload PNG, JPG, WEBP, or GIF."}), 400
        fname = f"{payload['report_type']}_{uuid.uuid4().hex[:12]}.jpg"
        abs_dest = os.path.join(config.UPLOAD_FOLDER, fname)
        try:
            optimize_and_save_image(file_obj, abs_dest)
            image_rel_path = f"uploads/{fname}"
            image_sig = extract_image_signature(abs_dest)
        except Exception:
            if os.path.exists(abs_dest):
                os.remove(abs_dest)
            return jsonify({"error": "Could not process uploaded image. Please choose a valid image file."}), 400

    conn = get_db()
    try:
        prev_reports = [
            dict(r)
            for r in conn.execute(
                "SELECT report_type, item_name, event_date, status FROM reports WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (user["id"],),
            ).fetchall()
        ]

        # Agent 1: Report Investigator
        inv = investigator.investigate(payload, prev_reports)

        next_id_row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS nxt FROM reports").fetchone()
        prefix = "L" if payload["report_type"] == "lost" else "F"
        report_code = f"{prefix}-{1000 + next_id_row['nxt']}"
        now = now_iso()

        cur = conn.execute(
            """
            INSERT INTO reports (
                report_code, user_id, report_type, item_name, category, description,
                unique_features, brand_color, private_secret, event_date, location_zone,
                location_detail, image_path, image_signature, extracted_tokens,
                status, suspicious_flag, suspicion_score, suspicion_reason, is_demo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, ?)
            """,
            (
                report_code,
                user["id"],
                payload["report_type"],
                payload["item_name"],
                payload["category"],
                payload["description"],
                payload["unique_features"],
                payload["brand_color"],
                payload["private_secret"],
                payload["event_date"],
                payload["location_zone"],
                payload["location_detail"],
                image_rel_path,
                json.dumps(image_sig),
                json.dumps(inv["extracted_tokens"]),
                inv["suspicious_flag"],
                inv["suspicion_score"],
                inv["suspicion_reason"],
                now,
            ),
        )
        report_id = cur.lastrowid

        log_agent_action(
            conn,
            investigator.NAME,
            inv["log_status"],
            inv["log_summary"],
            inv["log_details"],
            report_id=report_id,
        )

        # Agent 2 + 3 + 4 Collaboration
        discovered = run_matching_for_report(conn, report_id)
        conn.commit()

        created_row = conn.execute(
            """
            SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
                   u.email AS reporter_email, u.phone AS reporter_phone
            FROM reports r JOIN users u ON u.id = r.user_id WHERE r.id = ?
            """,
            (report_id,),
        ).fetchone()

        return (
            jsonify(
                {
                    "message": (
                        f"Report {report_code} submitted! AI Detective discovered {len(discovered)} potential match(es)."
                        if discovered
                        else f"Report {report_code} submitted & indexed. AI Detective will notify you as soon as a match appears."
                    ),
                    "report": _sanitize_report(dict(created_row), user),
                    "investigation": inv,
                    "matches_discovered": discovered,
                }
            ),
            201,
        )
    finally:
        conn.close()


@app.route("/api/reports/<int:report_id>", methods=["GET", "DELETE"])
def api_report_detail(report_id):
    conn = get_db()
    try:
        viewer = current_user_row(conn)
        row = conn.execute(
            """
            SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
                   u.email AS reporter_email, u.phone AS reporter_phone
            FROM reports r JOIN users u ON u.id = r.user_id WHERE r.id = ?
            """,
            (report_id,),
        ).fetchone()
        if not row:
            return jsonify({"error": "Report not found."}), 404

        if request.method == "DELETE":
            if not viewer:
                return jsonify({"error": "Authentication required."}), 401
            if viewer["id"] != row["user_id"] and viewer["role"] != "admin":
                return jsonify({"error": "You can only delete your own reports."}), 403
            conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))
            conn.commit()
            return jsonify({"message": f"Report {row['report_code']} deleted."})

        logs = [
            {
                "id": l["id"],
                "agent_name": l["agent_name"],
                "status": l["status"],
                "summary": l["summary"],
                "details": json.loads(l["details_json"] or "{}"),
                "created_at": l["created_at"],
            }
            for l in conn.execute(
                "SELECT * FROM agent_logs WHERE report_id = ? ORDER BY id DESC LIMIT 15",
                (report_id,),
            ).fetchall()
        ]

        return jsonify({"report": _sanitize_report(dict(row), viewer), "agent_logs": logs})
    finally:
        conn.close()


@app.route("/api/reports/<int:report_id>/rescan", methods=["POST"])
@login_required
def api_rescan_report(user, report_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not row:
            return jsonify({"error": "Report not found."}), 404
        if user["id"] != row["user_id"] and user["role"] != "admin":
            return jsonify({"error": "Not authorized to rescan this report."}), 403
        discovered = run_matching_for_report(conn, report_id)
        conn.commit()
        return jsonify(
            {
                "message": f"AI Detective rescan complete. {len(discovered)} match(es) ≥ 48% evaluated.",
                "matches_discovered": discovered,
            }
        )
    finally:
        conn.close()


@app.route("/api/radar")
def api_campus_radar():
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT location_zone,
                   SUM(CASE WHEN report_type='lost' AND status != 'recovered' THEN 1 ELSE 0 END) AS lost_count,
                   SUM(CASE WHEN report_type='found' AND status != 'recovered' THEN 1 ELSE 0 END) AS found_count,
                   SUM(CASE WHEN status='matched' OR status='verifying' THEN 1 ELSE 0 END) AS active_matches,
                   SUM(CASE WHEN status='recovered' THEN 1 ELSE 0 END) AS recovered_count
            FROM reports
            GROUP BY location_zone
            """
        ).fetchall()
        by_zone = {r["location_zone"]: dict(r) for r in rows}
        zones = []
        for z in CAMPUS_ZONES:
            counts = by_zone.get(z["name"], {})
            lost_c = counts.get("lost_count", 0) or 0
            found_c = counts.get("found_count", 0) or 0
            zones.append(
                {
                    **z,
                    "lost_count": lost_c,
                    "found_count": found_c,
                    "active_matches": counts.get("active_matches", 0) or 0,
                    "recovered_count": counts.get("recovered_count", 0) or 0,
                    "total_active": lost_c + found_c,
                }
            )
        return jsonify({"zones": zones})
    finally:
        conn.close()


# -------------------- DIGITAL CASE FILES & VERIFICATION --------------------

def _build_case_payload(conn, match_row: dict, viewer: dict | None) -> dict:
    lost_raw = conn.execute(
        """
        SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
               u.email AS reporter_email, u.phone AS reporter_phone
        FROM reports r JOIN users u ON u.id = r.user_id WHERE r.id = ?
        """,
        (match_row["lost_report_id"],),
    ).fetchone()
    found_raw = conn.execute(
        """
        SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
               u.email AS reporter_email, u.phone AS reporter_phone
        FROM reports r JOIN users u ON u.id = r.user_id WHERE r.id = ?
        """,
        (match_row["found_report_id"],),
    ).fetchone()

    stage = match_row["recovery_stage"]
    is_verified_stage = stage in ("verified", "handover_scheduled", "recovered")
    is_participant = viewer is not None and (
        viewer["id"] in (lost_raw["user_id"], found_raw["user_id"]) or viewer["role"] == "admin"
    )
    expose_contacts = is_verified_stage and is_participant

    verif = conn.execute(
        """
        SELECT v.*, u.full_name AS claimant_name, u.student_id AS claimant_student_id
        FROM verifications v
        JOIN users u ON u.id = v.claimant_user_id
        WHERE v.match_id = ?
        ORDER BY v.id DESC LIMIT 1
        """,
        (match_row["id"],),
    ).fetchone()

    verif_data = None
    if verif:
        can_see_answers = viewer is not None and (
            viewer["id"] in (verif["claimant_user_id"], found_raw["user_id"], lost_raw["user_id"])
            or viewer["role"] == "admin"
        )
        verif_data = {
            "id": verif["id"],
            "claimant_user_id": verif["claimant_user_id"],
            "claimant_name": verif["claimant_name"],
            "claimant_student_id": verif["claimant_student_id"],
            "questions": json.loads(verif["questions_json"] or "[]"),
            "answers": json.loads(verif["answers_json"] or "[]") if can_see_answers else [],
            "ai_eval_score": verif["ai_eval_score"] if can_see_answers else None,
            "ai_eval_notes": verif["ai_eval_notes"] if can_see_answers else "",
            "status": verif["status"],
            "reviewer_notes": verif["reviewer_notes"],
            "updated_at": verif["updated_at"],
        }

    return {
        "id": match_row["id"],
        "case_code": match_row["case_code"],
        "confidence_score": match_row["confidence_score"],
        "scores": {
            "visual": match_row["visual_score"],
            "text": match_row["text_score"],
            "category": match_row["category_score"],
            "date": match_row["date_score"],
            "location": match_row["location_score"],
            "unique_features": match_row["unique_feature_score"],
        },
        "explanation": json.loads(match_row["explanation_json"] or "{}"),
        "recovery_stage": stage,
        "handover_location": match_row["handover_location"] if is_participant else "",
        "handover_time": match_row["handover_time"] if is_participant else "",
        "handover_notes": match_row["handover_notes"] if is_participant else "",
        "lost_report": _sanitize_report(dict(lost_raw), viewer, expose_contact=expose_contacts),
        "found_report": _sanitize_report(dict(found_raw), viewer, expose_contact=expose_contacts),
        "verification": verif_data,
        "can_claim": viewer is not None and stage in ("ai_matched", "rejected"),
        "can_review_verification": (
            viewer is not None
            and verif is not None
            and verif["status"] == "pending_review"
            and (viewer["role"] == "admin" or (viewer["id"] == found_raw["user_id"] and viewer["id"] != verif["claimant_user_id"]))
        ),
        "can_coordinate_handover": (
            viewer is not None
            and stage in ("verified", "handover_scheduled")
            and is_participant
        ),
        "created_at": match_row["created_at"],
        "updated_at": match_row["updated_at"],
    }


@app.route("/api/cases")
def api_list_cases():
    conn = get_db()
    try:
        viewer = current_user_row(conn)
        mine = request.args.get("mine") == "1"
        stage = (request.args.get("stage") or "").strip().lower()

        rows = conn.execute("SELECT * FROM matches ORDER BY confidence_score DESC, id DESC").fetchall()
        cases = []
        for m in rows:
            case = _build_case_payload(conn, dict(m), viewer)
            if mine:
                if not viewer:
                    return jsonify({"error": "Login required."}), 401
                if viewer["id"] not in (case["lost_report"]["user_id"], case["found_report"]["user_id"]):
                    continue
            if stage and stage != "all" and case["recovery_stage"] != stage:
                continue
            cases.append(case)
        return jsonify({"cases": cases})
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>")
def api_case_detail(match_id):
    conn = get_db()
    try:
        viewer = current_user_row(conn)
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Digital Case File not found."}), 404
        case = _build_case_payload(conn, dict(m), viewer)
        logs = [
            {
                "id": l["id"],
                "agent_name": l["agent_name"],
                "status": l["status"],
                "summary": l["summary"],
                "details": json.loads(l["details_json"] or "{}"),
                "created_at": l["created_at"],
            }
            for l in conn.execute(
                """
                SELECT * FROM agent_logs
                WHERE match_id = ? OR report_id IN (?, ?)
                ORDER BY id DESC LIMIT 20
                """,
                (match_id, m["lost_report_id"], m["found_report_id"]),
            ).fetchall()
        ]
        return jsonify({"case": case, "agent_logs": logs})
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>/verification/start", methods=["POST"])
@login_required
def api_start_verification(user, match_id):
    conn = get_db()
    try:
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Case file not found."}), 404
        if m["recovery_stage"] in ("verified", "handover_scheduled", "recovered"):
            return jsonify({"error": "Ownership is already verified for this case."}), 400

        lost_r = dict(conn.execute("SELECT * FROM reports WHERE id = ?", (m["lost_report_id"],)).fetchone())
        found_r = dict(conn.execute("SELECT * FROM reports WHERE id = ?", (m["found_report_id"],)).fetchone())

        existing = conn.execute(
            "SELECT * FROM verifications WHERE match_id = ? AND claimant_user_id = ? AND status IN ('awaiting_answers', 'pending_review')",
            (match_id, user["id"]),
        ).fetchone()
        if existing:
            return jsonify(
                {
                    "verification_id": existing["id"],
                    "questions": json.loads(existing["questions_json"]),
                    "status": existing["status"],
                }
            )

        questions = verification_agent.generate_questions(lost_r, found_r)
        now = now_iso()
        cur = conn.execute(
            """
            INSERT INTO verifications (match_id, claimant_user_id, questions_json, status, created_at, updated_at)
            VALUES (?, ?, ?, 'awaiting_answers', ?, ?)
            """,
            (match_id, user["id"], json.dumps(questions), now, now),
        )
        log_agent_action(
            conn,
            verification_agent.NAME,
            "completed",
            f"Issued 3 private ownership verification questions to {user['full_name']} for {m['case_code']}.",
            {"claimant": user["full_name"]},
            match_id=match_id,
        )
        conn.commit()
        return jsonify({"verification_id": cur.lastrowid, "questions": questions, "status": "awaiting_answers"})
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>/verification/submit", methods=["POST"])
@login_required
def api_submit_verification(user, match_id):
    data = request.get_json(silent=True) or {}
    answers = data.get("answers") or []
    if not isinstance(answers, list) or len(answers) < 3 or any(len(str(a).strip()) < 2 for a in answers[:3]):
        return jsonify({"error": "Please answer all 3 verification questions thoughtfully."}), 400

    clean_answers = [str(a).strip()[:400] for a in answers[:3]]

    conn = get_db()
    try:
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Case file not found."}), 404

        verif = conn.execute(
            "SELECT * FROM verifications WHERE match_id = ? AND claimant_user_id = ? ORDER BY id DESC LIMIT 1",
            (match_id, user["id"]),
        ).fetchone()
        if not verif:
            return jsonify({"error": "Start verification before submitting answers."}), 400

        lost_r = dict(conn.execute("SELECT * FROM reports WHERE id = ?", (m["lost_report_id"],)).fetchone())
        found_r = dict(conn.execute("SELECT * FROM reports WHERE id = ?", (m["found_report_id"],)).fetchone())

        # Evaluate claimant answers against counterpart hidden secrets & unique traits
        counterpart = found_r if user["id"] != found_r["user_id"] else lost_r
        own = lost_r if counterpart["id"] == found_r["id"] else found_r
        eval_res = verification_agent.evaluate_answers(clean_answers, counterpart, own)

        now = now_iso()
        conn.execute(
            """
            UPDATE verifications
            SET answers_json = ?, ai_eval_score = ?, ai_eval_notes = ?, status = 'pending_review', updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(clean_answers), eval_res["ai_eval_score"], eval_res["ai_eval_notes"], now, verif["id"]),
        )
        conn.execute(
            "UPDATE matches SET recovery_stage = 'verification_pending', updated_at = ? WHERE id = ?",
            (now, match_id),
        )
        conn.execute(
            "UPDATE reports SET status = 'verifying' WHERE id IN (?, ?) AND status != 'recovered'",
            (m["lost_report_id"], m["found_report_id"]),
        )

        # Flag suspicious low-alignment claim attempts if needed
        log_status = "warning" if eval_res["is_suspicious_claim"] else "completed"
        log_agent_action(
            conn,
            verification_agent.NAME,
            log_status,
            f"Evaluated ownership answers for {m['case_code']}: AI alignment {eval_res['ai_eval_score']}%. Awaiting Finder/Admin confirmation.",
            eval_res,
            match_id=match_id,
        )

        # Notify Finder & Admins via Agent 4
        if found_r["user_id"] != user["id"]:
            recovery_coordinator.notify_verification_submitted(
                conn, found_r["user_id"], user["full_name"], m["case_code"], eval_res["ai_eval_score"]
            )
        admins = conn.execute("SELECT id FROM users WHERE role = 'admin' AND id != ?", (user["id"],)).fetchall()
        for adm in admins:
            recovery_coordinator.notify_verification_submitted(
                conn, adm["id"], user["full_name"], m["case_code"], eval_res["ai_eval_score"]
            )

        log_agent_action(
            conn,
            recovery_coordinator.NAME,
            "completed",
            f"Notified Finder & Campus Admin to review {m['case_code']} ownership verification.",
            {"case_code": m["case_code"]},
            match_id=match_id,
        )
        conn.commit()
        return jsonify(
            {
                "message": "Verification answers submitted! Finder/Admin has been notified to confirm ownership.",
                "evaluation": eval_res,
            }
        )
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>/verification/decide", methods=["POST"])
@login_required
def api_decide_verification(user, match_id):
    data = request.get_json(silent=True) or {}
    decision = (data.get("decision") or "").strip().lower()
    notes = (data.get("notes") or "").strip()

    if decision not in ("approve", "reject"):
        return jsonify({"error": "Decision must be 'approve' or 'reject'."}), 400

    conn = get_db()
    try:
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Case file not found."}), 404

        found_r = conn.execute("SELECT * FROM reports WHERE id = ?", (m["found_report_id"],)).fetchone()
        verif = conn.execute(
            "SELECT * FROM verifications WHERE match_id = ? ORDER BY id DESC LIMIT 1",
            (match_id,),
        ).fetchone()
        if not verif or verif["status"] != "pending_review":
            return jsonify({"error": "No pending verification request to review."}), 400

        is_authorized = user["role"] == "admin" or (
            user["id"] == found_r["user_id"] and user["id"] != verif["claimant_user_id"]
        )
        if not is_authorized:
            return jsonify({"error": "Only the Finder or an Admin can approve/reject this claim."}), 403

        now = now_iso()
        approved = decision == "approve"
        new_verif_status = "approved" if approved else "rejected"
        new_stage = "verified" if approved else "rejected"

        conn.execute(
            """
            UPDATE verifications
            SET status = ?, reviewed_by = ?, reviewer_notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_verif_status, user["id"], notes, now, verif["id"]),
        )
        conn.execute(
            "UPDATE matches SET recovery_stage = ?, updated_at = ? WHERE id = ?",
            (new_stage, now, match_id),
        )

        log_agent_action(
            conn,
            verification_agent.NAME,
            "completed" if approved else "warning",
            f"Verification {'APPROVED' if approved else 'REJECTED'} for {m['case_code']} by {user['full_name']}.",
            {"decision": new_verif_status, "notes": notes},
            match_id=match_id,
        )

        recovery_coordinator.notify_verification_decision(
            conn, verif["claimant_user_id"], m["case_code"], approved, notes
        )
        conn.commit()
        return jsonify(
            {
                "message": (
                    f"Ownership verified for {m['case_code']}! Handover coordination is now unlocked."
                    if approved
                    else f"Verification rejected for {m['case_code']}."
                )
            }
        )
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>/handover", methods=["POST"])
@login_required
def api_schedule_handover(user, match_id):
    data = request.get_json(silent=True) or {}
    location = (data.get("handover_location") or "").strip()
    time_str = (data.get("handover_time") or "").strip()
    notes = (data.get("handover_notes") or "").strip()

    if len(location) < 3 or len(time_str) < 3:
        return jsonify({"error": "Please provide a campus handover location and time."}), 400

    conn = get_db()
    try:
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Case file not found."}), 404
        lost_r = conn.execute("SELECT * FROM reports WHERE id = ?", (m["lost_report_id"],)).fetchone()
        found_r = conn.execute("SELECT * FROM reports WHERE id = ?", (m["found_report_id"],)).fetchone()

        if user["role"] != "admin" and user["id"] not in (lost_r["user_id"], found_r["user_id"]):
            return jsonify({"error": "Not authorized for this case."}), 403
        if m["recovery_stage"] not in ("verified", "handover_scheduled"):
            return jsonify({"error": "Ownership must be verified before scheduling handover."}), 400

        now = now_iso()
        conn.execute(
            """
            UPDATE matches
            SET recovery_stage = 'handover_scheduled', handover_location = ?, handover_time = ?, handover_notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (location, time_str, notes, now, match_id),
        )
        recovery_coordinator.notify_handover_or_recovered(
            conn, lost_r["user_id"], found_r["user_id"], m["case_code"], "handover_scheduled", location, time_str
        )
        log_agent_action(
            conn,
            recovery_coordinator.NAME,
            "completed",
            f"Scheduled handover for {m['case_code']} at {location} ({time_str}).",
            {"location": location, "time": time_str},
            match_id=match_id,
        )
        conn.commit()
        return jsonify({"message": f"Handover scheduled for {m['case_code']}!"})
    finally:
        conn.close()


@app.route("/api/cases/<int:match_id>/recover", methods=["POST"])
@login_required
def api_mark_recovered(user, match_id):
    conn = get_db()
    try:
        m = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not m:
            return jsonify({"error": "Case file not found."}), 404
        lost_r = conn.execute("SELECT * FROM reports WHERE id = ?", (m["lost_report_id"],)).fetchone()
        found_r = conn.execute("SELECT * FROM reports WHERE id = ?", (m["found_report_id"],)).fetchone()

        if user["role"] != "admin" and user["id"] not in (lost_r["user_id"], found_r["user_id"]):
            return jsonify({"error": "Not authorized for this case."}), 403
        if m["recovery_stage"] not in ("verified", "handover_scheduled"):
            return jsonify({"error": "Ownership must be verified before marking an item recovered."}), 400

        now = now_iso()
        conn.execute(
            "UPDATE matches SET recovery_stage = 'recovered', updated_at = ? WHERE id = ?",
            (now, match_id),
        )
        conn.execute(
            "UPDATE reports SET status = 'recovered' WHERE id IN (?, ?)",
            (m["lost_report_id"], m["found_report_id"]),
        )
        recovery_coordinator.notify_handover_or_recovered(
            conn, lost_r["user_id"], found_r["user_id"], m["case_code"], "recovered"
        )
        log_agent_action(
            conn,
            recovery_coordinator.NAME,
            "completed",
            f"Case {m['case_code']} marked RECOVERED. Item returned safely home!",
            {"case_code": m["case_code"]},
            match_id=match_id,
        )
        conn.commit()
        return jsonify({"message": f"Case {m['case_code']} marked as Recovered! Every lost item has a way back home."})
    finally:
        conn.close()


# -------------------- AI AGENTS PANEL & NOTIFICATIONS --------------------

@app.route("/api/agents/status")
def api_agents_status():
    conn = get_db()
    try:
        logs = [
            {
                "id": l["id"],
                "agent_name": l["agent_name"],
                "status": l["status"],
                "summary": l["summary"],
                "details": json.loads(l["details_json"] or "{}"),
                "created_at": l["created_at"],
            }
            for l in conn.execute("SELECT * FROM agent_logs ORDER BY id DESC LIMIT 24").fetchall()
        ]

        counts = {
            row["agent_name"]: row["cnt"]
            for row in conn.execute(
                "SELECT agent_name, COUNT(*) AS cnt FROM agent_logs GROUP BY agent_name"
            ).fetchall()
        }
        flagged_cnt = conn.execute("SELECT COUNT(*) FROM reports WHERE suspicious_flag = 1").fetchone()[0]
        match_cnt = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        verif_cnt = conn.execute("SELECT COUNT(*) FROM verifications").fetchone()[0]
        rec_cnt = conn.execute("SELECT COUNT(*) FROM matches WHERE recovery_stage = 'recovered'").fetchone()[0]

        agents = [
            {
                "id": "agent_1",
                "name": "Report Investigator",
                "role": "Intake, Validation & Anomaly Detection",
                "responsibility": "Collects lost & found reports, validates structured fields, extracts normalized item tokens & color cues, and runs suspicious-report heuristics.",
                "status": "Monitoring" if flagged_cnt == 0 else f"{flagged_cnt} Flagged",
                "actions_logged": counts.get("Report Investigator", 0),
                "accent": "cyan",
            },
            {
                "id": "agent_2",
                "name": "Visual Detective",
                "role": "Multi-Modal Image & Semantic Matching",
                "responsibility": "Extracts 64-bit dHash & RGB color histograms via Pillow, computes TF-IDF text similarity, campus zone proximity, and Explainable AI confidence scores.",
                "status": f"{match_cnt} Match(es) Found",
                "actions_logged": counts.get("Visual Detective", 0),
                "accent": "purple",
            },
            {
                "id": "agent_3",
                "name": "Ownership Verification Agent",
                "role": "Private Challenge & Rightful Owner Check",
                "responsibility": "Generates targeted private verification questions from hidden item clues and scores claimant answers before unlocking handover.",
                "status": f"{verif_cnt} Check(s) Processed",
                "actions_logged": counts.get("Ownership Verification Agent", 0),
                "accent": "emerald",
            },
            {
                "id": "agent_4",
                "name": "Recovery Coordinator",
                "role": "Case Files, Alerts & Handover Tracking",
                "responsibility": "Opens Digital Detective Case Files, dispatches real-time notifications, coordinates safe campus handovers, and tracks recovery completion.",
                "status": f"{rec_cnt} Item(s) Returned",
                "actions_logged": counts.get("Recovery Coordinator", 0),
                "accent": "amber",
            },
        ]
        return jsonify({"agents": agents, "logs": logs})
    finally:
        conn.close()


@app.route("/api/notifications")
@login_required
def api_notifications(user):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 40",
            (user["id"],),
        ).fetchall()
        unread = sum(1 for r in rows if not r["is_read"])
        return jsonify({"notifications": [dict(r) for r in rows], "unread_count": unread})
    finally:
        conn.close()


@app.route("/api/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def api_mark_notif_read(user, notif_id):
    conn = get_db()
    try:
        conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (notif_id, user["id"]),
        )
        conn.commit()
        return jsonify({"message": "Notification marked read."})
    finally:
        conn.close()


@app.route("/api/notifications/read-all", methods=["POST"])
@login_required
def api_mark_all_notifs_read(user):
    conn = get_db()
    try:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
        conn.commit()
        return jsonify({"message": "All notifications marked as read."})
    finally:
        conn.close()


# -------------------- ADMIN DASHBOARD --------------------

@app.route("/api/admin/overview")
@admin_required
def api_admin_overview(user):
    conn = get_db()
    try:
        stats = {
            "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "total_reports": conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
            "lost_reports": conn.execute("SELECT COUNT(*) FROM reports WHERE report_type='lost'").fetchone()[0],
            "found_reports": conn.execute("SELECT COUNT(*) FROM reports WHERE report_type='found'").fetchone()[0],
            "total_matches": conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0],
            "pending_verifications": conn.execute("SELECT COUNT(*) FROM verifications WHERE status='pending_review'").fetchone()[0],
            "recovered_cases": conn.execute("SELECT COUNT(*) FROM matches WHERE recovery_stage='recovered'").fetchone()[0],
            "suspicious_reports": conn.execute("SELECT COUNT(*) FROM reports WHERE suspicious_flag=1").fetchone()[0],
        }
        cat_rows = conn.execute(
            "SELECT category, COUNT(*) AS cnt FROM reports GROUP BY category ORDER BY cnt DESC"
        ).fetchall()
        users = [
            dict(r)
            for r in conn.execute(
                """
                SELECT u.id, u.student_id, u.full_name, u.email, u.department, u.role, u.is_active, u.is_demo, u.created_at,
                       (SELECT COUNT(*) FROM reports r WHERE r.user_id = u.id) AS report_count
                FROM users u ORDER BY u.id DESC
                """
            ).fetchall()
        ]
        suspicious = [
            _sanitize_report(dict(r), user)
            for r in conn.execute(
                """
                SELECT r.*, u.full_name AS reporter_name, u.department AS reporter_department,
                       u.email AS reporter_email, u.phone AS reporter_phone
                FROM reports r JOIN users u ON u.id = r.user_id
                WHERE r.suspicious_flag = 1 OR r.suspicion_score >= 25
                ORDER BY r.suspicion_score DESC, r.id DESC
                """
            ).fetchall()
        ]
        pending_verifs = [
            {
                "id": v["id"],
                "match_id": v["match_id"],
                "case_code": v["case_code"],
                "claimant_name": v["claimant_name"],
                "claimant_student_id": v["claimant_student_id"],
                "ai_eval_score": v["ai_eval_score"],
                "ai_eval_notes": v["ai_eval_notes"],
                "status": v["status"],
                "answers": json.loads(v["answers_json"] or "[]"),
                "updated_at": v["updated_at"],
            }
            for v in conn.execute(
                """
                SELECT v.*, m.case_code, u.full_name AS claimant_name, u.student_id AS claimant_student_id
                FROM verifications v
                JOIN matches m ON m.id = v.match_id
                JOIN users u ON u.id = v.claimant_user_id
                ORDER BY v.id DESC LIMIT 25
                """
            ).fetchall()
        ]
        return jsonify(
            {
                "stats": stats,
                "categories": [dict(c) for c in cat_rows],
                "users": users,
                "suspicious_reports": suspicious,
                "verifications": pending_verifs,
            }
        )
    finally:
        conn.close()


@app.route("/api/admin/users/<int:target_user_id>/toggle", methods=["POST"])
@admin_required
def api_admin_toggle_user(user, target_user_id):
    if target_user_id == user["id"]:
        return jsonify({"error": "You cannot deactivate your own admin account."}), 400
    conn = get_db()
    try:
        row = conn.execute("SELECT id, is_active, full_name FROM users WHERE id = ?", (target_user_id,)).fetchone()
        if not row:
            return jsonify({"error": "User not found."}), 404
        new_val = 0 if row["is_active"] else 1
        conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_val, target_user_id))
        conn.commit()
        return jsonify({"message": f"User {row['full_name']} {'activated' if new_val else 'deactivated'}."})
    finally:
        conn.close()


@app.route("/api/admin/reports/<int:report_id>/clear-flag", methods=["POST"])
@admin_required
def api_admin_clear_flag(user, report_id):
    conn = get_db()
    try:
        conn.execute(
            "UPDATE reports SET suspicious_flag = 0, suspicion_score = 0, suspicion_reason = '' WHERE id = ?",
            (report_id,),
        )
        log_agent_action(
            conn,
            investigator.NAME,
            "completed",
            f"Suspicious report flag cleared by Admin {user['full_name']}.",
            report_id=report_id,
        )
        conn.commit()
        return jsonify({"message": "Suspicious flag cleared."})
    finally:
        conn.close()


@app.route("/api/admin/rescan-all", methods=["POST"])
@admin_required
def api_admin_rescan_all(user):
    conn = get_db()
    try:
        res = run_full_scan(conn)
        conn.commit()
        return jsonify(
            {
                "message": f"Global AI scan completed across {res['scanned_lost_reports']} lost report(s).",
                "result": res,
            }
        )
    finally:
        conn.close()


@app.errorhandler(413)
def too_large(_e):
    return jsonify({"error": "Uploaded image exceeds the 5 MB size limit."}), 413


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
