import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path


DB_PATH = Path(__file__).resolve().parents[2] / "idea_validator.db"
SESSION_TTL_HOURS = 12


def get_connection():
    database_url = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH.as_posix()}")
    if database_url.startswith(("postgres://", "postgresql://")):
        import psycopg
        from psycopg.rows import dict_row

        return _PostgresConnection(psycopg.connect(database_url, row_factory=dict_row))
    if database_url.startswith("sqlite:///"):
        filename = database_url[len("sqlite:///"):]
        if len(filename) > 2 and filename[1:3] == ":/":
            filename = filename.lstrip("/")
        sqlite_path = Path(filename)
        if not sqlite_path.is_absolute():
            sqlite_path = Path.cwd() / sqlite_path
    else:
        sqlite_path = DB_PATH
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(sqlite_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    database_url = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH.as_posix()}")
    postgres = database_url.startswith(("postgres://", "postgresql://"))
    with get_connection() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        migrations_dir = Path(__file__).with_name("migrations")
        migration = migrations_dir / (
            "0001_initial.postgresql.sql" if postgres else "0001_initial.sqlite.sql"
        )
        if not db.execute("SELECT 1 FROM schema_migrations WHERE version=1").fetchone():
            sql = migration.read_text(encoding="utf-8")
            if postgres:
                for statement in sql.split(";"):
                    if statement.strip():
                        db.execute(statement)
            else:
                db.executescript(sql)
            db.execute(
                "INSERT INTO schema_migrations(version,applied_at) VALUES(?,?)",
                (1, datetime.now(timezone.utc).isoformat()),
            )
        if postgres:
            row = db.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='runs' AND column_name='user_id'"
            ).fetchone()
            if not row:
                db.execute("ALTER TABLE runs ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
        else:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(runs)").fetchall()}
            if "user_id" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")


def store_profile(profile):
    with get_connection() as db:
        db.execute(
            "INSERT INTO profiles(user_id,data,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at",
            (profile.user_id, json.dumps(profile.model_dump()), datetime.now(timezone.utc).isoformat()),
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
                "INSERT INTO users(id,email,password_hash,created_at) VALUES(?,?,?,?)",
                (
                    user_id,
                    email.strip().lower(),
                    hash_password(password),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        except Exception as exc:
            is_duplicate = isinstance(exc, sqlite3.IntegrityError)
            is_duplicate = is_duplicate or getattr(exc, "sqlstate", None) == "23505"
            if not is_duplicate:
                raise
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


class _PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            if exc_type:
                self.connection.rollback()
            else:
                self.connection.commit()
        finally:
            self.connection.close()

    def execute(self, query, parameters=()):
        return self.connection.execute(query.replace("?", "%s"), parameters)


def create_session(token, user_id):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)).isoformat()
    with get_connection() as db:
        db.execute(
            "INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
            (token_hash, user_id, expires_at),
        )


def revoke_session(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with get_connection() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))


def load_session_user(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with get_connection() as db:
        row = db.execute(
            "SELECT user_id,expires_at FROM sessions WHERE token_hash=?",
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        expiry = datetime.fromisoformat(row["expires_at"])
        if expiry <= datetime.now(timezone.utc):
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
            return None
        return row["user_id"]


def save_run(run_id, user_id, kind, status, data):
    with get_connection() as db:
        db.execute(
            "INSERT INTO runs(id,user_id,kind,status,data,created_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET status=excluded.status,data=excluded.data",
            (run_id, user_id, kind, status, json.dumps(data), datetime.now(timezone.utc).isoformat()),
        )


def load_run(run_id, user_id):
    with get_connection() as db:
        row = db.execute(
            "SELECT id,kind,status,data,created_at FROM runs WHERE id=? AND user_id=?",
            (run_id, user_id),
        ).fetchone()
    if not row:
        return None
    data = json.loads(row["data"])
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "created_at": row["created_at"],
        **data,
    }


def list_runs(user_id):
    with get_connection() as db:
        rows = db.execute(
            "SELECT id,kind,status,data,created_at FROM runs WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "kind": row["kind"],
            "status": row["status"],
            "created_at": row["created_at"],
            **json.loads(row["data"]),
        }
        for row in rows
    ]


def save_idea_version(user_id, idea, verdict, verdict_input=None):
    version = int(verdict.get("version", 1))
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        db.execute(
            "INSERT INTO ideas(id,user_id,data,version,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data,version=excluded.version",
            (idea["id"], user_id, json.dumps(idea), version, now),
        )
        db.execute(
            "INSERT INTO idea_versions(idea_id,version,data,verdict,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(idea_id,version) DO UPDATE SET data=excluded.data,verdict=excluded.verdict",
            (
                idea["id"],
                version,
                json.dumps({"idea": idea, "input": verdict_input or {}}),
                json.dumps(verdict),
                now,
            ),
        )


def list_ideas(user_id):
    with get_connection() as db:
        rows = db.execute(
            "SELECT id,data,version,created_at FROM ideas WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [
        {"id": row["id"], "version": row["version"], "created_at": row["created_at"], **json.loads(row["data"])}
        for row in rows
    ]


def load_idea(user_id, idea_id):
    with get_connection() as db:
        row = db.execute(
            "SELECT data,version,created_at FROM ideas WHERE user_id=? AND id=?",
            (user_id, idea_id),
        ).fetchone()
    if not row:
        return None
    return {"version": row["version"], "created_at": row["created_at"], **json.loads(row["data"])}


def list_idea_versions(user_id, idea_id):
    with get_connection() as db:
        row = db.execute("SELECT id FROM ideas WHERE user_id=? AND id=?", (user_id, idea_id)).fetchone()
        if not row:
            return None
        versions = db.execute(
            "SELECT version,data,verdict,created_at FROM idea_versions WHERE idea_id=? ORDER BY version",
            (idea_id,),
        ).fetchall()
    results = []
    for item in versions:
        stored_data = json.loads(item["data"])
        if "idea" not in stored_data:
            stored_data = {"idea": stored_data, "input": {}}
        results.append({
            "version": item["version"],
            "idea": stored_data["idea"],
            "input": stored_data["input"],
            "verdict": json.loads(item["verdict"]),
            "created_at": item["created_at"],
        })
    return results


def store_trace(run_id, data):
    with get_connection() as db:
        db.execute("INSERT INTO traces(run_id,data) VALUES(?,?)", (run_id, json.dumps(data)))


def list_traces(run_id):
    with get_connection() as db:
        rows = db.execute("SELECT data FROM traces WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
    return [json.loads(row["data"]) for row in rows]


def database_ready():
    with get_connection() as db:
        db.execute("SELECT 1")
    return True
