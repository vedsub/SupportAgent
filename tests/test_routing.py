import unittest
from intake import ticket
from routing import authorize, route


class TestRoutingAndAuthorization(unittest.TestCase):
    def test_unique_positive_winner_routes_to_specialist(self) -> None:
        self.assertEqual(route("invoice refund"), "billing")
        self.assertEqual(route("password reset for my account"), "access")
        self.assertEqual(route("API latency and 500 error"), "platform")

    def test_ties_escalate_to_human(self) -> None:
        self.assertEqual(route("invoice login"), "human")
        self.assertEqual(route("refund outage"), "human")
        self.assertEqual(route("payment account error"), "human")

    def test_repeated_keyword_does_not_override_tie(self) -> None:
        self.assertEqual(route("invoice invoice invoice invoice login"), "human")

    def test_unknown_topic_escalates_to_human(self) -> None:
        self.assertEqual(route("hello, can someone call me back?"), "human")

    def test_whole_word_matching_prevents_substring_false_positives(self) -> None:
        self.assertEqual(route("repayment schedule inquiry"), "human")
        self.assertEqual(route("payment schedule inquiry"), "billing")

    def test_authorize_allows_only_matching_specialist_capability(self) -> None:
        self.assertTrue(authorize("billing", "read_invoice"))
        self.assertTrue(authorize("access", "read_account"))
        self.assertTrue(authorize("platform", "read_status"))

    def test_authorize_rejects_cross_specialist_tools(self) -> None:
        self.assertFalse(authorize("billing", "read_account"))
        self.assertFalse(authorize("access", "read_status"))
        self.assertFalse(authorize("platform", "read_invoice"))

    def test_authorize_rejects_human_and_unknown_values(self) -> None:
        self.assertFalse(authorize("human", "read_invoice"))
        self.assertFalse(authorize("unknown_team", "read_invoice"))
        self.assertFalse(authorize("billing", "delete_invoice"))
        self.assertFalse(authorize("", ""))

    def test_pipeline_integration_with_stage_1_intake(self) -> None:
        cleaned = ticket(
            {
                "id": "TCK-2001",
                "text": "invoice for sam@example.invalid api_key=EXAMPLE_TOKEN",
            }
        )
        specialist = route(cleaned["text"])
        self.assertEqual(specialist, "billing")
        self.assertTrue(authorize(specialist, "read_invoice"))
        self.assertFalse(authorize(specialist, "read_account"))


if __name__ == "__main__":
    unittest.main()