import copy
import unittest

from handoff import begin, transition
from intake import ticket


class TestHandoffStateMachine(unittest.TestCase):
    def test_begin_initializes_received_state(self) -> None:
        cleaned = ticket({"id": "TCK-3001", "text": "invoice"})
        session = begin(cleaned)

        self.assertEqual(session["ticket_id"], "TCK-3001")
        self.assertEqual(session["state"], "received")
        self.assertIsNone(session["route"])
        self.assertEqual(session["history"], [])

    def test_classify_then_respond_retains_response_and_history(self) -> None:
        s0 = begin({"id": "TCK-3002", "text": "invoice"})
        s0_snapshot = copy.deepcopy(s0)

        s1 = transition(s0, "classify", "invoice")
        self.assertEqual(s0, s0_snapshot)  # Original state untouched
        self.assertEqual(s1["state"], "routed")
        self.assertEqual(s1["route"], "billing")
        self.assertEqual(
            s1["history"],
            [{"event": "classify", "state": "routed"}],
        )

        s1_snapshot = copy.deepcopy(s1)
        s2 = transition(s1, "respond", "  Check the invoice reference  ")
        self.assertEqual(s1, s1_snapshot)  # Prior state untouched
        self.assertEqual(s2["state"], "answered")
        self.assertEqual(s2["response"], "Check the invoice reference")
        self.assertEqual(
            s2["history"],
            [
                {"event": "classify", "state": "routed"},
                {"event": "respond", "state": "answered"},
            ],
        )

    def test_human_route_blocks_respond_and_allows_escalate(self) -> None:
        s0 = begin({"id": "TCK-3003", "text": "invoice login"})
        s1 = transition(s0, "classify", "invoice login")
        self.assertEqual(s1["route"], "human")

        s1_snapshot = copy.deepcopy(s1)
        with self.assertRaises(ValueError):
            transition(s1, "respond", "Automated reply attempt")
        self.assertEqual(s1, s1_snapshot)  # Failed transition did not mutate s1

        s2 = transition(s1, "escalate")
        self.assertEqual(s2["state"], "escalated")
        self.assertEqual(s2["escalation_reason"], "Human review required")
        self.assertEqual(
            s2["history"],
            [
                {"event": "classify", "state": "routed"},
                {"event": "escalate", "state": "escalated"},
            ],
        )

    def test_escalate_retains_custom_reason(self) -> None:
        s0 = begin({"id": "TCK-3004", "text": "invoice login"})
        s1 = transition(s0, "classify")
        s2 = transition(s1, "escalate", "  Conflicting billing and access signals  ")

        self.assertEqual(s2["state"], "escalated")
        self.assertEqual(
            s2["escalation_reason"],
            "Conflicting billing and access signals",
        )

    def test_respond_before_classify_fails_without_mutation(self) -> None:
        s0 = begin({"id": "TCK-3005", "text": "invoice"})
        s0_snapshot = copy.deepcopy(s0)

        with self.assertRaises(ValueError):
            transition(s0, "respond", "Too early")

        self.assertEqual(s0, s0_snapshot)

    def test_respond_with_empty_text_fails(self) -> None:
        s0 = begin({"id": "TCK-3006", "text": "invoice"})
        s1 = transition(s0, "classify")

        for empty_reply in [None, "", "   ", "\n\t"]:
            with self.assertRaises(ValueError):
                transition(s1, "respond", empty_reply)

    def test_terminal_states_reject_further_events(self) -> None:
        s0 = begin({"id": "TCK-3007", "text": "invoice"})
        s1 = transition(s0, "classify")
        answered = transition(s1, "respond", "Check the invoice reference")

        for event in ("classify", "respond", "escalate"):
            with self.assertRaises(ValueError):
                transition(answered, event, "extra")

        escalated = transition(s1, "escalate", "Needs manual check")
        for event in ("classify", "respond", "escalate"):
            with self.assertRaises(ValueError):
                transition(escalated, event, "extra")


if __name__ == "__main__":
    unittest.main()