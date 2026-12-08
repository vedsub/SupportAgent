import importlib.util
import unittest

from adk_adapter import collect_events, run_adk

HAS_GOOGLE_ADK = importlib.util.find_spec("google.adk") is not None


class TestAdkAdapterFrameworkIndependent(unittest.TestCase):
    def test_collect_events_skips_empty_text_and_copies_state_delta(self) -> None:
        original_delta = {"route": "access"}
        rows = collect_events(
            [
                {"author": "triage", "text": "access", "state_delta": original_delta},
                {"author": "triage", "text": "   ", "state_delta": {"ignored": True}},
                {"author": "specialist", "text": "Reset password"},
            ]
        )

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["agent"], "triage")
        self.assertEqual(rows[0]["state_delta"], {"route": "access"})

        # Mutating original delta must not affect collected row
        original_delta["route"] = "mutated"
        self.assertEqual(rows[0]["state_delta"]["route"], "access")

    def test_collect_events_rejects_missing_author(self) -> None:
        with self.assertRaises(ValueError):
            collect_events([{"author": "   ", "text": "hello"}])

    def test_escalation_short_circuits_before_model_or_sdk(self) -> None:
        result = run_adk({"id": "TCK-4101", "text": "invoice login"})
        self.assertEqual(result["session"]["state"], "escalated")
        self.assertEqual(result["events"], [])
        self.assertEqual(result["model_requests"], [])
        self.assertIsNone(result["tool"])
        self.assertIsNone(result["evidence"])

    def test_permission_error_raised_before_graph_run(self) -> None:
        with self.assertRaises(PermissionError):
            run_adk(
                {"id": "TCK-4102", "text": "login issue"},
                requested_tool="read_invoice",
            )


@unittest.skipUnless(HAS_GOOGLE_ADK, "google-adk is not installed")
class TestAdkWorkflowIntegration(unittest.TestCase):
    def test_adk_workflow_runs_fixture_and_protects_redaction_boundary(self) -> None:
        result = run_adk(
            {
                "id": "TCK-4201",
                "text": "invoice for sam@example.invalid api_key=EXAMPLE_TOKEN",
            }
        )

        self.assertEqual(result["session"]["state"], "answered")
        self.assertEqual(result["state"]["route"], "billing")
        self.assertTrue(result["handoff_prompt"].startswith("Use the route billing"))
        self.assertIn("billing-receipts", result["session"]["response"])
        self.assertEqual(len(result["model_requests"]), 2)
        self.assertGreaterEqual(len(result["events"]), 2)

        # Verify raw secrets never crossed into any model request
        serialized_requests = str(result["model_requests"])
        self.assertNotIn("sam@example.invalid", serialized_requests)
        self.assertNotIn("EXAMPLE_TOKEN", serialized_requests)
        self.assertIn("[email]", serialized_requests)
        self.assertIn("[redacted]", serialized_requests)

    def test_adk_login_ticket_uses_access_recovery_guidance(self) -> None:
        result = run_adk({"id": "TCK-4202", "text": "login failed on my account"})
        self.assertEqual(result["tool"], "read_account")
        self.assertEqual(result["evidence"]["source_id"], "access-recovery")
        self.assertEqual(result["session"]["state"], "answered")
        self.assertIn("access-recovery", result["session"]["response"])


if __name__ == "__main__":
    unittest.main()