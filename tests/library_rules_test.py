"""Focused tests for official SRD discovery, edition metadata, and source-neutral ranking."""
import os
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from library import build_library, fetch_dnd_srd, search  # noqa: E402


def memory_library(source_rows):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE sources(id INTEGER PRIMARY KEY, key TEXT, label TEXT, topic TEXT, done INTEGER,
                             edition TEXT, source_type TEXT, license TEXT, source_sha256 TEXT, docs INTEGER DEFAULT 1);
        CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT);
        CREATE TABLE docs(id INTEGER PRIMARY KEY, source_id INTEGER, title TEXT, url TEXT, file_id INTEGER,
                          offset INTEGER, length INTEGER);
        CREATE TABLE passages(id INTEGER PRIMARY KEY, doc_id INTEGER, offset INTEGER, length INTEGER);
        CREATE VIRTUAL TABLE fts USING fts5(title, body, content='', contentless_delete=1);
    """)
    bodies = {}
    for source_id, (key, label, edition, source_type, license_text, body) in enumerate(source_rows, 1):
        digest = "a" * 64 if edition == "SRD 5.2.1" else ""
        db.execute("INSERT INTO sources(id,key,label,topic,done,edition,source_type,license,source_sha256) "
                   "VALUES(?,?,?,?,1,?,?,?,?)",
                   (source_id, key, label, "rules", edition, source_type, license_text, digest))
        file_id = source_id
        db.execute("INSERT INTO files VALUES(?,?)", (file_id, f"{source_id}.md"))
        title = "Treatment guide"
        article = f"# {title}\nSource: {label}\n\n{body}\n\n---\n\n".encode()
        doc_id = source_id
        passage_id = source_id
        passage_start = len(f"# {title}\nSource: {label}\n\n".encode())
        passage_bytes = body.encode()
        db.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?)",
                   (doc_id, source_id, title, "https://example.test/", file_id, 0, len(article)))
        db.execute("INSERT INTO passages VALUES(?,?,?,?)",
                   (passage_id, doc_id, passage_start, len(passage_bytes)))
        db.execute("INSERT INTO fts(rowid,title,body) VALUES(?,?,?)", (passage_id, title, body))
        bodies[file_id] = article
    lib = search.Library.__new__(search.Library)
    lib.db = db
    lib._read_bytes = lambda file_id, offset, length: bodies[file_id][offset:offset + length]
    return lib


class RulesLibraryTests(unittest.TestCase):
    def test_official_srd_link_must_be_unique_and_on_dndbeyond(self):
        html = """
          <a href="https://media.dndbeyond.com/compendium-images/srd/5.2.1/srd-5.2.1.pdf">
            Download SRD 5.2.1 PDF
          </a>
        """
        self.assertEqual(fetch_dnd_srd.official_pdf_url(html),
                         "https://media.dndbeyond.com/compendium-images/srd/5.2.1/srd-5.2.1.pdf")
        with self.assertRaises(ValueError):
            fetch_dnd_srd.official_pdf_url(
                '<a href="https://example.test/srd-5.2.1.pdf">SRD 5.2.1 PDF</a>')
        with self.assertRaises(ValueError):
            fetch_dnd_srd.official_pdf_url(
                html + '<a href="https://media.dndbeyond.com/srd/other-5.2.1.pdf">SRD 5.2.1 PDF</a>')

    def test_pdf_verification_requires_expected_edition(self):
        with patch.object(fetch_dnd_srd, "extract_pdf_text", return_value="System Reference Document 5.2.1"):
            self.assertIn("5.2.1", fetch_dnd_srd.verify_srd_pdf(b"%PDF-1.7 test"))
        with patch.object(fetch_dnd_srd, "extract_pdf_text", return_value="System Reference Document 5.1"):
            with self.assertRaises(ValueError):
                fetch_dnd_srd.verify_srd_pdf(b"%PDF-1.7 test")

    def test_official_sources_receive_no_ranking_boost(self):
        lib = memory_library([
            ("community", "Community", "", "", "", "Treatment alpha."),
            ("ready-gov", "Ready.gov", "", "", "", "Treatment bravo."),
        ])
        results = lib.search("treatment")
        self.assertEqual([result["source"] for result in results], ["Community", "Ready.gov"])
        self.assertFalse(results[1]["official_2024"])

    def test_only_verified_srd_documents_are_marked_2024(self):
        lib = memory_library([
            ("dnd-srd-2024", "D&D 2024 System Reference Document 5.2.1",
             "SRD 5.2.1", "official_rules", "CC BY 4.0", "Treatment alpha."),
            ("my-files", "Your files", "", "", "", "Treatment bravo."),
        ])
        results = lib.search("treatment")
        by_source = {result["source"]: result for result in results}
        official = by_source["D&D 2024 System Reference Document 5.2.1"]
        personal = by_source["Your files"]
        self.assertTrue(official["official_2024"])
        self.assertTrue(official["official"])
        self.assertEqual(official["edition"], "SRD 5.2.1")
        self.assertEqual(official["source_type"], "official_rules")
        self.assertFalse(personal["official_2024"])
        self.assertFalse(personal["official"])
        self.assertEqual(personal["edition"], "")
        self.assertEqual(personal["source_type"], "")
        self.assertTrue(lib.document(1)["official_2024"])
        self.assertIn("rules", search.TOPICS)

    def test_legacy_srd_key_without_edition_metadata_is_not_official_2024(self):
        lib = memory_library([
            ("dnd-srd-2024", "Legacy D&D index", "", "", "", "Treatment alpha."),
        ])
        result = lib.search("treatment")[0]
        self.assertFalse(result["official"])
        self.assertFalse(result["official_2024"])

    def test_campaign_rules_view_excludes_other_sources_from_search_and_reads(self):
        lib = memory_library([
            ("dnd-srd-2024", "Official SRD", "SRD 5.2.1", "official_rules", "CC BY 4.0", "Treatment alpha."),
            ("other", "Other source", "", "", "", "Treatment bravo."),
        ])
        rules = search.OfficialRulesLibrary.open(lib)
        self.assertEqual(rules.stats(), (1, 1))
        self.assertEqual(rules.labels(), ["Official SRD"])
        self.assertEqual([hit["id"] for hit in rules.search("treatment")], [1])
        self.assertEqual(rules.read(1)["source"], "Official SRD")
        self.assertIsNone(rules.read(2))
        self.assertIsNone(rules.document(2))

    def test_campaign_rules_view_rejects_unverified_or_incomplete_srd(self):
        lib = memory_library([
            ("dnd-srd-2024", "Unverified SRD", "", "", "", "Treatment alpha."),
        ])
        self.assertIsNone(search.OfficialRulesLibrary.open(lib))
        lib.db.execute("UPDATE sources SET edition='SRD 5.2.1', source_type='official_rules', "
                       "source_sha256=?, done=0", ("a" * 64,))
        self.assertIsNone(search.OfficialRulesLibrary.open(lib))

    def test_campaign_rules_filter_is_applied_before_search_limit(self):
        rows = [("dnd-srd-2024", "Official SRD", "SRD 5.2.1", "official_rules",
                 "CC BY 4.0", "Treatment alpha.")]
        rows.extend((f"other-{i}", "Other source", "", "", "", "Treatment treatment treatment.")
                    for i in range(310))
        rules = search.OfficialRulesLibrary.open(memory_library(rows))
        self.assertEqual([hit["id"] for hit in rules.search("treatment")], [1])

    def test_packager_rejects_an_empty_srd_index(self):
        with tempfile.TemporaryDirectory() as folder:
            db = sqlite3.connect(os.path.join(folder, "index.sqlite"))
            db.executescript("""
                CREATE TABLE sources(key TEXT, done INTEGER, edition TEXT, source_type TEXT,
                                     license TEXT, docs INTEGER, source_sha256 TEXT);
                CREATE TABLE passages(id INTEGER PRIMARY KEY);
            """)
            db.execute("INSERT INTO sources VALUES(?,1,?,?,?,?,?)",
                       ("dnd-srd-2024", "SRD 5.2.1", "official_rules",
                        "Wizards of the Coast LLC https://creativecommons.org/licenses/by/4.0/", 0, "a" * 64))
            db.commit()
            command = [sys.executable, os.path.join(ROOT, "packaging", "make_packs.py"),
                       "--base-url", "https://example.test/release", "dnd-2024=" + folder]
            for docs in (0, 1):
                db.execute("UPDATE sources SET docs=?", (docs,))
                db.commit()
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("must contain only the completed", result.stderr)
            db.close()

    def test_packager_keeps_srd_index_text_and_attribution(self):
        with tempfile.TemporaryDirectory() as repo:
            scripts = os.path.join(repo, "packaging")
            folder = os.path.join(repo, "library")
            os.makedirs(scripts)
            os.makedirs(os.path.join(folder, "text"))
            shutil.copyfile(os.path.join(ROOT, "packaging", "make_packs.py"),
                            os.path.join(scripts, "make_packs.py"))
            with open(os.path.join(repo, "SOURCES.md"), "w", encoding="utf-8") as f:
                f.write("SRD attribution")
            with open(os.path.join(folder, "text", "rules.md"), "w", encoding="utf-8") as f:
                f.write("Rules text")
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.executescript("""
                    CREATE TABLE sources(key TEXT, done INTEGER, edition TEXT, source_type TEXT,
                                         license TEXT, docs INTEGER, source_sha256 TEXT);
                    CREATE TABLE passages(id INTEGER PRIMARY KEY);
                    INSERT INTO passages VALUES(1);
                """)
                db.execute("INSERT INTO sources VALUES(?,1,?,?,?,?,?)",
                           ("dnd-srd-2024", "SRD 5.2.1", "official_rules",
                            "Wizards of the Coast LLC https://creativecommons.org/licenses/by/4.0/", 1, "a" * 64))
            command = [sys.executable, os.path.join(scripts, "make_packs.py"), "--version", "2026-12-08",
                       "--base-url", "https://example.test/release", "dnd-2024=" + folder]
            subprocess.run(command, check=True, capture_output=True, text=True)
            out = os.path.join(repo, "dist", "packs")
            with open(os.path.join(out, "library-packs.json"), encoding="utf-8") as f:
                manifest = json.load(f)
            self.assertEqual(manifest["packs"][0]["id"], "dnd-2024")
            self.assertGreater(manifest["packs"][0]["gb"], 0)
            self.assertEqual(manifest["packs"][0]["gb"],
                             manifest["packs"][0]["parts"][0]["bytes"] / 1e9)
            with zipfile.ZipFile(os.path.join(out, "library-dnd-2024.zip.000")) as archive:
                self.assertEqual(set(archive.namelist()), {"SOURCES.md", "index.sqlite", "text/rules.md"})
                self.assertEqual(archive.read("SOURCES.md"), b"SRD attribution")

    def test_app_dir_override_is_preserved(self):
        with patch.dict(os.environ, {"SURVIVAL_LLM_APP_DIR": "/custom/app-data"}):
            self.assertEqual(search.app_dir(), "/custom/app-data")

    def test_default_app_dir_and_library_do_not_discover_survival_paths(self):
        with patch.dict(os.environ, {"HOME": "/home/test"}), patch.object(search.sys, "platform", "linux"):
            self.assertEqual(search.app_dir(), "/home/test/.dnd-5.5e-llm")
        with patch.dict(os.environ, {"SURVIVAL_LLM_LIBRARY": ""}), \
                patch.object(search, "chosen_folder", return_value=None), \
                patch.object(search, "default_library", return_value="/new/dnd-library"):
            self.assertEqual(search._find_library(), "/new/dnd-library")

    def test_public_filter_is_srd_only_without_changing_personal_sources(self):
        with patch.object(build_library, "PUBLIC", True), patch.object(build_library, "LITE", False):
            self.assertTrue(build_library.wanted("dnd-srd-2024"))
            self.assertFalse(build_library.wanted("survival-manuals"))
            self.assertFalse(build_library.wanted("wikipedia"))
        with patch.object(build_library, "PUBLIC", False), patch.object(build_library, "LITE", False):
            self.assertTrue(build_library.wanted("survival-manuals"))
            self.assertTrue(build_library.wanted("wikipedia"))


if __name__ == "__main__":
    unittest.main()
