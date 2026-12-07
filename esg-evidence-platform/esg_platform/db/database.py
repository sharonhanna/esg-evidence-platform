"""SQLite connection management, schema initialization, and query helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from esg_platform.config import DB_PATH
from esg_platform.db.seed_factors import AGENT_DEFINITIONS_SEED, EMISSION_FACTORS_SEED

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with db_session(db_path) as conn:
        conn.executescript(schema_sql)
        for ef in EMISSION_FACTORS_SEED:
            conn.execute(
                """
                INSERT INTO emission_factors (
                    id, factor_key, scope, method, activity_type, region,
                    factor_value, numerator_unit, denominator_unit,
                    source_name, source_url, publication_year, version, is_active, notes
                ) VALUES (
                    :id, :factor_key, :scope, :method, :activity_type, :region,
                    :factor_value, :numerator_unit, :denominator_unit,
                    :source_name, :source_url, :publication_year, :version, :is_active, :notes
                )
                ON CONFLICT(id) DO UPDATE SET
                    factor_value = excluded.factor_value,
                    source_name = excluded.source_name,
                    version = excluded.version,
                    is_active = excluded.is_active,
                    notes = excluded.notes
                """,
                ef,
            )
        for ag in AGENT_DEFINITIONS_SEED:
            conn.execute(
                """
                INSERT INTO agent_registry (
                    agent_id, display_name, step_order, execution_mode, description,
                    input_schema_json, output_schema_json, tools_json
                ) VALUES (
                    :agent_id, :display_name, :step_order, :execution_mode, :description,
                    :input_schema_json, :output_schema_json, :tools_json
                )
                ON CONFLICT(agent_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    step_order = excluded.step_order,
                    execution_mode = excluded.execution_mode,
                    description = excluded.description,
                    input_schema_json = excluded.input_schema_json,
                    output_schema_json = excluded.output_schema_json,
                    tools_json = excluded.tools_json
                """,
                ag,
            )


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def log_audit(
    conn: sqlite3.Connection,
    audit_id: str,
    run_id: str,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any],
    created_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (id, run_id, actor, action, entity_type, entity_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_id,
            run_id,
            actor,
            action,
            entity_type,
            entity_id,
            json.dumps(details, default=str),
            created_at,
        ),
    )
