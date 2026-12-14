"""Bounded process-local storage for pending clarifications."""
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from app.schemas.clarification import ClarificationReply, ClarificationState, PendingClarification
from app.services.clarification import apply_reply


class SessionUnavailable(LookupError):
    """The session is absent, expired, reset, or already completed."""


class StaleReply(ValueError):
    """The question ID does not match the current prompt."""


class SessionCapacityError(RuntimeError):
    """All pending slots are in use."""


@dataclass(frozen=True)
class _PendingSession:
    state: PendingClarification
    expires_at: float


class QuerySessions:
    """Serialize each state transition and consume terminal sessions before generation."""

    def __init__(self, *, ttl: float = 900, capacity: int = 256, clock: Callable[[], float] = monotonic):
        self._sessions: dict[UUID, _PendingSession] = {}
        self._lock = Lock()
        self._ttl = ttl
        self._capacity = capacity
        self._clock = clock

    def _remove_expired(self, now: float) -> None:
        for session_id, entry in tuple(self._sessions.items()):
            if entry.expires_at <= now:
                del self._sessions[session_id]

    def open(self, state: PendingClarification) -> UUID:
        with self._lock:
            now = self._clock()
            self._remove_expired(now)
            if len(self._sessions) >= self._capacity:
                raise SessionCapacityError
            session_id = uuid4()
            self._sessions[session_id] = _PendingSession(state, now + self._ttl)
            return session_id

    def reply(self, session_id: UUID, reply: ClarificationReply) -> ClarificationState:
        with self._lock:
            self._remove_expired(self._clock())
            entry = self._sessions.get(session_id)
            if entry is None:
                raise SessionUnavailable

            updated = apply_reply(entry.state, reply)
            if updated is entry.state:
                raise StaleReply
            if isinstance(updated, PendingClarification):
                self._sessions[session_id] = _PendingSession(updated, entry.expires_at)
            else:
                del self._sessions[session_id]
            return updated

    def reset(self, session_id: UUID) -> None:
        with self._lock:
            self._remove_expired(self._clock())
            if self._sessions.pop(session_id, None) is None:
                raise SessionUnavailable
