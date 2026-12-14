"""Workflow state-machine tests: the table in core/workflow.py is the only
implemented behaviour in the M1 skeleton (ADR 0012, SPEC:182-220).

The clock is injected (a fake callable, same shape as contract tests), so
timestamps are asserted, never slept on. Illegal transitions must raise
WorkflowError and change nothing.
Run: python3 -m unittest tests.test_workflow_states -v
"""

import os
import tempfile
import unittest

from core.workflow import (
    TERMINAL_STATES,
    TRANSITION_TABLE,
    WorkflowEngine,
    WorkflowError,
    WorkflowEvent as E,
    WorkflowState as S,
    allowed_transitions,
    can_transition,
    next_state,
)


class FakeClock:
    def __init__(self, start=1_700_000_000):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class TransitionTableTests(unittest.TestCase):
    def test_required_states_exist(self):
        for name in ("PREPARED", "CONFIRMED", "APPLYING", "VERIFYING", "COMPLETED",
                     "FAILED", "OUTCOME_UNKNOWN", "RECOVERING", "ROLLING_BACK",
                     "HUMAN_REQUIRED", "CANCELLED", "ROLLED_BACK"):
            self.assertEqual(S(name).value, name)

    def test_every_rule_is_legal_and_deterministic(self):
        for rule in TRANSITION_TABLE:
            with self.subTest(rule=rule):
                self.assertTrue(can_transition(rule.from_state, rule.event, rule.to_state))
                self.assertIs(next_state(rule.from_state, rule.event), rule.to_state)

    def test_no_duplicate_from_event_keys(self):
        keys = [(r.from_state, r.event) for r in TRANSITION_TABLE]
        self.assertEqual(len(keys), len(set(keys)))

    def test_every_rule_declares_what_is_saved_first(self):
        # SPEC:195 table column "Saved first" -- blank only where the spec
        # itself says "Nothing new" for an interruption path.
        for rule in TRANSITION_TABLE:
            if rule.event is E.INTERRUPTED:
                continue
            self.assertTrue(rule.saved_first, rule)

    def test_terminal_states_have_no_outgoing_transitions(self):
        for state in TERMINAL_STATES:
            self.assertEqual(allowed_transitions(state), (), state)

    def test_happy_path_pure(self):
        state = S.PREPARED
        for event, want in ((E.APPROVED, S.CONFIRMED), (E.STEP_STARTED, S.APPLYING),
                            (E.STEP_RETURNED, S.VERIFYING), (E.VERIFIED_LAST_STEP, S.COMPLETED)):
            state = next_state(state, event)
            self.assertIs(state, want)


ILLEGAL = [
    (S.PREPARED, E.VERIFIED_LAST_STEP, S.COMPLETED),      # never approved
    (S.PREPARED, E.STEP_RETURNED, S.VERIFYING),           # no step started
    (S.CONFIRMED, E.STEP_RETURNED, S.VERIFYING),          # step not applied
    (S.CONFIRMED, E.APPROVED, S.CONFIRMED),               # approval is single-use/shape
    (S.APPLYING, E.APPROVED, S.CONFIRMED),                # no going back to confirmed
    (S.APPLYING, E.VERIFIED_LAST_STEP, S.COMPLETED),      # must verify first
    (S.APPLYING, E.STEP_STARTED, S.APPLYING),             # no self-loop apply
    (S.VERIFYING, E.STEP_STARTED, S.APPLYING),            # retry is its own event
    (S.VERIFYING, E.FLASH_FOUND_DONE, S.VERIFYING),       # that is a RECOVERING event
    (S.OUTCOME_UNKNOWN, E.STEP_STARTED, S.APPLYING),      # recovery never retries forward
    (S.OUTCOME_UNKNOWN, "verifying", S.VERIFYING),        # not a real event at all
    (S.RECOVERING, E.APPROVED, S.CONFIRMED),              # recovery needs no/new approval shapes
    (S.RECOVERING, E.VERIFIED_LAST_STEP, S.COMPLETED),    # must go through VERIFYING
    (S.ROLLING_BACK, E.STEP_STARTED, S.APPLYING),         # rollback never goes forward
    (S.ROLLING_BACK, E.VERIFIED_MORE_STEPS, S.APPLYING),  # interrupted undo != step done
    (S.HUMAN_REQUIRED, E.APPROVED, S.CONFIRMED),          # human path: recover or admin-close
    (S.HUMAN_REQUIRED, E.STEP_STARTED, S.APPLYING),
    (S.COMPLETED, E.APPROVED, S.CONFIRMED),               # terminal
    (S.CANCELLED, E.APPROVED, S.CONFIRMED),               # terminal
    (S.ROLLED_BACK, E.RECOVERY_STARTED, S.RECOVERING),    # terminal
    (S.FAILED, E.HUMAN_STEPS_DONE, S.RECOVERING),         # terminal
]


