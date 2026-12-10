import os
import sqlite3
from datetime import datetime, timezone
import config


def now_iso() -> str:
    """Return current UTC ISO-8601 timestamp string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get_db() -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign keys enabled."""
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create all FINDORA database tables if they do not exist."""
    conn = get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                department TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                role TEXT NOT NULL DEFAULT 'student',
                is_active INTEGER NOT NULL DEFAULT 1,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_code TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                report_type TEXT NOT NULL CHECK(report_type IN ('lost', 'found')),
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                unique_features TEXT DEFAULT '',
                brand_color TEXT DEFAULT '',
                private_secret TEXT DEFAULT '',
                event_date TEXT NOT NULL,
                location_zone TEXT NOT NULL,
                location_detail TEXT DEFAULT '',
                image_path TEXT DEFAULT '',
                image_signature TEXT DEFAULT '',
                extracted_tokens TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                suspicious_flag INTEGER NOT NULL DEFAULT 0,
                suspicion_score INTEGER NOT NULL DEFAULT 0,
                suspicion_reason TEXT DEFAULT '',
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_code TEXT UNIQUE NOT NULL,
                lost_report_id INTEGER NOT NULL,
                found_report_id INTEGER NOT NULL,
                confidence_score REAL NOT NULL,
                visual_score REAL NOT NULL,
                text_score REAL NOT NULL,
                category_score REAL NOT NULL,
                date_score REAL NOT NULL,
                location_score REAL NOT NULL,
                unique_feature_score REAL NOT NULL,
                explanation_json TEXT NOT NULL,
                recovery_stage TEXT NOT NULL DEFAULT 'ai_matched',
                handover_location TEXT DEFAULT '',
                handover_time TEXT DEFAULT '',
                handover_notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (lost_report_id, found_report_id),
                FOREIGN KEY (lost_report_id) REFERENCES reports(id) ON DELETE CASCADE,
                FOREIGN KEY (found_report_id) REFERENCES reports(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS verifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER NOT NULL,
                claimant_user_id INTEGER NOT NULL,
                questions_json TEXT NOT NULL,
                answers_json TEXT NOT NULL DEFAULT '[]',
                ai_eval_score REAL NOT NULL DEFAULT 0.0,
                ai_eval_notes TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'awaiting_answers',
                reviewed_by INTEGER,
                reviewer_notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
                FOREIGN KEY (claimant_user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS agent_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id INTEGER,
                match_id INTEGER,
                agent_name TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL,
                details_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (report_id) REFERENCES reports(id) ON DELETE CASCADE,
                FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                notif_type TEXT NOT NULL DEFAULT 'info',
                related_case_code TEXT DEFAULT '',
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()
    finally:
        conn.close()
