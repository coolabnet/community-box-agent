"""Privileged executor: the only component allowed to change anything.

Implements ADR 0013 / 0004 and SPEC "Playbooks and the safety model":
allowlisted YAML playbooks run as durable workflows (core/workflow.py).
The executor is its own system user, alone holds the Docker socket and
device keys, and re-checks approval before every run (SPEC:86).

Risk classes follow recoverability (ADR 0013): R0 read-only; R1 reversible
on the box; R2 disruptive (yes + button, verified identity, auto-revert);
R2-H guided flashing, never retried (failure -> cable recovery); R3 never.

Design note: step intent is saved before its side effect (SPEC:187);
recovery reads real device state, never retries -- retry is a new run
with a new yes (SPEC:188). Backward needs no new yes; forward after
reboot does (SPEC:189).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.policy import OperationRecord

RiskClass = Literal["R0", "R1", "R2", "R2-H", "R3"]
StepPhase = Literal["check", "apply", "verify", "recover", "rollback"]


@dataclass
class StepDefinition:
    """One playbook step; phases are device-adapter actions by name, so a
    playbook file never carries executable code of its own (SPEC:159)."""
    name: str
    check: str
    apply: str
    verify: str
    recover: str
    rollback: str
    safe_to_repeat: bool = False


@dataclass
class StepResult:
    step: str
    phase: StepPhase
    ok: bool
    detail: str = ""


class PrivilegedExecutor:
    def check_approval_again(self, operation: OperationRecord) -> bool:
        """Re-verify single-use approval before acting (ADR 0011:11)."""
        raise NotImplementedError

    def run(self, playbook, operation: OperationRecord, workflow_run_id: str) -> str:
        """Run check/apply/verify per step, journalled via workflow.py."""
        raise NotImplementedError

    def execute_phase(self, step: StepDefinition, phase: StepPhase, ctx) -> StepResult:
        raise NotImplementedError

    def rollback(self, workflow_run_id: str) -> None:
        """Undo finished steps in reverse; needs no new yes (SPEC:189)."""
        raise NotImplementedError

    def recover(self, workflow_run_id: str) -> None:
        """Reconcile against real device state after an interruption."""
        raise NotImplementedError
