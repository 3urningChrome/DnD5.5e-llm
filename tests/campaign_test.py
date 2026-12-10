"""Campaign storage tests; run with python tests/campaign_test.py."""

import os
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from campaign import CATEGORIES, CampaignStore


class CampaignStorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "campaign.sqlite")
        self.store = CampaignStore(self.path)
        self.addCleanup(self.store.close)
        self.campaign = self.store.create_campaign("First")["id"]

    def test_categories_start_empty_then_append_and_replace(self):
        self.assertEqual(self.store.get_notes(self.campaign)["categories"], {key: "" for key in CATEGORIES})
        self.store.append_category(self.campaign, "people", "Mira: innkeeper")
        self.store.append_category(self.campaign, "people", "Tor: smith")
        self.assertEqual(self.store.get_notes(self.campaign)["categories"]["people"], "Mira: innkeeper\nTor: smith")
        self.store.set_category(self.campaign, "people", "")
        self.assertEqual(self.store.get_notes(self.campaign)["categories"]["people"], "")

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.store.append_category(self.campaign, "bogus", "x")
        with self.assertRaises(ValueError):
            self.store.append_category(self.campaign, "people", "  ")
        with self.assertRaises(LookupError):
            self.store.append_category("missing", "people", "x")

    def test_human_notes_crud(self):
        note = self.store.create_human(self.campaign, "Ideas", "Dragon")
        self.store.update_human(self.campaign, note["id"], "Ideas", "Lich")
        self.assertEqual(self.store.get_notes(self.campaign)["human"], [{"id": note["id"], "title": "Ideas", "body": "Lich"}])
        self.store.delete_human(self.campaign, note["id"])
        self.assertEqual(self.store.get_notes(self.campaign)["human"], [])
        with self.assertRaises(LookupError):
            self.store.delete_human(self.campaign, note["id"])

    def test_export_import_creates_new_campaign(self):
        self.store.append_category(self.campaign, "places", "Brindle: a port")
        self.store.create_human(self.campaign, "Ideas", "Dragon")
        copy = self.store.import_campaign(self.store.export_campaign(self.campaign), name="Copy")
        self.assertNotEqual(copy["id"], self.campaign)
        notes = self.store.get_notes(copy["id"])
        self.assertEqual(notes["categories"]["places"], "Brindle: a port")
        self.assertEqual(notes["human"][0]["title"], "Ideas")
        with self.assertRaises(ValueError):
            self.store.import_campaign({"version": 2, "categories": {"bogus": "x"}, "human": []}, name="Bad")

    def test_old_records_are_discarded_on_upgrade(self):
        path = os.path.join(self.tmp.name, "old.sqlite")
        db = sqlite3.connect(path)
        db.executescript("CREATE TABLE campaigns (id TEXT PRIMARY KEY, name TEXT NOT NULL);"
                         "INSERT INTO campaigns VALUES ('c', 'Old');"
                         "CREATE TABLE records (id TEXT); CREATE TABLE proposals (id TEXT); PRAGMA user_version=1;")
        db.close()
        with CampaignStore(path) as store:
            self.assertEqual([c["name"] for c in store.list_campaigns()], ["Old"])
            tables = {r["name"] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertFalse({"records", "proposals"} & tables)

    def test_concurrent_database_initialization(self):
        path = os.path.join(self.tmp.name, "new.sqlite")

        def create(n):
            with CampaignStore(path) as store:
                return store.create_campaign(f"Campaign {n}")
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(len(list(pool.map(create, range(8)))), 8)


if __name__ == "__main__":
    unittest.main()
