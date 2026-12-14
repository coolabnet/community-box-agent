"""Community Box Agent core package (M1 skeleton).

Authority chain (ADR 0011 / SPEC "Architecture"): interaction adapters ->
dialogue/router -> typed proposal -> policy -> privileged executor ->
device adapters, with the durable workflow beside the executor. Models
propose; policy authorizes; the executor checks again.

M1 fills these modules in. Only ``core.workflow``'s transition table is
implemented so far (it is data); the other public interfaces raise
``NotImplementedError``. ``core.turn_intake`` is the existing reference
intake and defines the SQLite persistence style reused here: explicit
transactions (``BEGIN IMMEDIATE`` on an autocommit connection), a lock,
and a caller-injected clock.
"""

__all__ = [
    "dialogue",
    "executor",
    "grounding",
    "policy",
    "router",
    "workflow",
    "writer",
]
