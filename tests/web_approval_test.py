"""Online search must be approved and sent with exactly the approved query and provider."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core


class ApprovalTests(unittest.TestCase):
    def test_denied_or_missing_approval_never_searches(self):
        for callback in (None, lambda query, provider: None, lambda query, provider: ""):
            with self.subTest(callback=callback), patch("web_search.search_web") as search:
                text, event = core.run_tool(None, "search_web", {"query": "secret"}, callback)
                search.assert_not_called()
                self.assertIn("not approved", text)
                self.assertTrue(event["error"])

    def test_edited_query_and_provider_are_the_only_values_sent(self):
        with patch("web_search.provider_name", return_value="tavily"), \
             patch("web_search.search_web", return_value=[]) as search:
            def approve(query, provider):
                self.assertEqual((query, provider), ("original secret", "tavily"))
                return "  edited query  "
            _, event = core.run_tool(None, "search_web", {"query": "original secret"}, approve)
            search.assert_called_once_with("edited query", provider="tavily")
            self.assertEqual(event["query"], "edited query")


if __name__ == "__main__":
    unittest.main()
