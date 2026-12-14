"""Grounding: card/fact/template-first answering, writer sentences checked.

Implements SPEC "Knowledge and grounding": physical steps only from
reviewed cards/templates; numbers/compatibility only from facts and
templates; live state only from read-only tools. The writer explains
concepts (J1, J6) only after cards; only checked sentences are spoken.

Design note: sentence *type* decides (SPEC:147) -- a number, compatibility
or operational claim fails whatever is cited, as does a product/model
absent from citations, or anything the rules are unsure about. Failure
falls back to card/template or "no source" plus a person. Nothing here
can reach the executor (SPEC:89).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class SourceChunk:
    chunk_id: str
    text: str
    language: str
    applies_to: dict = field(default_factory=dict)


@dataclass
class SentenceCheck:
    sentence: str
    ok: bool
    reason: str = ""


@dataclass
class Answer:
    kind: str  # "card" | "fact" | "template" | "writer" | "no_source"
    sentences: tuple[str, ...] = ()
    checks: tuple[SentenceCheck, ...] = ()


class SentenceChecker(Protocol):
    """Hook: per-language rules decide releasability, sentence by sentence."""

    def check(self, sentence: str, cited_chunks) -> SentenceCheck:
        raise NotImplementedError


class GroundingService:
    def answer_card(self, question: str, *, language: str) -> Answer | None:
        """Reviewed card match, word for word, no model call (SPEC:140)."""
        raise NotImplementedError

    def answer_fact_or_template(self, question: str, *, language: str) -> Answer | None:
        """Structured facts / live state phrased by templates (SPEC:141)."""
        raise NotImplementedError

    def answer(self, question: str, *, language: str) -> Answer:
        """Cards -> facts/templates -> checked writer -> no-source (in order)."""
        raise NotImplementedError

    def retrieve(self, question: str, *, language: str, applies_to: dict) -> list[SourceChunk]:
        """Hybrid retrieval for explanations only; filtered before ranking."""
        raise NotImplementedError
