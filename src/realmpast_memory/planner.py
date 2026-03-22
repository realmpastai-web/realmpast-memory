from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class QueryPlan:
    query: str
    mode: str
    target_attributes: List[str] = field(default_factory=list)
    temporal_focus: str = "current"
    prefers_working_memory: bool = False


def plan_query(query: str) -> QueryPlan:
    lowered = query.lower()
    mode = "direct"
    if any(token in lowered for token in ("how do", "workflow", "steps", "runbook", "deploy", "release")):
        mode = "procedure"
    elif any(
        token in lowered
        for token in ("when", "before", "after", "timeline", "changed", "used to", "current", "latest", "now", "history")
    ):
        mode = "timeline"

    target_attributes: List[str] = []
    if "name" in lowered or "call me" in lowered:
        target_attributes.extend(["preferred_name", "name"])
    if any(token in lowered for token in ("where", "live", "based", "location")):
        target_attributes.append("location")
    if any(token in lowered for token in ("project", "work on", "building")):
        target_attributes.append("current_project")
    if any(token in lowered for token in ("theme", "dark", "light", "vscode")):
        target_attributes.append("ui_theme")
    if any(token in lowered for token in ("concise", "verbose", "communication", "response style", "style")):
        target_attributes.append("communication_style")
    if any(token in lowered for token in ("language", "python", "rust", "javascript", "typescript", "go", "java")):
        target_attributes.append("language_preference")
    if any(token in lowered for token in ("tool", "stack", "environment", "machine", "os")):
        target_attributes.extend(["tooling", "environment"])
    if any(token in lowered for token in ("prefer", "preference", "like")):
        target_attributes.extend(["preference", "ui_theme", "communication_style", "language_preference"])

    temporal_focus = "current"
    if any(token in lowered for token in ("used to", "before", "changed", "history", "previously")):
        temporal_focus = "history"

    prefers_working_memory = any(
        token in lowered for token in ("current goal", "focus", "todo", "working on right now", "next step", "active task")
    )

    # Preserve order while removing duplicates.
    seen = set()
    deduped = []
    for attribute in target_attributes:
        if attribute not in seen:
            seen.add(attribute)
            deduped.append(attribute)

    return QueryPlan(
        query=query,
        mode=mode,
        target_attributes=deduped,
        temporal_focus=temporal_focus,
        prefers_working_memory=prefers_working_memory,
    )
