"""Dialogue state: short-lived conversation state, kept apart from workflows.

Implements SPEC "How a turn works" (Two kinds of state): dialogue state
is the last question, the choices on screen and the pending slot; it is
short-lived and disposable. Workflow state (which step of which run,
what the device looked like) is saved on disk and owned by
core/workflow.py. Losing the dialogue must never lose the workflow.

Design note: this store is keyed per chat (cf. turn_intake's per-chat
state, SPEC:310) and holds nothing an executor could act on -- no
approvals, no device state. Expiry is by inactivity, not by trust: a
stale dialogue simply restarts the conversation with a short summary
of the last verified workflow state (SPEC:99). Persistence here is a
convenience only; correctness lives in workflow.py's journal.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DialogueState:
    chat_key: str
    language: str = "pt-BR"
    last_question: str | None = None
    choices_on_screen: tuple[str, ...] = ()
    pending_slot: str | None = None
    pending_proposal_id: str | None = None
    open_challenge_id: str | None = None
    updated_at: float | None = None
    extra: dict = field(default_factory=dict)


class DialogueStore:
    """Short-lived per-chat dialogue state. M1 chooses storage (in-memory
    is acceptable); the interface is what must stay workflow-free."""

    def get(self, chat_key: str) -> DialogueState | None:
        raise NotImplementedError

    def put(self, state: DialogueState) -> None:
        raise NotImplementedError

    def clear(self, chat_key: str) -> None:
        raise NotImplementedError

    def expire_stale(self, *, now: float, max_idle_seconds: float) -> int:
        """Drop idle dialogues; returns how many were dropped."""
        raise NotImplementedError
