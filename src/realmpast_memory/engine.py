import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional, Sequence

from .extractor import HeuristicExtractor
from .models import MemoryPacket, Message, Observation
from .planner import QueryPlan, plan_query
from .retrieval import Retriever


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MemoryEngine:
    def __init__(self, db_path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.extractor = HeuristicExtractor()
        self.fts_enabled = False
        self._init_schema()

    def ingest_session(
        self,
        session_id: str,
        messages: Iterable[Message],
        started_at: Optional[str] = None,
        ended_at: Optional[str] = None,
    ) -> None:
        message_list = list(messages)
        session_started = started_at or (message_list[0].created_at if message_list and message_list[0].created_at else utc_now())
        self.conn.execute(
            """
            INSERT INTO sessions(id, started_at, ended_at)
            VALUES(?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              started_at = excluded.started_at,
              ended_at = COALESCE(excluded.ended_at, sessions.ended_at)
            """,
            (session_id, session_started, ended_at),
        )

        for message in message_list:
            created_at = message.created_at or session_started
            cursor = self.conn.execute(
                """
                INSERT INTO messages(session_id, role, content, created_at)
                VALUES(?, ?, ?, ?)
                """,
                (session_id, message.role, message.content, created_at),
            )
            message_id = int(cursor.lastrowid)
            self._index_message(message_id, session_id, message.role, message.content, created_at)

            if message.role.lower() == "user":
                observations = self.extractor.extract(message.content)
                for observation in observations:
                    self._remember_observation(observation, session_id, message_id, created_at)

        if ended_at:
            self.conn.execute("UPDATE sessions SET ended_at = ? WHERE id = ?", (ended_at, session_id))
        self.conn.commit()

    def set_working_memory(
        self,
        key: str,
        value: str,
        priority: float = 1.0,
        ttl_hours: Optional[float] = 24,
        source_session_id: Optional[str] = None,
    ) -> None:
        created_at = utc_now()
        expires_at = None
        if ttl_hours is not None:
            expires_at = (
                datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
            ).replace(microsecond=0).isoformat().replace("+00:00", "Z")

        self.conn.execute("UPDATE working_memory SET active = 0 WHERE key = ? AND active = 1", (key,))
        self.conn.execute(
            """
            INSERT INTO working_memory(key, value, priority, source_session_id, created_at, expires_at, active)
            VALUES(?, ?, ?, ?, ?, ?, 1)
            """,
            (key, value, priority, source_session_id, created_at, expires_at),
        )
        self.conn.commit()

    def add_skill(self, name: str, content: str, tags: Optional[Sequence[str]] = None) -> None:
        now = utc_now()
        tag_blob = ",".join(tags or [])
        self.conn.execute(
            """
            INSERT INTO skills(name, content, tags, created_at, updated_at)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
              content = excluded.content,
              tags = excluded.tags,
              updated_at = excluded.updated_at
            """,
            (name, content, tag_blob, now, now),
        )
        self.conn.commit()

    def build_memory_packet(self, query: str, limit: int = 5) -> MemoryPacket:
        retriever = Retriever(self.conn, self.fts_enabled)
        return retriever.build(plan_query(query), limit=limit)

    def answer(self, query: str, limit: int = 5) -> str:
        packet = self.build_memory_packet(query, limit=limit)
        plan = plan_query(query)
        lines = [f"Mode: {packet.mode}", f"Query: {packet.query}"]
        best = self._best_answer_line(packet, plan)
        if best:
            lines.append(f"Best answer: {best}")
        if packet.profile:
            lines.append("Current facts:")
            for hit in packet.profile[:3]:
                lines.append(f"- {hit.title} = {hit.content} [{hit.source}]")
        if packet.working:
            lines.append("Working memory:")
            for hit in packet.working[:3]:
                lines.append(f"- {hit.title}: {hit.content}")
        if packet.skills:
            lines.append("Skills:")
            for hit in packet.skills[:2]:
                lines.append(f"- {hit.title}")
        if packet.timeline:
            lines.append("Timeline:")
            for hit in packet.timeline[:3]:
                lines.append(f"- {hit.title}: {hit.content}")
        if packet.episodes:
            lines.append("Episodes:")
            for hit in packet.episodes[:2]:
                lines.append(f"- {hit.content}")
        return "\n".join(lines)

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions(
              id TEXT PRIMARY KEY,
              started_at TEXT NOT NULL,
              ended_at TEXT
            );

            CREATE TABLE IF NOT EXISTS messages(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
              role TEXT NOT NULL,
              content TEXT NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

            CREATE TABLE IF NOT EXISTS facts(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              subject TEXT NOT NULL,
              attribute TEXT NOT NULL,
              canonical_value TEXT,
              value TEXT NOT NULL,
              kind TEXT NOT NULL,
              confidence REAL NOT NULL,
              support_count INTEGER NOT NULL DEFAULT 1,
              active INTEGER NOT NULL DEFAULT 1,
              source_session_id TEXT,
              source_message_id INTEGER,
              valid_from TEXT NOT NULL,
              last_observed_at TEXT,
              valid_to TEXT,
              superseded_by INTEGER
            );

            CREATE INDEX IF NOT EXISTS idx_facts_lookup ON facts(subject, attribute, active, valid_from DESC);

            CREATE TABLE IF NOT EXISTS observations(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              subject TEXT NOT NULL,
              attribute TEXT NOT NULL,
              canonical_value TEXT,
              value TEXT NOT NULL,
              kind TEXT NOT NULL,
              confidence REAL NOT NULL,
              source_session_id TEXT,
              source_message_id INTEGER,
              observed_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_observations_lookup
            ON observations(subject, attribute, canonical_value, observed_at DESC);

            CREATE TABLE IF NOT EXISTS working_memory(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              key TEXT NOT NULL,
              value TEXT NOT NULL,
              priority REAL NOT NULL DEFAULT 1.0,
              source_session_id TEXT,
              created_at TEXT NOT NULL,
              expires_at TEXT,
              active INTEGER NOT NULL DEFAULT 1
            );

            CREATE INDEX IF NOT EXISTS idx_working_lookup ON working_memory(active, expires_at, priority DESC);

            CREATE TABLE IF NOT EXISTS skills(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT NOT NULL UNIQUE,
              content TEXT NOT NULL,
              tags TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        self._ensure_column("facts", "canonical_value", "TEXT")
        self._ensure_column("facts", "support_count", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("facts", "last_observed_at", "TEXT")
        try:
            self.conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS message_fts
                USING fts5(session_id UNINDEXED, role UNINDEXED, created_at UNINDEXED, content)
                """
            )
            self.fts_enabled = True
        except sqlite3.OperationalError:
            self.fts_enabled = False
        self.conn.commit()

    def _index_message(self, message_id: int, session_id: str, role: str, content: str, created_at: str) -> None:
        if not self.fts_enabled:
            return
        self.conn.execute(
            """
            INSERT INTO message_fts(rowid, session_id, role, created_at, content)
            VALUES(?, ?, ?, ?, ?)
            """,
            (message_id, session_id, role, created_at, content),
        )

    def _remember_observation(
        self,
        observation: Observation,
        session_id: str,
        message_id: int,
        valid_from: Optional[str] = None,
    ) -> None:
        timestamp = valid_from or observation.valid_at or utc_now()
        canonical_value = self._canonicalize(observation.attribute, observation.value)
        self.conn.execute(
            """
            INSERT INTO observations(
              subject, attribute, canonical_value, value, kind, confidence,
              source_session_id, source_message_id, observed_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation.subject,
                observation.attribute,
                canonical_value,
                observation.value,
                observation.kind,
                observation.confidence,
                session_id,
                message_id,
                timestamp,
            ),
        )

        if not self._should_promote(observation, canonical_value):
            return

        existing = self.conn.execute(
            """
            SELECT id, value, canonical_value, support_count, confidence
            FROM facts
            WHERE subject = ? AND attribute = ? AND active = 1
            ORDER BY valid_from DESC
            LIMIT 1
            """,
            (observation.subject, observation.attribute),
        ).fetchone()

        if existing and (
            (existing["canonical_value"] and existing["canonical_value"] == canonical_value)
            or existing["value"].strip().lower() == observation.value.strip().lower()
        ):
            self.conn.execute(
                """
                UPDATE facts
                SET support_count = support_count + 1,
                    last_observed_at = ?,
                    confidence = CASE WHEN confidence < ? THEN ? ELSE confidence END
                WHERE id = ?
                """,
                (timestamp, observation.confidence, observation.confidence, existing["id"]),
            )
            return

        cursor = self.conn.execute(
            """
            INSERT INTO facts(
              subject, attribute, canonical_value, value, kind, confidence, support_count, active,
              source_session_id, source_message_id, valid_from, last_observed_at, valid_to, superseded_by
            )
            VALUES(?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                observation.subject,
                observation.attribute,
                canonical_value,
                observation.value,
                observation.kind,
                observation.confidence,
                session_id,
                message_id,
                timestamp,
                timestamp,
            ),
        )
        new_id = int(cursor.lastrowid)

        if existing:
            self.conn.execute(
                """
                UPDATE facts
                SET active = 0, valid_to = ?, superseded_by = ?
                WHERE id = ?
                """,
                (timestamp, new_id, existing["id"]),
            )

    def _should_promote(self, observation: Observation, canonical_value: str) -> bool:
        if observation.confidence >= self._promotion_threshold(observation):
            return True
        row = self.conn.execute(
            """
            SELECT COUNT(*) AS hits
            FROM observations
            WHERE subject = ? AND attribute = ? AND canonical_value = ?
            """,
            (observation.subject, observation.attribute, canonical_value),
        ).fetchone()
        return int(row["hits"]) >= 2

    def _promotion_threshold(self, observation: Observation) -> float:
        if observation.attribute in {"name", "preferred_name", "location"}:
            return 0.8
        if observation.attribute in {"ui_theme", "communication_style", "current_project"}:
            return 0.82
        if observation.kind == "profile":
            return 0.75
        return 0.85

    def _canonicalize(self, attribute: str, value: str) -> str:
        lowered = " ".join(value.lower().split())
        if attribute == "ui_theme":
            if "dark" in lowered:
                return "dark mode"
            if "light" in lowered:
                return "light mode"
        if attribute == "communication_style":
            if any(token in lowered for token in ("concise", "brief", "short")):
                return "concise"
            if any(token in lowered for token in ("verbose", "detailed", "long")):
                return "detailed"
        return lowered

    def _ensure_column(self, table: str, column: str, definition: str) -> None:
        rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        if column in {row["name"] for row in rows}:
            return
        self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _best_answer_line(self, packet: MemoryPacket, plan: QueryPlan) -> Optional[str]:
        if plan.mode == "procedure" and packet.skills:
            return packet.skills[0].title
        if plan.prefers_working_memory and packet.working:
            return packet.working[0].content
        if plan.temporal_focus == "history" and packet.conflicts:
            return packet.conflicts[0].content
        if packet.profile:
            return packet.profile[0].content
        if packet.timeline:
            return packet.timeline[0].content
        if packet.episodes:
            return packet.episodes[0].content
        return None
