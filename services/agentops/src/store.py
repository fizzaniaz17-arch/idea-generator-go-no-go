import json
import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from services.common import storage


class BudgetNotConfigured(LookupError):
    pass


class BudgetExceeded(ValueError):
    pass


class ReservationNotFound(LookupError):
    pass


class ReservationFinalized(ValueError):
    pass


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    configured_path = os.getenv("AGENTOPS_DB_PATH")
    database_path = Path(configured_path) if configured_path else storage.DB_PATH
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def initialize() -> None:
    with _connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS traces (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              run_id TEXT NOT NULL,
              data TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_traces_run_id_id
              ON traces(run_id, id);
            CREATE TABLE IF NOT EXISTS agentops_run_budgets (
              run_id TEXT PRIMARY KEY,
              budget_usd REAL NOT NULL CHECK (budget_usd >= 0),
              spent_usd REAL NOT NULL DEFAULT 0 CHECK (spent_usd >= 0),
              reserved_usd REAL NOT NULL DEFAULT 0 CHECK (reserved_usd >= 0)
            );
            CREATE TABLE IF NOT EXISTS agentops_budget_reservations (
              reservation_id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL,
              reserved_usd REAL NOT NULL CHECK (reserved_usd >= 0),
              actual_cost_usd REAL,
              status TEXT NOT NULL
                CHECK (status IN ('reserved', 'settled', 'released')),
              created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
              finalized_at TEXT,
              FOREIGN KEY (run_id) REFERENCES agentops_run_budgets(run_id)
            );
            CREATE INDEX IF NOT EXISTS idx_agentops_reservations_run_id
              ON agentops_budget_reservations(run_id, status);
            """
        )


def add_trace(payload: dict[str, Any]) -> int:
    with _connection() as db:
        cursor = db.execute(
            "INSERT INTO traces(run_id, data) VALUES (?, ?)",
            (payload["run_id"], json.dumps(payload, ensure_ascii=False)),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("SQLite did not return the trace record ID")
        return cursor.lastrowid


def trace_count() -> int:
    with _connection() as db:
        row = db.execute("SELECT COUNT(*) AS count FROM traces").fetchone()
    return int(row["count"])


def get_traces(run_id: str | None = None) -> list[dict[str, Any]]:
    with _connection() as db:
        if run_id is None:
            rows = db.execute(
                "SELECT id, data FROM traces ORDER BY id"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, data FROM traces WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
    events: list[dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row["data"])
        if not isinstance(payload, dict):
            raise TypeError(f"Trace record {row['id']} is not a JSON object")
        payload["trace_id"] = int(row["id"])
        events.append(payload)
    return events


def set_budget(run_id: str, budget_usd: float) -> dict[str, Any]:
    with _connection() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT spent_usd, reserved_usd FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if existing and existing["spent_usd"] + existing["reserved_usd"] > budget_usd:
            raise BudgetExceeded("New budget is below spent and reserved costs")
        db.execute(
            """
            INSERT INTO agentops_run_budgets(run_id, budget_usd)
            VALUES (?, ?)
            ON CONFLICT(run_id) DO UPDATE SET budget_usd = excluded.budget_usd
            """,
            (run_id, budget_usd),
        )
        row = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return _budget_summary(row)


def get_budget(run_id: str) -> dict[str, Any]:
    with _connection() as db:
        row = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    if row is None:
        raise BudgetNotConfigured(f"No budget is configured for run '{run_id}'")
    return _budget_summary(row)


def reserve_budget(run_id: str, estimated_cost_usd: float) -> dict[str, Any]:
    with _connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise BudgetNotConfigured(f"No budget is configured for run '{run_id}'")
        committed = row["spent_usd"] + row["reserved_usd"]
        if committed + estimated_cost_usd > row["budget_usd"] + 1e-12:
            raise BudgetExceeded("Run budget would be exceeded")

        reservation_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO agentops_budget_reservations(
              reservation_id, run_id, reserved_usd, status
            ) VALUES (?, ?, ?, 'reserved')
            """,
            (reservation_id, run_id, estimated_cost_usd),
        )
        db.execute(
            """
            UPDATE agentops_run_budgets
            SET reserved_usd = reserved_usd + ?
            WHERE run_id = ?
            """,
            (estimated_cost_usd, run_id),
        )
        updated = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return {"reservation_id": reservation_id, **_budget_summary(updated)}


def settle_reservation(
    run_id: str,
    reservation_id: str,
    actual_cost_usd: float,
) -> dict[str, Any]:
    with _connection() as db:
        db.execute("BEGIN IMMEDIATE")
        reservation = _get_reservation(db, run_id, reservation_id)
        if reservation is None:
            raise ReservationNotFound("Budget reservation was not found")
        if reservation["status"] != "reserved":
            raise ReservationFinalized("Budget reservation is already finalized")
        db.execute(
            """
            UPDATE agentops_run_budgets
            SET spent_usd = spent_usd + ?,
                reserved_usd = reserved_usd - ?
            WHERE run_id = ?
            """,
            (actual_cost_usd, reservation["reserved_usd"], run_id),
        )
        db.execute(
            """
            UPDATE agentops_budget_reservations
            SET actual_cost_usd = ?, status = 'settled',
                finalized_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE reservation_id = ?
            """,
            (actual_cost_usd, reservation_id),
        )
        budget = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return {
            "reservation_id": reservation_id,
            "status": "settled",
            **_budget_summary(budget),
        }


def release_reservation(run_id: str, reservation_id: str) -> dict[str, Any]:
    with _connection() as db:
        db.execute("BEGIN IMMEDIATE")
        reservation = _get_reservation(db, run_id, reservation_id)
        if reservation is None:
            raise ReservationNotFound("Budget reservation was not found")
        if reservation["status"] != "reserved":
            raise ReservationFinalized("Budget reservation is already finalized")
        db.execute(
            """
            UPDATE agentops_run_budgets
            SET reserved_usd = reserved_usd - ?
            WHERE run_id = ?
            """,
            (reservation["reserved_usd"], run_id),
        )
        db.execute(
            """
            UPDATE agentops_budget_reservations
            SET status = 'released',
                finalized_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE reservation_id = ?
            """,
            (reservation_id,),
        )
        budget = db.execute(
            "SELECT * FROM agentops_run_budgets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return {
            "reservation_id": reservation_id,
            "status": "released",
            **_budget_summary(budget),
        }


def _get_reservation(
    db: sqlite3.Connection,
    run_id: str,
    reservation_id: str,
) -> sqlite3.Row | None:
    return db.execute(
        """
        SELECT reservation_id, reserved_usd, status
        FROM agentops_budget_reservations
        WHERE reservation_id = ? AND run_id = ?
        """,
        (reservation_id, run_id),
    ).fetchone()


def _budget_summary(row: sqlite3.Row) -> dict[str, Any]:
    remaining = row["budget_usd"] - row["spent_usd"] - row["reserved_usd"]
    return {
        "run_id": row["run_id"],
        "budget_usd": row["budget_usd"],
        "spent_usd": row["spent_usd"],
        "reserved_usd": row["reserved_usd"],
        "remaining_usd": max(0.0, remaining),
        "over_budget": remaining < -1e-12,
    }
