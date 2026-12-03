from services.common.storage import get_connection, init_db


def test_fresh_sqlite_database_runs_initial_migration(tmp_path, monkeypatch):
    database_path = (tmp_path / "member1.sqlite").as_posix()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path}")
    init_db()

    with get_connection() as db:
        migrations = db.execute("SELECT version FROM schema_migrations").fetchall()
        tables = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert [row["version"] for row in migrations] == [1]
    assert {
        "users",
        "sessions",
        "profiles",
        "runs",
        "ideas",
        "idea_versions",
        "traces",
    }.issubset(tables)
