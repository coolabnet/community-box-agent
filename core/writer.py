"""Writer client for llama.cpp llama-server on localhost.

Implements SPEC "Knowledge and grounding" (writing a checked
explanation) and "Serving": the model listens on localhost only
(SPEC:121), gets a short fixed system prompt so the KV prefix cache is
reused, and replies with grammar-constrained JSON
``{cited_chunk_ids, sentences[]}``.

Design note: cited ids come first in the grammar so the checker knows
the sources before any sentence arrives; an empty list, or any id not
in the context, releases nothing (SPEC:147). The field-profile budget
is ~2,000 tokens and at most 4 chunks: a chunk that does not fit is
dropped whole, lowest-ranked first, never cut (SPEC:101). This client
only *proposes* sentences -- grounding.py decides what may be spoken,
and nothing here can start an operation (SPEC:89).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WriterRequest:
    question: str
    language: str
    chunks: tuple = ()  # SourceChunks from grounding.retrieve()
    max_tokens: int = 2000
    max_chunks: int = 4


@dataclass
class WriterResponse:
    cited_chunk_ids: tuple[str, ...]
    sentences: tuple[str, ...]


class LlamaCppWriterClient:
    """Stdlib HTTP client for a localhost llama-server (no SDK dependency)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080", *, timeout_seconds: float = 20.0):
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds

    def build_grammar(self, allowed_chunk_ids) -> str:
        """GBNF grammar pinning {cited_chunk_ids, sentences[]} shape."""
        raise NotImplementedError

    def complete(self, request: WriterRequest) -> WriterResponse:
        """One grammar-constrained completion; validity is the checker's job."""
        raise NotImplementedError

    def stop(self) -> None:
        """Abort generation at the first failed sentence (SPEC:147)."""
        raise NotImplementedError
