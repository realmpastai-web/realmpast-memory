from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    created_at: Optional[str] = None


@dataclass(frozen=True)
class Observation:
    subject: str
    attribute: str
    value: str
    kind: str = "profile"
    confidence: float = 0.8
    valid_at: Optional[str] = None


@dataclass
class MemoryHit:
    layer: str
    score: float
    title: str
    content: str
    source: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MemoryPacket:
    query: str
    mode: str
    profile: List[MemoryHit] = field(default_factory=list)
    working: List[MemoryHit] = field(default_factory=list)
    episodes: List[MemoryHit] = field(default_factory=list)
    skills: List[MemoryHit] = field(default_factory=list)
    timeline: List[MemoryHit] = field(default_factory=list)
    conflicts: List[MemoryHit] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "mode": self.mode,
            "profile": [item.to_dict() for item in self.profile],
            "working": [item.to_dict() for item in self.working],
            "episodes": [item.to_dict() for item in self.episodes],
            "skills": [item.to_dict() for item in self.skills],
            "timeline": [item.to_dict() for item in self.timeline],
            "conflicts": [item.to_dict() for item in self.conflicts],
        }

