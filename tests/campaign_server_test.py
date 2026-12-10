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

    def test_tidy_preview_and_apply_keeps_views_separate(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        records = []
        for title, visibility in (("Public one", "player"), ("Public two", "player"),
                                  ("Secret one", "dm"), ("Secret two", "dm")):
            records.append(self.post("/api/campaign/record", {
                "campaign_id": campaign, "role": "dm", "kind": "session", "title": title,
                "data": {"notes": title}, "visibility": visibility,
            }))
        prompts = []
        def fake_stream(model, messages, tools, think, options):
            prompt = messages[0]["content"]
            prompts.append(prompt)
            sources = json.loads(prompt.split("\nRecords: ", 1)[1])
            yield {"message": {"content": json.dumps([{"ids": [s["id"] for s in sources],
                                                       "title": "Combined", "notes": "Merged facts"}])}}
        with patch.object(server, "model_caps", return_value=set()), patch.object(core, "_stream", side_effect=fake_stream):
            result = self.post("/api/campaign/tidy/preview", {"campaign_id": campaign, "role": "player",
                                                              "model": "model"})
        self.assertEqual(len(result["suggestions"]), 1)
        self.assertNotIn("Secret", prompts[0])
        with self.request("/api/campaign/records?" + urllib.parse.urlencode(
                {"campaign_id": campaign, "role": "dm"})) as response:
            self.assertEqual(len(json.load(response)), 4)
        self.post("/api/campaign/tidy/apply", {"campaign_id": campaign, "role": "player",
                                               "groups": result["suggestions"]})
        with self.request("/api/campaign/records?" + urllib.parse.urlencode(
                {"campaign_id": campaign, "role": "dm"})) as response:
            after = json.load(response)
        self.assertEqual(len(after), 3)
        self.assertEqual(sum(r["visibility"] == "dm" for r in after), 2)

    def test_tidy_rejects_invalid_model_output(self):
        record = {"id": "a", "revision": 1, "kind": "session", "visibility": "player",
                  "title": "A", "data": {"notes": "a"}}
        other = {**record, "id": "b"}
        invalid = [{"ids": ["1", "missing"], "title": "A", "notes": "x"}]
        response = {"message": {"content": json.dumps(invalid)}}
        with patch.object(core, "_stream", side_effect=[iter([response]), iter([response])]):
            with self.assertRaises(ValueError):
                core.campaign_tidy("model", [record, other], set())

    def test_tidy_retries_invalid_model_output(self):
        record = {"id": "a", "revision": 1, "kind": "session", "visibility": "player",
                  "title": "A", "data": {"notes": "a"}}
        other = {**record, "id": "b"}
        replies = [
            [{"ids": [1, 2], "title": "Combined", "notes": "Merged facts"}],
            [{"ids": ["1", "2"], "title": "Combined", "notes": "Merged facts"}],
        ]
        prompts = []

        def fake_stream(model, messages, tools, think, options):
            prompts.append(messages[0]["content"])
            yield {"message": {"content": json.dumps(replies[len(prompts) - 1])}}

        with patch.object(core, "_stream", side_effect=fake_stream):
            suggestions = core.campaign_tidy("model", [record, other], set())

        self.assertEqual(len(suggestions), 1)
        self.assertEqual([source["id"] for source in suggestions[0]["sources"]], ["a", "b"])
        self.assertEqual(len(prompts), 2)
        self.assertIn("previous response was incomplete or invalid", prompts[1])

    def test_tidy_batches_do_not_mix_visibility_type_or_origin(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        with server.campaign_store() as store:
            for visibility, kind, origin in (("dm", "session", None), ("player", "session", None),
                                             ("dm", "entity", None), ("dm", "session", "AI answer")):
                for index in range(2):
                    data = {"notes": f"Note {index}"}
                    if origin:
                        data["origin"] = origin
                    store.create_record(campaign, kind, f"Note {index}", data, visibility, role="dm")
            store.create_record(campaign, "session", "Structured", {"events": ["event"]}, "dm", role="dm")
        batches = []
        def fake_tidy(model, records, caps):
            batches.append(records)
            return []
        with patch.object(server, "model_caps", return_value=set()), patch.object(server, "campaign_tidy", fake_tidy):
            result = server.campaign_tidy_preview(campaign, "dm", "model")
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(len(batches), 4)
        for batch in batches:
            self.assertEqual(len({(r["kind"], r["visibility"], r["data"].get("origin")) for r in batch}), 1)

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

    def test_campaign_chat_uses_all_library_sources_but_not_files_or_memory(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        class MainLibrary:
            def labels(self):
                return ["Official SRD", "Unofficial community monsters"]

            def search(self, query):
                return [{"id": 1, "source": "Official SRD"}, {"id": 2, "source": "Unofficial community monsters"}]

            def read(self, passage_id):
                return self.search("")[passage_id - 1]

        main = MainLibrary()
        combined = type("Combined", (), {"main": main, "mine": object()})()
        calls = []

        def fake_chat(model, lib, messages, **kwargs):
            calls.append((lib, kwargs["memory"], messages[0]["content"],
                          [lib.read(hit["id"])["source"] for hit in lib.search("monster")]))
            yield {"type": "done", "answer": "Done"}

        with patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "library", return_value=combined), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            for role in ("dm", "player"):
                with self.request("/api/chat", {"model": "model", "message": "A rules question",
                                                "campaign_id": campaign, "role": role}) as response:
                    response.read()
        for lib, memory, prompt, sources in calls:
            self.assertIs(lib, main)
            self.assertIsNone(memory)
            self.assertIn("Official SRD", prompt)
            self.assertIn("Unofficial community monsters", prompt)
            self.assertNotIn("Your files", prompt)
            self.assertEqual(sources, ["Official SRD", "Unofficial community monsters"])
        self.assertEqual(len(calls), 2)

    def test_campaign_chat_without_srd_still_uses_library(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        main = type("CommunityLibrary", (), {"labels": lambda self: ["Community monsters"]})()
        combined = type("Combined", (), {"main": main, "mine": None})()
        calls = []

        def fake_chat(model, lib, messages, **kwargs):
            calls.append((lib, messages[0]["content"]))
            yield {"type": "done", "answer": "Done"}

        with patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "library", return_value=combined), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            with self.request("/api/chat", {"model": "model", "message": "A rules question",
                                            "campaign_id": campaign, "role": "player"}) as response:
                response.read()
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0][0], main)
        self.assertIn("Community monsters", calls[0][1])

    def test_campaign_chat_with_only_personal_files_has_no_library(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        combined = type("Combined", (), {"main": None, "mine": object()})()
        calls = []

        def fake_chat(model, lib, messages, **kwargs):
            calls.append((lib, kwargs["memory"], messages[0]["content"]))
            yield {"type": "done", "answer": "Done"}

        with patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "library", return_value=combined), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            with self.request("/api/chat", {"model": "model", "message": "A rules question",
                                            "campaign_id": campaign, "role": "player"}) as response:
                response.read()
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0][0])
        self.assertIsNone(calls[0][1])
        self.assertNotIn("Your files", calls[0][2])

    def test_prompt_refresh_does_not_replace_campaign_context_with_global_prompt(self):
        chats = {
            "campaign": {"model": "model", "scope": ("campaign-id", "player"),
                         "messages": [{"role": "system", "content": "campaign context"}]},
            "global": {"model": "model", "scope": (None, None),
                       "messages": [{"role": "system", "content": "old global prompt"}]},
        }
        with patch.object(server, "conversations", chats), \
             patch.object(server, "model_caps", return_value={"tools"}), \
             patch.object(server, "prompt_for", return_value="new global prompt"):
            server.refresh_prompts()
        self.assertEqual(chats["campaign"]["messages"][0]["content"], "campaign context")
        self.assertEqual(chats["global"]["messages"][0]["content"], "new global prompt")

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

    def test_requested_notes_are_saved_in_selected_campaign_and_view(self):
        first = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        second = self.post("/api/campaign/create", {"name": "Second", "role": "dm"})["id"]
        prompts = []

        def fake_chat(model, lib, messages, **kwargs):
            answer = "The wizard lives in a tower." if messages[-1]["content"].startswith("Tell") else "Understood."
            yield {"type": "done", "answer": answer}

        def fake_stream(model, messages, tools, think, options):
            prompt = messages[0]["content"]
            if core.ORGANIC_MODE in prompt:
                yield {"message": {"content": "null"}}
                return
            prompts.append(prompt)
            yield {"message": {"content": json.dumps({"title": "Wizard", "notes": "Lives in a tower."})}}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=fake_stream):
            for cid, role, message in ((first, "dm", "Tell me about the wizard"),
                                       (first, "dm", "Save that to the campaign notes"),
                                       (second, "player", "Remember the wizard lives in a tower")):
                with self.request("/api/chat", {"model": "model", "message": message,
                                                "conversation": "note-scope", "campaign_id": cid,
                                                "role": role}) as response:
                    stream = response.read().decode()
                if message.startswith(("Save", "Remember")):
                    self.assertIn("campaign_note_saved", stream)
            self.assertEqual(len(prompts), 2)
            self.assertIn("The wizard lives in a tower.", prompts[0])
            self.assertNotIn("The wizard lives in a tower.", prompts[1])
        with server.campaign_store() as store:
            dm_notes = store.list_records(first, role="dm")
            self.assertEqual(len(dm_notes), 1)
            self.assertEqual(dm_notes[0]["data"]["notes"], "Lives in a tower.")
            self.assertEqual(store.list_records(first, role="player"), [])
            player_notes = store.list_records(second, role="player")
            self.assertEqual(len(player_notes), 1)
            self.assertEqual(player_notes[0]["visibility"], "player")

    def test_update_campaign_request_saves_without_manual_title_or_proposal(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "The wizard lives in a tower."}

        def fake_stream(model, messages, tools, think, options):
            yield {"message": {"content": '{"title": "The Wizard", "notes": "Lives in a tower."}'}}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=fake_stream):
            with self.request("/api/chat", {"model": "model",
                                            "message": "Update the campaign with this: the wizard lives in a tower.",
                                            "campaign_id": campaign, "role": "dm"}) as response:
                stream = response.read().decode()

        self.assertIn("campaign_note_saved", stream)
        with server.campaign_store() as store:
            records = store.list_records(campaign, role="dm")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["title"], "The Wizard")
        self.assertEqual(records[0]["data"]["notes"], "Lives in a tower.")

    def test_organic_update_saves_silently_when_worthwhile(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "Great, the party enters the crypt."}

        def fake_stream(model, messages, tools, think, options):
            self.assertIn(core.ORGANIC_MODE, messages[0]["content"])
            text = messages[0]["content"]
            reply = ('{"title": "Crypt", "notes": "The party entered the crypt."}'
                     if "We broke into the crypt" in text else "null")
            yield {"message": {"content": reply}}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=fake_stream):
            streams = []
            for message in ("How does grappling work?", "We broke into the crypt last night."):
                with self.request("/api/chat", {"model": "model", "message": message,
                                                "campaign_id": campaign, "role": "dm"}) as response:
                    streams.append(response.read().decode())
        self.assertNotIn("campaign_note", streams[0])
        self.assertIn("campaign_note_saved", streams[1])
        self.assertNotIn("campaign_note_check", streams[1])
        with server.campaign_store() as store:
            self.assertEqual([r["title"] for r in store.list_records(campaign, role="dm")], ["Crypt"])

    def test_unfinished_turn_after_scope_change_does_not_expose_previous_answer(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        prompts = []

        def fake_chat(model, lib, messages, **kwargs):
            question = messages[-1]["content"]
            yield {"type": "done", "answer": "Secret dragon" if question == "Secret" else "Done",
                   "unfinished": question == "Interrupted"}

        def fake_stream(model, messages, tools, think, options):
            prompt = messages[0]["content"]
            if core.ORGANIC_MODE not in prompt:
                prompts.append(prompt)
            yield {"message": {"content": "null"}}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=fake_stream):
            for role, question in (("dm", "Secret"), ("player", "Interrupted"),
                                   ("player", "Save that to the campaign notes")):
                with self.request("/api/chat", {"model": "model", "message": question,
                                                "conversation": "unfinished-scope", "campaign_id": campaign,
                                                "role": role}) as response:
                    response.read()
        self.assertEqual(len(prompts), 1)
        self.assertNotIn("Secret dragon", prompts[0])

    def test_no_note_on_declined_or_invalid_extraction(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "Understood."}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat):
            for reply, expected in (("null", "campaign_note_unchanged"), ("not JSON", "campaign_note_failed")):
                with patch.object(core, "_stream", return_value=iter([{"message": {"content": reply}}])):
                    with self.request("/api/chat", {"model": "model", "message": "Don't save this to campaign notes",
                                                    "campaign_id": campaign, "role": "dm"}) as response:
                        self.assertIn(expected, response.read().decode())
        with server.campaign_store() as store:
            self.assertEqual(store.list_records(campaign, role="dm"), [])

    def test_incomplete_note_response_is_retried_before_saving(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "Understood."}

        for first in (
            {"message": {"content": '{"title": "Inn", "notes": "Unterminated'}},
            {"message": {"content": '{"title": "Inn", "notes": "Partial"}'}, "done_reason": "length"},
        ):
            calls = []

            def fake_stream(model, messages, tools, think, options):
                calls.append((messages[0]["content"], options["num_predict"]))
                if len(calls) == 1:
                    yield first
                else:
                    yield {"message": {"content": '{"title": "Inn", "notes": "Named the Blue Dragon."}'}}

            with self.subTest(first=first), \
                 patch.object(server, "model_caps", return_value=set()), \
                 patch.object(server, "library", return_value=None), \
                 patch.object(server, "chat_events", side_effect=fake_chat), \
                 patch.object(core, "_stream", side_effect=fake_stream):
                with self.request("/api/chat", {"model": "model", "message": "Save the inn to campaign notes",
                                                "campaign_id": campaign, "role": "dm"}) as response:
                    self.assertIn("campaign_note_saved", response.read().decode())
                self.assertEqual([call[1] for call in calls], [2048, 4096])
                self.assertIn("incomplete or invalid", calls[1][0])

        with server.campaign_store() as store:
            records = store.list_records(campaign, role="dm")
        self.assertEqual([r["data"]["notes"] for r in records],
                         ["Named the Blue Dragon.", "Named the Blue Dragon."])

    def test_repeated_cutoff_does_not_save_partial_note(self):
        with patch.object(core, "_stream", side_effect=lambda *args: iter([
                {"message": {"content": '{"title": "Inn", "notes": "Partial"}'}, "done_reason": "length"}])):
            with self.assertRaisesRegex(ValueError, "response was cut off"):
                list(core.campaign_note_check("model", "Save the inn", "", None, set()))

    def test_requested_current_answer_and_failed_save(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]
        prompts = []

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "The inn is named the Blue Dragon."}

        def fake_stream(model, messages, tools, think, options):
            prompts.append(messages[0]["content"])
            yield {"message": {"content": '{"title": "Inn", "notes": "Named the Blue Dragon."}'}}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream", side_effect=fake_stream), \
             patch.object(server.CampaignStore, "create_record", side_effect=OSError("disk full")):
            with self.request("/api/chat", {"model": "model", "message": "Name an inn and save it to the notes",
                                            "campaign_id": campaign, "role": "dm"}) as response:
                self.assertIn("campaign_note_failed", response.read().decode())
        self.assertIn("The inn is named the Blue Dragon.", prompts[0])
        with server.campaign_store() as store:
            self.assertEqual(store.list_records(campaign, role="dm"), [])

    def test_unfinished_answer_does_not_save_requested_note(self):
        campaign = self.post("/api/campaign/create", {"name": "First", "role": "dm"})["id"]

        def fake_chat(model, lib, messages, **kwargs):
            yield {"type": "done", "answer": "", "cut_off": True}

        with patch.object(server, "model_caps", return_value=set()), \
             patch.object(server, "library", return_value=None), \
             patch.object(server, "chat_events", side_effect=fake_chat), \
             patch.object(core, "_stream") as stream:
            with self.request("/api/chat", {"model": "model", "message": "Remember the wizard",
                                            "campaign_id": campaign, "role": "dm"}) as response:
                self.assertIn("campaign_note_incomplete", response.read().decode())
            stream.assert_not_called()
        with server.campaign_store() as store:
            self.assertEqual(store.list_records(campaign, role="dm"), [])


if __name__ == "__main__":
    unittest.main()
