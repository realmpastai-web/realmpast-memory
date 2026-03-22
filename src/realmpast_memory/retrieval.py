import sqlite3
from datetime import datetime, timezone
from typing import List, Sequence, Set

from .models import MemoryHit, MemoryPacket
from .planner import QueryPlan


STOPWORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "be",
    "did",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "now",
    "of",
    "on",
    "or",
    "the",
    "to",
    "user",
    "what",
    "when",
    "where",
    "who",
    "with",
}


def tokenize(text: str) -> Set[str]:
    tokens = set()
    for raw in text.lower().replace("/", " ").replace("-", " ").split():
        cleaned = "".join(char for char in raw if char.isalnum())
        if cleaned and cleaned not in STOPWORDS and len(cleaned) > 1:
            tokens.add(cleaned)
    return tokens


def overlap_score(query: str, text: str) -> float:
    query_tokens = tokenize(query)
    if not query_tokens:
        return 0.0
    text_tokens = tokenize(text)
    if not text_tokens:
        return 0.0
    overlap = query_tokens.intersection(text_tokens)
    return len(overlap) / float(len(query_tokens))


class Retriever:
    def __init__(self, conn: sqlite3.Connection, fts_enabled: bool) -> None:
        self.conn = conn
        self.fts_enabled = fts_enabled

    def build(self, plan: QueryPlan, limit: int = 5) -> MemoryPacket:
        packet = MemoryPacket(query=plan.query, mode=plan.mode)
        packet.working = self.search_working(plan, limit)
        packet.profile = self.search_profile(plan, limit)
        packet.episodes = self.search_episodes(plan, limit)
        packet.skills = self.search_skills(plan, limit if packet.mode == "procedure" else max(2, limit // 2))
        if packet.mode == "timeline":
            packet.timeline = self.search_timeline(plan, limit)
            packet.conflicts = self.search_conflicts(plan, limit)
        return packet

    def search_working(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        rows = self.conn.execute(
            """
            SELECT key, value, priority, created_at, expires_at
            FROM working_memory
            WHERE active = 1
            ORDER BY priority DESC, created_at DESC
            """
        ).fetchall()
        hits: List[MemoryHit] = []
        for row in rows:
            if row["expires_at"] and self._is_expired(row["expires_at"]):
                continue
            score = overlap_score(plan.query, f"{row['key']} {row['value']}") + float(row["priority"]) * 0.2
            if plan.prefers_working_memory:
                score += 0.8
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    layer="working",
                    score=score,
                    title=row["key"],
                    content=row["value"],
                    source=f"working:{row['created_at']}",
                    metadata={"expires_at": row["expires_at"]},
                )
            )
        return self._top(hits, limit)

    def search_profile(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        rows = self._fact_rows(active_only=True, target_attributes=plan.target_attributes)
        hits: List[MemoryHit] = []
        for row in rows:
            text = f"{row['subject']} {row['attribute']} {row['value']}"
            score = overlap_score(plan.query, text) + self._attribute_boost(plan, row["attribute"], row["kind"])
            if plan.target_attributes and row["attribute"] in plan.target_attributes:
                score += 0.6
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    layer="profile",
                    score=score + float(row["confidence"]) * 0.1 + min(int(row["support_count"]) * 0.08, 0.24),
                    title=f"{row['subject']}.{row['attribute']}",
                    content=row["value"],
                    source=f"session:{row['source_session_id'] or 'unknown'}",
                    metadata={
                        "fact_id": row["id"],
                        "valid_from": row["valid_from"],
                        "kind": row["kind"],
                        "support_count": row["support_count"],
                    },
                )
            )
        return self._top(hits, limit)

    def search_episodes(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        query_tokens = list(tokenize(plan.query))
        if not query_tokens:
            return []
        if self.fts_enabled:
            try:
                match_query = " OR ".join(f'"{token}"' for token in query_tokens[:8])
                rows = self.conn.execute(
                    """
                    SELECT rowid AS message_id, session_id, role, created_at, content, bm25(message_fts) AS rank
                    FROM message_fts
                    WHERE message_fts MATCH ?
                    LIMIT ?
                    """,
                    (match_query, limit * 3),
                ).fetchall()
                hits = [
                    MemoryHit(
                        layer="episode",
                        score=(1.0 / (1.0 + max(float(row["rank"]), 0.0))) + overlap_score(plan.query, row["content"]),
                        title=f"{row['role']} message",
                        content=row["content"],
                        source=f"session:{row['session_id']}",
                        metadata={"message_id": row["message_id"], "created_at": row["created_at"]},
                    )
                    for row in rows
                ]
                hits = [hit for hit in hits if hit.score > 0]
                return self._top(hits, limit)
            except sqlite3.OperationalError:
                pass

        clauses = " OR ".join(["LOWER(content) LIKE ?"] * len(query_tokens))
        params = tuple(f"%{token}%" for token in query_tokens)
        rows = self.conn.execute(
            f"""
            SELECT id, session_id, role, created_at, content
            FROM messages
            WHERE {clauses}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            params + (limit * 3,),
        ).fetchall()
        hits = [
            MemoryHit(
                layer="episode",
                score=overlap_score(plan.query, row["content"]),
                title=f"{row['role']} message",
                content=row["content"],
                source=f"session:{row['session_id']}",
                metadata={"message_id": row["id"], "created_at": row["created_at"]},
            )
            for row in rows
        ]
        hits = [hit for hit in hits if hit.score > 0]
        return self._top(hits, limit)

    def search_skills(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        rows = self.conn.execute(
            """
            SELECT id, name, content, tags, updated_at
            FROM skills
            ORDER BY updated_at DESC
            """
        ).fetchall()
        hits: List[MemoryHit] = []
        for row in rows:
            score = overlap_score(plan.query, f"{row['name']} {row['content']} {row['tags'] or ''}") + self._skill_boost(plan)
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    layer="skill",
                    score=score,
                    title=row["name"],
                    content=row["content"],
                    source=f"skill:{row['id']}",
                    metadata={"tags": row["tags"], "updated_at": row["updated_at"]},
                )
            )
        return self._top(hits, limit)

    def search_timeline(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        rows = self._fact_rows(active_only=False, target_attributes=plan.target_attributes)
        hits: List[MemoryHit] = []
        for row in rows:
            text = f"{row['subject']} {row['attribute']} {row['value']}"
            score = overlap_score(plan.query, text) + self._attribute_boost(plan, row["attribute"], "timeline")
            if plan.target_attributes and row["attribute"] in plan.target_attributes:
                score += 0.5
            if score <= 0:
                continue
            state = "current" if row["active"] else "historical"
            hits.append(
                MemoryHit(
                    layer="timeline",
                    score=score,
                    title=f"{row['subject']}.{row['attribute']} ({state})",
                    content=row["value"],
                    source=f"session:{row['source_session_id'] or 'unknown'}",
                    metadata={"valid_from": row["valid_from"], "valid_to": row["valid_to"], "active": bool(row["active"])},
                )
            )
        return self._top(hits, limit)

    def search_conflicts(self, plan: QueryPlan, limit: int) -> List[MemoryHit]:
        clauses = []
        params: List[str] = []
        if plan.target_attributes:
            placeholders = ",".join(["?"] * len(plan.target_attributes))
            clauses.append(f"old.attribute IN ({placeholders})")
            params.extend(plan.target_attributes)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"""
            SELECT old.subject, old.attribute, old.value AS old_value, new.value AS new_value,
                   old.valid_from AS old_from, old.valid_to AS old_to, new.valid_from AS new_from
            FROM facts old
            JOIN facts new ON old.superseded_by = new.id
            {where_sql}
            ORDER BY new.valid_from DESC
            """,
            tuple(params),
        ).fetchall()
        hits: List[MemoryHit] = []
        for row in rows:
            text = f"{row['subject']} {row['attribute']} {row['old_value']} {row['new_value']}"
            score = overlap_score(plan.query, text) + self._attribute_boost(plan, row["attribute"], "timeline")
            if plan.target_attributes and row["attribute"] in plan.target_attributes:
                score += 0.5
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    layer="conflict",
                    score=score,
                    title=f"{row['subject']}.{row['attribute']} updated",
                    content=f"{row['old_value']} -> {row['new_value']}",
                    source=f"{row['old_from']} to {row['new_from']}",
                    metadata={"old_to": row["old_to"]},
                )
            )
        return self._top(hits, limit)

    def _attribute_boost(self, plan: QueryPlan, attribute: str, kind: str) -> float:
        lowered = plan.query.lower()
        boost = 0.0
        if ("name" in lowered or "call me" in lowered) and attribute in {"name", "preferred_name"}:
            boost += 0.8
        if ("prefer" in lowered or "like" in lowered or "theme" in lowered or "style" in lowered) and (
            kind == "preference" or attribute in {"ui_theme", "communication_style", "language_preference", "preference"}
        ):
            boost += 0.8
        if ("project" in lowered or "work on" in lowered or "building" in lowered) and attribute == "current_project":
            boost += 0.8
        if ("where" in lowered or "live" in lowered or "based" in lowered) and attribute == "location":
            boost += 0.8
        if ("use" in lowered or "stack" in lowered or "tool" in lowered or "environment" in lowered) and attribute in {
            "tooling",
            "environment",
        }:
            boost += 0.7
        if plan.mode == "timeline":
            boost += 0.15
        return boost

    def _skill_boost(self, plan: QueryPlan) -> float:
        lowered = plan.query.lower()
        if plan.mode == "procedure" or any(token in lowered for token in ("how do", "workflow", "steps", "deploy", "release", "runbook")):
            return 0.7
        return 0.0

    def _fact_rows(self, active_only: bool, target_attributes: Sequence[str]) -> List[sqlite3.Row]:
        clauses = []
        params: List[str] = []
        if active_only:
            clauses.append("active = 1")
        if target_attributes:
            placeholders = ",".join(["?"] * len(target_attributes))
            clauses.append(f"attribute IN ({placeholders})")
            params.extend(target_attributes)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.conn.execute(
            f"""
            SELECT id, subject, attribute, canonical_value, value, kind, confidence, support_count,
                   active, valid_from, valid_to, source_session_id
            FROM facts
            {where_sql}
            ORDER BY valid_from DESC
            """,
            tuple(params),
        ).fetchall()

    def _top(self, hits: Sequence[MemoryHit], limit: int) -> List[MemoryHit]:
        return sorted(hits, key=lambda item: item.score, reverse=True)[:limit]

    def _is_expired(self, value: str) -> bool:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed <= datetime.now(timezone.utc)
