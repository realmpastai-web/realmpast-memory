import re
from typing import Callable, List

from .models import Observation


PatternBuilder = Callable[[str], Observation]


class HeuristicExtractor:
    def __init__(self) -> None:
        self._patterns = [
            (
                re.compile(r"\bmy name is (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "name", value.strip(), "profile", 0.97),
            ),
            (
                re.compile(r"\bcall me (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "preferred_name", value.strip(), "profile", 0.95),
            ),
            (
                re.compile(r"\bi(?: am|'m) based in (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "location", value.strip(), "profile", 0.9),
            ),
            (
                re.compile(r"\bi live in (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "location", value.strip(), "profile", 0.9),
            ),
            (
                re.compile(r"\bi work on (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "current_project", value.strip(), "profile", 0.84),
            ),
            (
                re.compile(r"\bi(?: am|'m) working on (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation("user", "current_project", value.strip(), "profile", 0.84),
            ),
            (
                re.compile(r"\bi use (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_tooling_attribute(value),
                    value.strip(),
                    "profile",
                    0.76,
                ),
            ),
            (
                re.compile(r"\bi prefer (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_preference_attribute(value),
                    value.strip(),
                    "preference",
                    0.88,
                ),
            ),
            (
                re.compile(r"\bi switched to (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_preference_attribute(value),
                    value.strip(),
                    "preference",
                    0.93,
                ),
            ),
            (
                re.compile(r"\bi changed to (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_preference_attribute(value),
                    value.strip(),
                    "preference",
                    0.9,
                ),
            ),
            (
                re.compile(r"\bi like (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_preference_attribute(value),
                    value.strip(),
                    "preference",
                    0.68,
                ),
            ),
            (
                re.compile(r"\bi dislike (?P<value>[^.!?\n]+)", re.IGNORECASE),
                lambda value: Observation(
                    "user",
                    self._infer_preference_attribute(value),
                    "dislikes " + value.strip(),
                    "preference",
                    0.7,
                ),
            ),
        ]

    def extract(self, content: str) -> List[Observation]:
        observations: List[Observation] = []
        normalized = re.sub(r"\s+", " ", content).strip()
        for pattern, builder in self._patterns:
            for match in pattern.finditer(normalized):
                value = self._clean_value(match.group("value"))
                if value:
                    observations.append(builder(value))
        return self._dedupe(observations)

    def _infer_preference_attribute(self, value: str) -> str:
        lowered = value.lower()
        if any(token in lowered for token in ("light mode", "dark mode", "theme", "vscode", "terminal")):
            return "ui_theme"
        if any(token in lowered for token in ("concise", "verbose", "brief", "detailed", "short responses")):
            return "communication_style"
        if any(token in lowered for token in ("python", "rust", "typescript", "javascript", "go", "java")):
            return "language_preference"
        return "preference"

    def _infer_tooling_attribute(self, value: str) -> str:
        lowered = value.lower()
        if any(token in lowered for token in ("mac", "macos", "ubuntu", "linux", "windows")):
            return "environment"
        return "tooling"

    def _clean_value(self, value: str) -> str:
        cleaned = value.strip().strip(" .,!?:;")
        return cleaned

    def _dedupe(self, observations: List[Observation]) -> List[Observation]:
        seen = set()
        unique: List[Observation] = []
        for observation in observations:
            key = (observation.subject, observation.attribute, observation.value.lower())
            if key in seen:
                continue
            seen.add(key)
            unique.append(observation)
        return unique