class IllegalTransitionTests(unittest.TestCase):
    def test_illegal_pairs_rejected(self):
        ruled = {(r.from_state, r.event) for r in TRANSITION_TABLE}
        for src, event, dst in ILLEGAL:
            with self.subTest(src=src, event=event, dst=dst):
                self.assertFalse(can_transition(src, event, dst))
                if (src, event) not in ruled:
                    with self.assertRaises(WorkflowError):
                        next_state(src, event)

    def test_unknown_names_are_not_legal(self):
        self.assertFalse(can_transition("NOPE", E.APPROVED))
        self.assertFalse(can_transition(S.PREPARED, "explode"))
        with self.assertRaises(WorkflowError):
            next_state(S.PREPARED, "explode")

    def test_unknown_target_name_returns_false_without_raising(self):
        # The docstring promises False, never WorkflowError, for unknown
        # names -- including the target: a legal pair with a bogus target
        # is a wrong move, not an exception.
        self.assertFalse(can_transition(S.PREPARED, E.APPROVED, "BOGUS"))
        self.assertFalse(can_transition("BOGUS", E.APPROVED, "CONFIRMED"))
        self.assertTrue(can_transition(S.PREPARED, E.APPROVED, "CONFIRMED"))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.engine = WorkflowEngine(":memory:", clock=self.clock)
        self.run = self.engine.create_run("run-1", playbook_id="svc.install",
                                          risk_class="R1")

    def tearDown(self):
        self.engine.close()

    def drive(self, *events):
        run = self.run
        for event in events:
            run = self.engine.transition(run.run_id, event)
        return run

    def test_create_defaults_prepared_with_fake_clock_time(self):
        self.assertIs(self.run.state, S.PREPARED)
        self.assertEqual(self.run.created_at, 1_700_000_000)
        self.assertEqual(self.run.version, 0)

    def test_duplicate_run_rejected(self):
        with self.assertRaises(WorkflowError):
            self.engine.create_run("run-1")

    def test_happy_path_and_journal(self):
        self.clock.advance(10)
        run = self.drive(E.APPROVED, E.STEP_STARTED)
        self.clock.advance(5)
        run = self.drive(E.STEP_RETURNED, E.VERIFIED_LAST_STEP)
        self.assertIs(run.state, S.COMPLETED)
        self.assertEqual(run.version, 4)
        events = self.engine.events("run-1")
        self.assertEqual([e["to_state"] for e in events],
                         ["CONFIRMED", "APPLYING", "VERIFYING", "COMPLETED"])
        self.assertEqual([e["ts"] for e in events],
                         [1_700_000_010, 1_700_000_010, 1_700_000_015, 1_700_000_015])
        self.assertEqual([e["seq"] for e in events], sorted(e["seq"] for e in events))

    def test_illegal_engine_transition_changes_nothing(self):
        before = self.engine.events("run-1")
        with self.assertRaises(WorkflowError):
            self.engine.transition("run-1", E.VERIFIED_LAST_STEP)  # PREPARED cannot verify
        with self.assertRaises(WorkflowError):
            self.engine.transition("run-1", E.APPROVED, to_state=S.COMPLETED)
        self.assertIs(self.engine.get_run("run-1").state, S.PREPARED)
        self.assertEqual(self.engine.events("run-1"), before)

    def test_unknown_run_rejected(self):
        with self.assertRaises(WorkflowError):
            self.engine.transition("nope", E.APPROVED)
        with self.assertRaises(WorkflowError):
            self.engine.get_run("nope")

    def test_string_state_and_event_accepted(self):
        run = self.engine.transition("run-1", "approved", to_state="CONFIRMED")
        self.assertIs(run.state, S.CONFIRMED)

    def test_cancel_and_resumed_paths(self):
        run = self.drive(E.DECLINED_NO_STEPS_DONE)
        self.assertIs(run.state, S.CANCELLED)
        self.engine.create_run("run-2", resumed=True)
        run = self.engine.transition("run-2", E.PAUSED_RESUMED)
        self.assertIs(run.state, S.PREPARED)          # paused, lock kept
        run = self.engine.transition("run-2", E.DECLINED_RESUMED)
        self.assertIs(run.state, S.ROLLING_BACK)      # undo finished steps, no yes needed

    def test_interruption_and_recovery_rollback_path(self):
        self.drive(E.APPROVED, E.STEP_STARTED)
        run = self.drive(E.INTERRUPTED)
        self.assertIs(run.state, S.OUTCOME_UNKNOWN)
        run = self.engine.transition("run-1", E.RECOVERY_STARTED, recovery_attempts=1)
        self.assertIs(run.state, S.RECOVERING)
        self.assertEqual(run.recovery_attempts, 1)
        run = self.drive(E.STEP_NOT_DONE, E.UNDO_COMPLETED_VERIFIED)
        self.assertIs(run.state, S.ROLLED_BACK)
        with self.assertRaises(WorkflowError):        # terminal
            self.engine.transition("run-1", E.RECOVERY_STARTED)

    def test_human_required_paths(self):
        self.drive(E.APPROVED, E.STEP_STARTED, E.INTERRUPTED, E.RECOVERY_STARTED,
                   E.CANNOT_TELL_STILL_UNKNOWN)
        self.assertIs(self.engine.get_run("run-1").state, S.HUMAN_REQUIRED)
        run = self.drive(E.ADMIN_CLOSED)
        self.assertIs(run.state, S.FAILED)
        self.engine.create_run("run-2", initial_state=S.HUMAN_REQUIRED)
        run = self.engine.transition("run-2", E.HUMAN_STEPS_DONE)
        self.assertIs(run.state, S.RECOVERING)

    def test_recovery_attempts_exhausted_goes_human(self):
        self.drive(E.APPROVED, E.STEP_STARTED, E.INTERRUPTED)
        run = self.drive(E.RECOVERY_ATTEMPTS_EXHAUSTED)
        self.assertIs(run.state, S.HUMAN_REQUIRED)

    def test_interrupted_recovery_increments_attempts(self):
        # SPEC:213: the interrupted attempt counts toward the limit of 3;
        # an interruption while APPLYING (before any recovery) does not.
        self.drive(E.APPROVED, E.STEP_STARTED, E.INTERRUPTED)
        self.assertEqual(self.engine.get_run("run-1").recovery_attempts, 0)
        run = self.drive(E.RECOVERY_STARTED)            # attempt begins: still 0
        self.assertEqual(run.recovery_attempts, 0)
        run = self.drive(E.INTERRUPTED)                 # RECOVERING --interrupted-->
        self.assertIs(run.state, S.OUTCOME_UNKNOWN)
        self.assertEqual(run.recovery_attempts, 1)

    def test_interrupted_rollback_increments_attempts(self):
        self.drive(E.APPROVED, E.STEP_STARTED, E.STEP_RETURNED, E.VERIFY_FAILED)
        self.assertIs(self.engine.get_run("run-1").state, S.ROLLING_BACK)
        run = self.drive(E.INTERRUPTED)                 # ROLLING_BACK counts too
        self.assertIs(run.state, S.OUTCOME_UNKNOWN)
        self.assertEqual(run.recovery_attempts, 1)

    def test_recovery_started_illegal_at_three_attempts(self):
        self.drive(E.APPROVED, E.STEP_STARTED, E.INTERRUPTED)
        for _ in range(3):                              # 3 interrupted recoveries
            self.drive(E.RECOVERY_STARTED, E.INTERRUPTED)
        self.assertEqual(self.engine.get_run("run-1").recovery_attempts, 3)
        with self.assertRaises(WorkflowError):
            self.engine.transition("run-1", E.RECOVERY_STARTED)
        run = self.drive(E.RECOVERY_ATTEMPTS_EXHAUSTED)  # the legal move
        self.assertIs(run.state, S.HUMAN_REQUIRED)

    def test_journal_boot_generation_defaults_to_zero(self):
        self.drive(E.APPROVED)
        self.assertEqual([e["boot_generation"] for e in self.engine.events("run-1")],
                         [0])

    def test_journal_boot_generation_from_injected_provider(self):
        engine = WorkflowEngine(":memory:", clock=self.clock,
                                boot_id_provider=lambda: 7)
        try:
            engine.create_run("r")
            engine.transition("r", E.APPROVED)
            engine.transition("r", E.STEP_STARTED)
            self.assertEqual([e["boot_generation"] for e in engine.events("r")],
                             [7, 7])
        finally:
            engine.close()
        engine = WorkflowEngine(":memory:", clock=self.clock, boot_id_provider=4)
        try:
            engine.create_run("r")
            engine.transition("r", E.APPROVED)
            self.assertEqual([e["boot_generation"] for e in engine.events("r")],
                             [4])                        # plain value, clock-style
        finally:
            engine.close()

    def test_persistence_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "wf.sqlite3")
            first = WorkflowEngine(path, clock=self.clock)
            first.create_run("r", playbook_id="mesh.health")
            first.transition("r", E.APPROVED)
            first.close()
            second = WorkflowEngine(path, clock=self.clock)
            try:
                self.assertIs(second.get_run("r").state, S.CONFIRMED)
                self.assertEqual(len(second.events("r")), 1)
            finally:
                second.close()


if __name__ == "__main__":
    unittest.main()
