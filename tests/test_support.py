import json
import tempfile
import unittest
from pathlib import Path

from support import export_support, prepare_support, support_ticket


class TestSupportComposition(unittest.TestCase):
    def test_login_ticket_selects_access_and_read_account(self) -> None:
        prepared = prepare_support(
            {"id": "TCK-4001", "text": "Cannot login to my account"}
        )
        self.assertEqual(prepared["session"]["route"], "access")
        self.assertEqual(prepared["tool"], "read_account")
        self.assertEqual(prepared["evidence"]["source_id"], "access-recovery")

    def test_disallowed_explicit_tool_raises_permission_error(self) -> None:
        with self.assertRaises(PermissionError):
            prepare_support(
                {"id": "TCK-4002", "text": "Cannot login to my account"},
                requested_tool="read_invoice",
            )

    def test_ambiguous_ticket_escalates_with_null_tool_and_evidence(self) -> None:
        prepared = prepare_support(
            {"id": "TCK-4003", "text": "invoice login problem"}
        )
        self.assertEqual(prepared["session"]["state"], "escalated")
        self.assertIsNone(prepared["tool"])
        self.assertIsNone(prepared["evidence"])

    def test_support_ticket_baseline_stores_guidance_and_exports_escaped_html(self) -> None:
        result = support_ticket(
            {
                "id": "TCK-4004",
                "text": "invoice <script>alert(1)</script> for sam@example.invalid api_key=EXAMPLE_TOKEN",
            }
        )
        self.assertEqual(result["method"], "deterministic-baseline")
        self.assertEqual(result["session"]["state"], "answered")
        self.assertEqual(result["session"]["response"], result["evidence"]["text"])

        with tempfile.TemporaryDirectory() as tmpdir:
            paths = export_support(result, tmpdir)
            json_content = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
            html_content = Path(paths["html"]).read_text(encoding="utf-8")

            self.assertEqual(json_content["ticket"]["id"], "TCK-4004")
            self.assertNotIn("sam@example.invalid", html_content)
            self.assertNotIn("EXAMPLE_TOKEN", html_content)
            self.assertNotIn("<script>alert(1)</script>", html_content)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_content)


if __name__ == "__main__":
    unittest.main()