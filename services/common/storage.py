import json
import sqlite3
import hashlib
import secrets
from pathlib import Path


DB_PATH = Path(__file__).resolve().parents[2] / "idea_validator.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with get_connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
              id TEXT PRIMARY KEY,
              email TEXT UNIQUE NOT NULL,
              password_hash TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS profiles (
              user_id TEXT PRIMARY KEY,
              data TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
              id TEXT PRIMARY KEY,
              kind TEXT NOT NULL,
              status TEXT NOT NULL,
              data TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ideas (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL,
              data TEXT NOT NULL,
              version INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS traces (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              run_id TEXT NOT NULL,
              data TEXT NOT NULL
            );
            """
        )


def store_profile(profile):
    with get_connection() as db:
        db.execute(
            "INSERT INTO profiles(user_id,data,updated_at) VALUES(?,?,datetime('now')) "
            "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at",
            (profile.user_id, json.dumps(profile.model_dump())),
        )


def load_profile(user_id):
    with get_connection() as db:
        row = db.execute("SELECT data FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${digest.hex()}"


def verify_password(password, stored_hash):
    try:
        salt, digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return secrets.compare_digest(candidate.hex(), digest)


def create_user(email, password):
    user_id = f"u_{secrets.token_hex(6)}"
    with get_connection() as db:
        try:
            db.execute(
                "INSERT INTO users(id,email,password_hash,created_at) VALUES(?,?,?,datetime('now'))",
                (user_id, email.strip().lower(), hash_password(password)),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Email is already registered") from exc
    return user_id


def authenticate_user(email, password):
    with get_connection() as db:
        row = db.execute(
            "SELECT id,password_hash FROM users WHERE email=?",
            (email.strip().lower(),),
        ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return None
    return row["id"]
