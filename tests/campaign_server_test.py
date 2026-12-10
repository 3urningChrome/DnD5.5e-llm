"""HTTP integration for campaign notes and AI note suggestions."""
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
import core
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

    def campaign(self):
        return self.post("/api/campaign/create", {"name": "First"})["id"]

    def chat(self, campaign, message, answer="Understood.", stream=None, **chat):
        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": answer, **chat}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=stream or (lambda *a: iter([{"message": {"content": "null"}}]))):
            with self.request("/api/chat", {"model": "model", "message": message, "campaign_id": campaign}) as response:
                return response.read().decode()

    def test_category_and_human_notes_round_trip(self):
        campaign = self.campaign()
        self.post("/api/campaign/category", {"campaign_id": campaign, "category": "people", "content": "Mira: innkeeper"})
        self.post("/api/campaign/category/add", {"campaign_id": campaign, "category": "people", "text": "Tor: smith"})
        note = self.post("/api/campaign/human", {"campaign_id": campaign, "title": "Ideas", "body": "Dragon?"})
        self.post("/api/campaign/human", {"campaign_id": campaign, "note_id": note["id"], "title": "Ideas", "body": "Lich"})
        with self.request(f"/api/campaign/notes?campaign_id={campaign}") as response:
            notes = json.load(response)
        self.assertEqual(notes["categories"]["people"], "Mira: innkeeper\nTor: smith")
        self.assertEqual(notes["human"][0]["body"], "Lich")
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post("/api/campaign/category/add", {"campaign_id": campaign, "category": "bogus", "text": "x"})
        self.assertEqual(error.exception.code, 400)

    def test_context_includes_notes_and_suggestion_is_not_saved(self):
        campaign = self.campaign()
        self.post("/api/campaign/category", {"campaign_id": campaign, "category": "places", "content": "Brindle: a port"})
        self.post("/api/campaign/human", {"campaign_id": campaign, "title": "Secret", "body": "The duke lies"})
        self.assertIn("Brindle: a port", server.campaign_context(campaign))
        self.assertIn("The duke lies", server.campaign_context(campaign))
        prompts = []

        def fake_stream(model, messages, tools, think, options):
            prompts.append(messages[0]["content"])
            yield {"message": {"content": '{"category": "people", "text": "Mira runs the Blue Dragon inn."}'}}

        out = self.chat(campaign, "Mira is the innkeeper, she runs the Blue Dragon", stream=fake_stream)
        self.assertIn("campaign_note_suggestion", out)
        self.assertIn("Mira runs the Blue Dragon inn.", out)
        self.assertIn("Brindle: a port", prompts[0])
        with server.campaign_store() as store:
            self.assertEqual(store.get_notes(campaign)["categories"]["people"], "")

    def test_organic_null_is_silent_and_explicit_null_reports(self):
        campaign = self.campaign()
        self.assertNotIn("campaign_note", self.chat(campaign, "How does grappling work?"))
        self.assertIn("campaign_note_unchanged", self.chat(campaign, "Don't save this to campaign notes"))

    def test_invalid_or_failed_suggestion(self):
        campaign = self.campaign()
        for reply in ("not JSON", '{"category": "bogus", "text": "x"}'):
            stream = lambda *a, reply=reply: iter([{"message": {"content": reply}}])
            self.assertIn("campaign_note_failed", self.chat(campaign, "Save this to the campaign notes", stream=stream))

    def test_incomplete_response_is_retried(self):
        campaign = self.campaign()
        calls = []

        def fake_stream(model, messages, tools, think, options):
            calls.append(options["num_predict"])
            if len(calls) == 1:
                yield {"message": {"content": '{"category": "items", "text": "Unterminated'}}
            else:
                yield {"message": {"content": '{"category": "items", "text": "Sword of Dawn found."}'}}

        out = self.chat(campaign, "Save the sword to campaign notes", stream=fake_stream)
        self.assertIn("Sword of Dawn found.", out)
        self.assertEqual(calls, [2048, 4096])

    def test_repeated_cutoff_raises(self):
        with patch.object(core, "_stream", side_effect=lambda *args: iter([
                {"message": {"content": '{"category": "items", "text": "Partial"}'}, "done_reason": "length"}])):
            with self.assertRaisesRegex(ValueError, "response was cut off"):
                list(core.campaign_note_check("model", "Save", "", None, set(), categories=["items"]))

    def test_unfinished_answer_makes_no_suggestion(self):
        campaign = self.campaign()
        with patch.object(core, "_stream") as stream:
            self.assertIn("campaign_note_incomplete", self.chat(campaign, "Remember the wizard", answer="", cut_off=True))
            stream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
