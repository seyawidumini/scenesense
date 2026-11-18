"""SQLite persistence repository for SceneSense game sessions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from engine.session import (
    AccusationRecord,
    DialogueTurn,
    GameSession,
    InvestigationState,
)


class SessionStore:
    """Manages independent SQLite persistence for GameSession instances."""

    def __init__(self, db_path: str | Path = "data/sessions.db") -> None:
        self.is_memory = str(db_path) == ":memory:"
        self.db_path = Path(db_path) if not self.is_memory else Path(":memory:")
        self._memory_conn: sqlite3.Connection | None = None
        if not self.is_memory:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_conn = sqlite3.connect(":memory:")
            self._memory_conn.row_factory = sqlite3.Row
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self.is_memory and self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    current_scene_id TEXT NOT NULL,
                    current_location TEXT NOT NULL,
                    discovered_evidence_ids TEXT NOT NULL,
                    available_actions TEXT NOT NULL,
                    conversation_history TEXT NOT NULL,
                    accusation TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_session(self, session: GameSession) -> None:
        """Create or update a game session in SQLite."""
        session.updated_at = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, case_id, state, current_scene_id, current_location,
                    discovered_evidence_ids, available_actions, conversation_history,
                    accusation, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    case_id = excluded.case_id,
                    state = excluded.state,
                    current_scene_id = excluded.current_scene_id,
                    current_location = excluded.current_location,
                    discovered_evidence_ids = excluded.discovered_evidence_ids,
                    available_actions = excluded.available_actions,
                    conversation_history = excluded.conversation_history,
                    accusation = excluded.accusation,
                    updated_at = excluded.updated_at
                """,
                (
                    session.session_id,
                    session.case_id,
                    session.state.value,
                    session.current_scene_id,
                    session.current_location,
                    json.dumps(session.discovered_evidence_ids),
                    json.dumps(session.available_actions),
                    json.dumps([t.model_dump() for t in session.conversation_history]),
                    json.dumps(session.accusation.model_dump()) if session.accusation else None,
                    session.created_at,
                    session.updated_at,
                ),
            )
            conn.commit()

    def get_session(self, session_id: str) -> GameSession | None:
        """Retrieve a session by its unique ID."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            raw_accusation = row["accusation"]
            accusation_obj = (
                AccusationRecord.model_validate(json.loads(raw_accusation))
                if raw_accusation
                else None
            )

            raw_history = json.loads(row["conversation_history"])
            turns = [DialogueTurn.model_validate(t) for t in raw_history]

            session = GameSession(
                session_id=row["session_id"],
                case_id=row["case_id"],
                state=InvestigationState(row["state"]),
                current_scene_id=row["current_scene_id"],
                current_location=row["current_location"],
                discovered_evidence_ids=json.loads(row["discovered_evidence_ids"]),
                available_actions=json.loads(row["available_actions"]),
                conversation_history=turns,
                accusation=accusation_obj,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            cursor.close()
            return session

    def list_sessions(self) -> list[GameSession]:
        """List all persisted sessions."""
        with self._get_connection() as conn:
            cursor = conn.execute("SELECT session_id FROM sessions ORDER BY created_at DESC")
            rows = cursor.fetchall()
            sessions = []
            for r in rows:
                s = self.get_session(r["session_id"])
                if s:
                    sessions.append(s)
            return sessions
