from __future__ import annotations

from dataclasses import dataclass, field

from anvil.types import JsonObject


@dataclass
class AgentCoreMemory:
    """In-process stand-in for AgentCore Memory. Never stores unredacted Connect PII."""

    _sessions: dict[str, list[JsonObject]] = field(default_factory=dict)
    _audit: list[JsonObject] = field(default_factory=list)

    def write_event(self, session_id: str, event: JsonObject) -> None:
        self._sessions.setdefault(session_id, []).append(event)
        self._audit.append({"session_id": session_id, **event})

    def session_events(self, session_id: str) -> tuple[JsonObject, ...]:
        return tuple(self._sessions.get(session_id, ()))

    def audit_log(self) -> tuple[JsonObject, ...]:
        return tuple(self._audit)

    def dump_text(self) -> str:
        return str(self._audit)
