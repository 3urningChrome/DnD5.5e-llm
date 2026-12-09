"""Online search must be approved and sent with exactly the approved query and provider."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("web_search.available", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_denied_or_missing_approval_never_searches(self):
        for callback in (None, lambda query, provider: None, lambda query, provider: ""):
            with self.subTest(callback=callback), patch("web_search.search_web") as search:
                text, event = core.run_tool(None, "search_web", {"query": "secret"}, callback)
                search.assert_not_called()
                self.assertIn("not approved", text)
                self.assertTrue(event["error"])

    def test_unavailable_search_never_asks_or_sends(self):
        with patch("web_search.available", return_value=False), \
             patch("web_search.search_web") as search:
            approve = unittest.mock.Mock(return_value="approved")
            text, event = core.run_tool(None, "search_web", {"query": "secret"}, approve)
            approve.assert_not_called()
            search.assert_not_called()
            self.assertIn("unavailable", text)
            self.assertTrue(event["error"])

    def test_key_removed_during_approval_never_sends(self):
        with patch("web_search.available", side_effect=[True, False]), \
             patch("urllib.request.urlopen") as request:
            text, event = core.run_tool(None, "search_web", {"query": "rules"},
                                        lambda query, provider: query)
            request.assert_not_called()
            self.assertIn("Tavily API key", text)
            self.assertTrue(event["error"])

    def test_no_web_tool_or_nudge_without_key(self):
        captured = []
        def stream(model, messages, tools, think, options):
            captured.append(tools)
            yield {"message": {"content": "No online source is available."}, "done": True}
        with patch("web_search.available", return_value=False), patch.object(core, "_stream", stream):
            messages = [{"role": "system", "content": "rules"},
                        {"role": "user", "content": "Search online for rules updates."}]
            events = list(core.chat_events("model", None, messages, caps={"tools"}))
        self.assertEqual(captured, [None])
        self.assertFalse(any(event.get("why") == "web_search" for event in events))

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
