"""Focused tests for official SRD discovery, edition metadata, and source-neutral ranking."""
import os
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from library import build_library, fetch_dnd_srd, search  # noqa: E402


def memory_library(source_rows):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE sources(id INTEGER PRIMARY KEY, key TEXT, label TEXT, topic TEXT, done INTEGER,
                             edition TEXT, source_type TEXT, license TEXT, source_sha256 TEXT);
        CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT);
        CREATE TABLE docs(id INTEGER PRIMARY KEY, source_id INTEGER, title TEXT, url TEXT, file_id INTEGER,
                          offset INTEGER, length INTEGER);
        CREATE TABLE passages(id INTEGER PRIMARY KEY, doc_id INTEGER, offset INTEGER, length INTEGER);
        CREATE VIRTUAL TABLE fts USING fts5(title, body, content='', contentless_delete=1);
    """)
    bodies = {}
    for source_id, (key, label, edition, source_type, license_text, body) in enumerate(source_rows, 1):
        digest = "a" * 64 if edition == "SRD 5.2.1" else ""
        db.execute("INSERT INTO sources VALUES(?,?,?,?,1,?,?,?,?)",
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
