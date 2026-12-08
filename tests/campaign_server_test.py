"""HTTP integration for local campaign isolation and per-query approval."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import server


class CampaignServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = patch.multiple(server, APP_DIR=self.tmp.name,
                                       CAMPAIGN_DB=os.path.join(self.tmp.name, "campaigns.sqlite"))
        self.settings.start()
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        server.PORT = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{server.PORT}"

    def tearDown(self):
        self.httpd.shutdown()
        self.thread.join()
        self.httpd.server_close()
        self.settings.stop()
        self.tmp.cleanup()

    def request(self, path, body=None):
        headers = {"X-Token": server.TOKEN, "Content-Type": "application/json"}
        request = urllib.request.Request(self.base + path, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
        return urllib.request.urlopen(request, timeout=5)

    def post(self, path, body):
        with self.request(path, body) as response:
            return json.load(response)

    def test_scoped_context_and_role_switch_clear_history(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        second = self.post("/api/campaign/create", {"name": "Second", "role": "dm"})["id"]
        for cid, title, visibility in ((campaign, "Known inn", "player"),
                                       (campaign, "Secret dragon", "dm"),
                                       (second, "Other campaign", "player")):
            self.post("/api/campaign/record", {"campaign_id": cid, "role": "dm", "kind": "entity",
                                               "title": title, "data": {"notes": title},
                                               "visibility": visibility})
        prompts = []

        def fake_chat(model, lib, messages, **kwargs):
            prompts.append(json.dumps(messages))
            yield {"type": "done", "answer": "Done"}

        with patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            for role in ("dm", "player"):
                with self.request("/api/chat", {"model": "model", "message": "Tell me about the inn",
                                                "conversation": "test-scope", "campaign_id": campaign,
                                                "role": role}) as response:
                    response.read()
        self.assertIn("Secret dragon", prompts[0])
        self.assertIn("Known inn", prompts[1])
        self.assertNotIn("Secret dragon", prompts[1])
        self.assertNotIn("Other campaign", prompts[1])
        with self.request("/api/campaign/export?" + urllib.parse.urlencode(
                {"campaign_id": campaign, "role": "player"})) as response:
            self.assertNotIn("Secret dragon", response.read().decode())

    def test_streamed_approval_uses_edited_query_and_cancellation(self):
        decisions = []

        def fake_chat(model, lib, messages, approve_web=None, **kwargs):
            decisions.append(approve_web("proposed query", "tavily"))
            yield {"type": "done", "answer": "Done"}

        with patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            for approved in (True, False):
                with self.request("/api/chat", {"model": "model", "message": "search",
                                                "conversation": "test-approval"}) as response:
                    event = json.loads(response.readline().decode().removeprefix("data: "))
                    self.assertEqual((event["type"], event["query"], event["provider"]),
                                     ("web_approval", "proposed query", "tavily"))
                    self.post("/api/web-search/approve", {"id": event["id"], "approved": approved,
                                                          "query": "edited query"})
                    response.read()
        self.assertEqual(decisions, ["edited query", None])

    def test_player_journal_proposal_review_and_export(self):
        campaign = self.post("/api/campaign/create", {"name": "Journey", "role": "dm"})["id"]
        scope = {"campaign_id": campaign, "role": "player"}
        proposal = self.post("/api/campaign/proposal", {**scope, "operation": "create", "kind": "session",
                            "title": "Session one", "visibility": "player", "data": {"notes": "Met the wizard"}})
        with self.request("/api/campaign/records?" + urllib.parse.urlencode(scope)) as response:
            self.assertEqual(json.load(response), [])
        with self.request("/api/campaign/proposals?" + urllib.parse.urlencode(scope)) as response:
            self.assertEqual(json.load(response)[0]["id"], proposal["id"])
        self.post("/api/campaign/proposal/review", {**scope, "proposal_id": proposal["id"], "decision": "approve"})
        with self.request("/api/campaign/export?" + urllib.parse.urlencode(scope)) as response:
            backup = json.load(response)
        self.assertEqual(backup["records"][0]["content"]["data"]["notes"], "Met the wizard")
        self.post("/api/campaign/proposal/undo", {**scope, "proposal_id": proposal["id"]})
        with self.request("/api/campaign/records?" + urllib.parse.urlencode(scope)) as response:
            self.assertEqual(json.load(response), [])


if __name__ == "__main__":
    unittest.main()
