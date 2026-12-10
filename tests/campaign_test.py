"""Focused local campaign storage tests; run with python tests/campaign_test.py."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from campaign import CampaignStore, ConflictError


class CampaignStorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "campaign.sqlite")
        self.store = CampaignStore(self.path)
        self.campaign = self.store.create_campaign("First", role="dm")["id"]

    def tearDown(self):
        self.store.close()
        for suffix in ("", "-journal", "-wal", "-shm"):
            if os.path.exists(self.path + suffix):
                os.remove(self.path + suffix)

    def make_record(self, title="Inn", visibility="player", kind="entity"):
        return self.store.create_record(self.campaign, kind, title, {"notes": "A blue door"},
                                        visibility, role="dm")

    def test_concurrent_database_initialization(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "new.sqlite")
            def create(n):
                with CampaignStore(path) as store:
                    return store.create_campaign(f"Campaign {n}", role="dm")
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(create, range(8)))
            with CampaignStore(path) as store:
                self.assertEqual(len(store.list_campaigns(role="dm")), len(results))
                self.assertEqual(store.db.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_scoping_visibility_search_and_restart(self):
        other = self.store.create_campaign("Second", role="dm")["id"]
        public = self.make_record()
        secret = self.make_record("Secret Dragon", "dm")
        self.store.create_record(other, "session", "Other", {"notes": "blue door"}, "player", role="dm")
        self.assertEqual([r["id"] for r in self.store.list_records(self.campaign, role="player", query="BLUE")],
                         [public["id"]])
        self.assertEqual(len(self.store.list_records(self.campaign, role="dm", query="blue")), 2)
        self.assertEqual(self.store.list_records(self.campaign, role="dm", kind="session"), [])
        with self.assertRaises(LookupError):
            self.store.get_record(self.campaign, secret["id"], role="player")
        with self.assertRaises(LookupError):
            self.store.get_record(other, public["id"], role="dm")
        self.store.close()
        self.store = CampaignStore(self.path)
        self.assertEqual(self.store.get_record(self.campaign, public["id"], role="player"), public)
        self.assertEqual(len(self.store.list_campaigns(role="player")), 2)

    def test_proposal_review_conflicts_and_undo(self):
        record = self.make_record()
        rid = record["id"]
        proposal = self.store.propose_change(self.campaign, "update", record_id=rid, kind="entity",
                                             title="New Inn", data={"notes": "New"}, visibility="dm", role="dm")
        competing = self.store.propose_change(self.campaign, "delete", record_id=rid, role="dm")
        self.assertEqual(self.store.get_record(self.campaign, rid, role="dm")["title"], "Inn")
        proposal["after"]["title"] = "Client modification"
        self.store.review_proposal(self.campaign, proposal["id"], "approve", role="dm")
        self.assertEqual(self.store.get_record(self.campaign, rid, role="dm")["title"], "New Inn")
        with self.assertRaises(ConflictError):
            self.store.review_proposal(self.campaign, competing["id"], "approve", role="dm")
        self.store.review_proposal(self.campaign, competing["id"], "reject", role="dm")
        self.store.undo_proposal(self.campaign, proposal["id"], role="dm")
        restored = self.store.get_record(self.campaign, rid, role="player")
        self.assertEqual(restored["title"], "Inn")
        self.assertGreater(restored["revision"], record["revision"])
        with self.assertRaises(ConflictError):
            self.store.undo_proposal(self.campaign, proposal["id"], role="dm")
        next_proposal = self.store.propose_change(self.campaign, "delete", record_id=rid, role="dm")
        self.store.review_proposal(self.campaign, next_proposal["id"], "approve", role="dm")
        with self.assertRaises(LookupError):
            self.store.get_record(self.campaign, rid, role="dm")
        self.store.undo_proposal(self.campaign, next_proposal["id"], role="dm")
        self.assertEqual(self.store.get_record(self.campaign, rid, role="dm")["title"], "Inn")

    def test_create_proposal_and_undo_conflict_after_edit(self):
        p = self.store.propose_change(self.campaign, "create", kind="session", title="Session 1",
                                      data={"events": ["ambush"]}, visibility="player", role="dm")
        self.assertEqual(self.store.list_records(self.campaign, role="dm"), [])
        self.store.review_proposal(self.campaign, p["id"], "approve", role="dm")
        self.store.update_record(self.campaign, p["record_id"], "session", "Edited", {}, "player", role="dm")
        with self.assertRaises(ConflictError):
            self.store.undo_proposal(self.campaign, p["id"], role="dm")
        q = self.store.propose_change(self.campaign, "create", kind="house_rule", title="Rule",
                                      data={}, visibility="dm", role="dm")
        self.store.review_proposal(self.campaign, q["id"], "approve", role="dm")
        self.store.undo_proposal(self.campaign, q["id"], role="dm")
        with self.assertRaises(LookupError):
            self.store.get_record(self.campaign, q["record_id"], role="dm")

    def test_conflict_after_other_connection_changes_record(self):
        record = self.make_record()
        p = self.store.propose_change(self.campaign, "update", record_id=record["id"], kind="entity",
                                      title="AI", data={}, visibility="player", role="dm")
        with CampaignStore(self.path) as other:
            other.update_record(self.campaign, record["id"], "entity", "Human", {}, "player", role="dm")
        with self.assertRaises(ConflictError):
            self.store.review_proposal(self.campaign, p["id"], "approve", role="dm")
        self.assertEqual(self.store.get_record(self.campaign, record["id"], role="dm")["title"], "Human")
        self.assertEqual(self.store.get_proposal(self.campaign, p["id"], role="dm")["status"], "pending")

    def test_tidy_is_atomic_and_undoable(self):
        a = self.make_record("A")
        b = self.make_record("B")
        c = self.make_record("C")
        d = self.make_record("D")
        groups = [{"sources": [a, b], "title": "AB", "notes": "Combined AB"},
                  {"sources": [c, d], "title": "CD", "notes": "Combined CD"}]
        self.store.update_record(self.campaign, d["id"], "entity", "Changed", {"notes": "new"}, "player", role="dm")
        with self.assertRaises(ConflictError):
            self.store.apply_tidy(self.campaign, groups, role="dm")
        self.assertEqual(self.store.get_record(self.campaign, a["id"], role="dm"), a)
        self.assertEqual(self.store.get_record(self.campaign, b["id"], role="dm"), b)
        self.assertEqual(self.store.list_proposals(self.campaign, role="dm"), [])
        groups[1]["sources"][1] = self.store.get_record(self.campaign, d["id"], role="dm")
        self.store.apply_tidy(self.campaign, groups, role="dm")
        self.assertEqual(len(self.store.list_records(self.campaign, role="dm")), 2)
        proposals = self.store.list_proposals(self.campaign, role="dm")
        self.assertEqual(len(proposals), 4)
        for proposal in proposals:
            self.store.undo_proposal(self.campaign, proposal["id"], role="dm")
        self.assertEqual(len(self.store.list_records(self.campaign, role="dm")), 4)
        self.assertEqual(self.store.get_record(self.campaign, b["id"], role="dm")["title"], "B")

    def test_tidy_rejects_mixed_visibility_and_player_ineligible_records(self):
        public = self.make_record("Public")
        secret = self.make_record("Secret", "dm")
        group = [{"sources": [public, secret], "title": "Combined", "notes": "text"}]
        with self.assertRaises(ValueError):
            self.store.apply_tidy(self.campaign, group, role="dm")
        with self.assertRaises(ConflictError):
            self.store.apply_tidy(self.campaign, group, role="player", actor="local-player")
        self.assertEqual(len(self.store.list_records(self.campaign, role="dm")), 2)

    def test_backup_restore_and_player_export(self):
        public = self.make_record()
        self.make_record("Secret Dragon", "dm")
        p = self.store.propose_change(self.campaign, "update", record_id=public["id"], kind="entity",
                                      title="Private Plot", data={"secret": "betrayal"}, visibility="dm", role="dm")
        deleted = self.make_record("Deleted")
        self.store.delete_record(self.campaign, deleted["id"], role="dm")
        dm_backup = json.loads(json.dumps(self.store.export_campaign(self.campaign, role="dm")))
        player_backup = self.store.export_campaign(self.campaign, role="player")
        self.assertNotIn("Secret Dragon", json.dumps(player_backup))
        self.assertNotIn("betrayal", json.dumps(player_backup))
        self.assertNotIn("Deleted", json.dumps(player_backup))
        self.assertEqual(player_backup["proposals"], [])
        restored = self.store.import_campaign(dm_backup, role="dm", name="Restored")["id"]
        self.assertEqual(len(self.store.list_records(restored, role="dm")), 2)
        self.store.review_proposal(restored, p["id"], "approve", role="dm")
        self.assertEqual(self.store.get_record(restored, public["id"], role="dm")["title"], "Private Plot")
        self.store.undo_proposal(restored, p["id"], role="dm")
        imported = self.store.import_campaign(player_backup, role="dm")["id"]
        self.assertEqual(len(self.store.list_records(imported, role="dm")), 1)
        self.assertEqual(self.store.list_proposals(imported, role="dm"), [])
        self.store.close()
        self.store = CampaignStore(self.path)
        self.assertEqual(self.store.get_record(restored, public["id"], role="player")["title"], "Inn")

    def test_invalid_inputs_authorization_and_atomic_import(self):
        with self.assertRaises(ValueError):
            self.store.create_campaign("", role="dm")
        with self.assertRaises(ValueError):
            self.store.create_campaign("No", role="player")
        with self.assertRaises(ValueError):
            self.store.create_record(self.campaign, "unknown", "x", {}, "player", role="dm")
        with self.assertRaises(ValueError):
            self.store.create_record(self.campaign, "entity", "x", {"bad": float("nan")}, "dm", role="dm")
        with self.assertRaises(ValueError):
            self.store.list_proposals(self.campaign, role="player")
        with self.assertRaises(ValueError):
            self.store.list_records(self.campaign, role="DM")
        record = self.make_record()
        p = self.store.propose_change(self.campaign, "delete", record_id=record["id"], role="dm")
        with self.assertRaises(ValueError):
            self.store.review_proposal(self.campaign, p["id"], "approve", role="player")
        before = self.store.list_campaigns(role="dm")
        backup = self.store.export_campaign(self.campaign, role="dm")
        backup["proposals"][0]["record_id"] = "missing"
        with self.assertRaises(ValueError):
            self.store.import_campaign(backup, role="dm")
        self.assertEqual(self.store.list_campaigns(role="dm"), before)
        self.assertEqual(self.store.get_proposal(self.campaign, p["id"], role="dm")["status"], "pending")

    def test_player_journal_writes_are_limited_to_public_sessions(self):
        record = self.store.create_record(self.campaign, "session", "Journal", {"text": "first"},
                                          "player", role="player")
        edited = self.store.update_record(self.campaign, record["id"], "session", "Journal",
                                          {"text": "second"}, "player", role="player")
        self.assertEqual(edited["revision"], 2)
        private = self.make_record("Secret session", "dm", "session")
        entity = self.make_record()
        for forbidden in (private, entity):
            with self.assertRaises(LookupError):
                self.store.update_record(self.campaign, forbidden["id"], "session", "Overwrite", {},
                                         "player", role="player")
            with self.assertRaises(LookupError):
                self.store.delete_record(self.campaign, forbidden["id"], role="player")
            with self.assertRaises(LookupError):
                self.store.propose_change(self.campaign, "delete", record_id=forbidden["id"],
                                          role="player", actor="alice")
        for kind, visibility in (("entity", "player"), ("session", "dm")):
            with self.assertRaises(ValueError):
                self.store.create_record(self.campaign, kind, "No", {}, visibility, role="player")
            with self.assertRaises(ValueError):
                self.store.update_record(self.campaign, record["id"], kind, "No", {},
                                         visibility, role="player")
        self.store.delete_record(self.campaign, record["id"], role="player")
        with self.assertRaises(LookupError):
            self.store.get_record(self.campaign, record["id"], role="dm")

    def test_player_proposals_isolation_and_conflicts(self):
        session = self.make_record("Journal", "player", "session")
        rid = session["id"]
        alice = self.store.propose_change(self.campaign, "update", record_id=rid, kind="session",
                                          title="Alice", data={}, visibility="player",
                                          role="player", actor="alice")
        bob = self.store.propose_change(self.campaign, "delete", record_id=rid, role="player", actor="bob")
        dm = self.store.propose_change(self.campaign, "update", record_id=rid, kind="session",
                                       title="DM secret", data={}, visibility="dm", role="dm")
        self.assertEqual([p["id"] for p in self.store.list_proposals(
            self.campaign, role="player", actor="alice")], [alice["id"]])
        self.assertEqual(len(self.store.list_proposals(self.campaign, role="dm")), 3)
        for proposal_id in (bob["id"], dm["id"], "not-an-id"):
            for operation in ("get", "approve", "undo"):
                with self.assertRaises(LookupError):
                    if operation == "get":
                        self.store.get_proposal(self.campaign, proposal_id, role="player", actor="alice")
                    elif operation == "approve":
                        self.store.review_proposal(self.campaign, proposal_id, "approve",
                                                   role="player", actor="alice")
                    else:
                        self.store.undo_proposal(self.campaign, proposal_id, role="player", actor="alice")
        with self.assertRaises(ValueError):
            self.store.propose_change(self.campaign, "delete", record_id=rid, role="player")
        self.store.review_proposal(self.campaign, alice["id"], "approve", role="player", actor="alice")
        with self.assertRaises(ConflictError):
            self.store.review_proposal(self.campaign, bob["id"], "approve", role="player", actor="bob")
        self.store.undo_proposal(self.campaign, alice["id"], role="player", actor="alice")
        self.assertEqual(self.store.get_record(self.campaign, rid, role="player")["title"], "Journal")
        hidden = self.store.propose_change(self.campaign, "delete", record_id=rid, role="player", actor="alice")
        self.store.update_record(self.campaign, rid, "session", "Secret now", {}, "dm", role="dm")
        self.assertEqual(self.store.list_proposals(self.campaign, role="player", actor="alice"), [])
        with self.assertRaises(LookupError):
            self.store.review_proposal(self.campaign, hidden["id"], "reject", role="player", actor="alice")
        self.assertEqual(self.store.get_proposal(self.campaign, hidden["id"], role="dm")["status"], "pending")
        export = json.dumps(self.store.export_campaign(self.campaign, role="player", actor="alice"))
        self.assertNotIn("Secret now", export)
        self.assertNotIn(hidden["id"], export)

    def test_player_review_reject_and_undo_conflict(self):
        record = self.make_record("Journal", "player", "session")
        rejected = self.store.propose_change(self.campaign, "delete", record_id=record["id"],
                                              role="player", actor="alice")
        self.store.review_proposal(self.campaign, rejected["id"], "reject", role="player", actor="alice")
        self.assertEqual(self.store.get_record(self.campaign, record["id"], role="player")["title"], "Journal")
        proposal = self.store.propose_change(self.campaign, "update", record_id=record["id"],
                                              kind="session", title="Updated", data={}, visibility="player",
                                              role="player", actor="alice")
        self.store.review_proposal(self.campaign, proposal["id"], "approve", role="player", actor="alice")
        self.store.update_record(self.campaign, record["id"], "session", "Later", {}, "player", role="player")
        with self.assertRaises(ConflictError):
            self.store.undo_proposal(self.campaign, proposal["id"], role="player", actor="alice")
        self.assertEqual(self.store.get_record(self.campaign, record["id"], role="player")["title"], "Later")

    def test_player_export_and_restart_preserve_ownership_and_tombstones(self):
        p = self.store.propose_change(self.campaign, "create", kind="session", title="Alice's journal",
                                      data={"text": "public"}, visibility="player", role="player", actor="alice")
        self.store.review_proposal(self.campaign, p["id"], "approve", role="player", actor="alice")
        deleted = self.store.propose_change(self.campaign, "delete", record_id=p["record_id"],
                                            role="player", actor="alice")
        self.store.review_proposal(self.campaign, deleted["id"], "approve", role="player", actor="alice")
        self.store.propose_change(self.campaign, "create", kind="session", title="Bob's proposal",
                                  data={}, visibility="player", role="player", actor="bob")
        self.store.propose_change(self.campaign, "create", kind="session", title="DM proposal secret",
                                  data={}, visibility="dm", role="dm")
        player_backup = self.store.export_campaign(self.campaign, role="player", actor="alice")
        self.assertEqual({q["id"] for q in player_backup["proposals"]}, {p["id"], deleted["id"]})
        self.assertEqual(len(player_backup["records"]), 1)
        self.assertTrue(player_backup["records"][0]["deleted"])
        self.assertNotIn("Bob's proposal", json.dumps(player_backup))
        self.assertNotIn("DM proposal secret", json.dumps(player_backup))
        backup = json.loads(json.dumps(self.store.export_campaign(self.campaign, role="dm")))
        restored = self.store.import_campaign(backup, role="dm")["id"]
        partial = self.store.import_campaign(player_backup, role="dm")["id"]
        self.store.close()
        self.store = CampaignStore(self.path)
        for cid in (restored, partial):
            self.assertEqual(len(self.store.list_proposals(cid, role="player", actor="alice")), 2)
            self.assertEqual(self.store.list_proposals(cid, role="player", actor="nobody"), [])
            self.store.undo_proposal(cid, deleted["id"], role="player", actor="alice")
            self.assertEqual(self.store.get_record(cid, p["record_id"], role="player")["title"],
                             "Alice's journal")
        self.assertEqual(len(self.store.list_proposals(restored, role="player", actor="bob")), 1)

    def test_import_rejects_player_proposal_with_private_snapshots(self):
        proposal = self.store.propose_change(self.campaign, "create", kind="session", title="Journal",
                                              data={}, visibility="player", role="player", actor="alice")
        backup = self.store.export_campaign(self.campaign, role="dm")
        backup["proposals"][0]["after"]["visibility"] = "dm"
        with self.assertRaises(ValueError):
            self.store.import_campaign(backup, role="dm")
        self.assertEqual(self.store.get_proposal(self.campaign, proposal["id"], role="player",
                                                 actor="alice")["status"], "pending")

    def test_legacy_proposal_ownership_migration(self):
        record = self.make_record()
        proposal = self.store.propose_change(self.campaign, "delete", record_id=record["id"], role="dm")
        old_backup = self.store.export_campaign(self.campaign, role="dm")
        for entry in old_backup["proposals"]:
            del entry["owner_role"]
            del entry["owner_id"]
        self.store.close()
        with sqlite3.connect(self.path) as db:
            db.execute("ALTER TABLE proposals DROP COLUMN owner_id")
            db.execute("ALTER TABLE proposals DROP COLUMN owner_role")
        self.store = CampaignStore(self.path)
        self.assertEqual(self.store.get_proposal(self.campaign, proposal["id"], role="dm")["owner_role"], "dm")
        self.assertEqual(self.store.list_proposals(self.campaign, role="player", actor="alice"), [])
        imported = self.store.import_campaign(old_backup, role="dm")["id"]
        self.assertEqual(self.store.get_proposal(imported, proposal["id"], role="dm")["owner_role"], "dm")


if __name__ == "__main__":
    unittest.main()
