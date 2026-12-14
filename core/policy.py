"""Policy and approval service: the authority chain's gate.

Implements ADR 0011 and SPEC "Playbooks and the safety model": an
untrusted typed proposal goes in; validated inputs plus an authorization
decision come out. Policy writes the immutable operation record (actor,
channel, playbook/version, target, validated inputs, risk, state version)
and collects the single-use approval bound to it (SPEC:161-166).

Design note: a model proposal is untrusted even with a real playbook id
and plausible inputs (SPEC:89). Approvals expire by boot id + monotonic
counter, die at reboot; R2/R2-H also need the box button within 60s.
One challenge is open box-wide (SPEC:168); consumption stays with
turn_intake's single-transaction challenge store (SPEC:174).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RiskClass = Literal["R0", "R1", "R2", "R2-H", "R3"]
BUTTON_REQUIRED: tuple[RiskClass, ...] = ("R2", "R2-H")  # SPEC:166, ADR 0013


@dataclass
class TypedProposal:
    """Untrusted: may come from a model, a gateway, or the user verbatim."""
    playbook_id: str
    playbook_version: str
    inputs: dict
    target_id: str | None
    risk_class: RiskClass
    actor: str
    channel: str
    source: Literal["model", "user", "gateway"] = "model"
    state_version: int | None = None


@dataclass
class OperationRecord:
    """Immutable once written; the read-back describes exactly this."""
    operation_id: str
    playbook_id: str
    playbook_version: str
    validated_inputs: dict
    target_id: str | None
    risk_class: RiskClass
    actor: str
    channel: str
    state_version: int | None


@dataclass
class AuthorizationDecision:
    authorized: bool
    operation: OperationRecord | None = None
    reasons: tuple[str, ...] = ()


class PolicyService:
    def validate_inputs(self, proposal: TypedProposal, playbook) -> dict:
        """Check typed inputs and allowed values against the playbook."""
        raise NotImplementedError

    def authorize(self, proposal: TypedProposal, *, actor_role: str,
                  state_version: int | None = None) -> AuthorizationDecision:
        """Role + risk class + inputs + target -> decision (ADR 0011)."""
        raise NotImplementedError

    def open_challenge(self, operation: OperationRecord) -> str:
        """Open the box-wide challenge for this record; one at a time."""
        raise NotImplementedError

    def consume_approval(self, operation_id: str, *, actor: str, channel: str,
                         button_pressed: bool = False) -> bool:
        """Single-use consumption; replay finds it used (SPEC:174)."""
        raise NotImplementedError
