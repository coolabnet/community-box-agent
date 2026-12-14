"""Turn router: rules first, then a TF-IDF classifier hook.

Implements SPEC "How a turn works" (Routing): greetings, yes/no, menu
numbers and answers to the question a workflow just asked are matched
without any model; global intents (pause, resume, repeat, explain,
correct, back, status, cancel, help) work at any time; what the rules
miss goes to a calibrated TF-IDF classifier; if it is unsure, the agent
offers two or three choices.

Design note: routing is deterministic before it is statistical, and a
low-confidence classification must never guess an action -- it degrades
to a choice list for dialogue.py to present. "Stop" is phase-dependent
(SPEC:99), so the router takes the workflow phase as input rather than
deciding what stopping means itself. A route decision may carry a
typed proposal, but that proposal is untrusted until policy.py accepts
it (ADR 0011).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.policy import TypedProposal

GLOBAL_INTENTS = (
    "pause", "resume", "repeat", "explain", "correct",
    "back", "status", "cancel", "help",
)

RouteKind = Literal["rules", "answer_to_open_question", "global_intent", "tfidf", "clarify"]


@dataclass
class RouteDecision:
    kind: RouteKind
    intent: str | None = None
    confidence: float | None = None
    choices: tuple[str, ...] = ()
    proposal: TypedProposal | None = None  # untrusted until policy.py accepts it


class RulesRouter:
    """Model-free matching: greetings, yes/no, menu numbers, global intents."""

    def match(self, text: str, dialogue_state) -> RouteDecision | None:
        raise NotImplementedError


class TfidfClassifier:
    """Calibrated TF-IDF hook for whatever the rules miss (SPEC:97)."""

    def predict(self, text: str, *, language: str) -> tuple[str, float]:
        """Return (intent, confidence); confidence gates the clarify path."""
        raise NotImplementedError


class Router:
    def route(self, text: str, dialogue_state, *, workflow_phase: str | None = None,
              language: str = "pt-BR") -> RouteDecision:
        """Rules -> open-question answer -> global intent -> TF-IDF -> clarify."""
        raise NotImplementedError
