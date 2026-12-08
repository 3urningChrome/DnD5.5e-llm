"""Focused tests for official SRD discovery, edition metadata, and source-neutral ranking."""
import hashlib
import io
import json
import os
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
    def make_srd_fixture(self, folder):
        data = b"%PDF-1.7 fixture"
        item = {
            "file": "srd.pdf",
            "title": "D&D 2024 SRD 5.2.1",
            "url": fetch_dnd_srd.LANDING_PAGE,
            "download_url": "https://media.dndbeyond.com/srd/SRD_CC_v5.2.1.pdf",
            "edition": fetch_dnd_srd.EDITION,
            "publisher": "Wizards of the Coast LLC",
            "license_url": fetch_dnd_srd.LICENSE_URL,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        with open(os.path.join(folder, item["file"]), "wb") as f:
            f.write(data)
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump([item], f)
        return item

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

    def test_pinned_mirror_provenance_and_checksum_are_enforced(self):
        data = b"%PDF-1.7 fixture"
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(fetch_dnd_srd, "ROOT", folder), \
                patch.object(fetch_dnd_srd, "MIRROR_SHA256", digest), \
                patch.object(fetch_dnd_srd, "urlopen", return_value=io.BytesIO(data)), \
                patch.object(fetch_dnd_srd, "extract_pdf_text",
                             return_value="System Reference Document 5.2.1"), \
                patch.object(sys, "argv", ["fetch_dnd_srd.py", "--mirror"]):
            fetch_dnd_srd.main()
            item = build_library.dnd_srd_manifest(folder)
            self.assertEqual(item["download_url"], fetch_dnd_srd.MIRROR_URL)
            self.assertEqual(item["sha256"], digest)
            item["sha256"] = "0" * 64
            with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump([item], f)
            with self.assertRaisesRegex(ValueError, "official PDF or the pinned SRD mirror"):
                build_library.dnd_srd_manifest(folder)
        self.assertFalse(fetch_dnd_srd.is_allowed_pdf_source(
            "https://example.test/srd-5.2.1.pdf", fetch_dnd_srd.MIRROR_SHA256))

    def test_mirror_download_rejects_unexpected_bytes(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(fetch_dnd_srd, "ROOT", folder), \
                patch.object(fetch_dnd_srd, "urlopen", return_value=io.BytesIO(b"%PDF-1.7 changed")), \
                patch.object(sys, "argv", ["fetch_dnd_srd.py", "--mirror"]):
            with self.assertRaisesRegex(ValueError, "mirror checksum mismatch"):
                fetch_dnd_srd.main()
            self.assertFalse(os.path.exists(os.path.join(folder, fetch_dnd_srd.PDF_NAME)))

    def test_spell_headings_are_indexed_as_headings(self):
        with tempfile.TemporaryDirectory() as folder:
            self.make_srd_fixture(folder)
            text = ("System Reference Document 5.2.1\n\nFireball\n\nLevel 3 Evocation (Wizard)\n"
                    "Casting Time: Action\n\nA bright streak.\f")
            with patch.object(fetch_dnd_srd, "extract_pdf_text", return_value=text):
                docs = list(build_library.dnd_srd_docs(folder))
            self.assertIn("## Fireball\n\nLevel 3 Evocation", docs[0][2])
            self.assertIn("Fireball", [heading for heading, _ in
                                      build_library.split_passages(docs[0][2], split_headings=True)])

    def test_srd_pages_are_individually_searchable_with_pdf_page_links(self):
        with tempfile.TemporaryDirectory() as folder:
            item = self.make_srd_fixture(folder)
            text = ("System Reference Document 5.2.1\n\nGrappled rules on the first page."
                    "\f \n\fGrappled rules on the third page.\f")
            text_dir = os.path.join(folder, "text")
            db_path = os.path.join(folder, "index.sqlite")
            os.makedirs(text_dir)
            with patch.object(fetch_dnd_srd, "extract_pdf_text", return_value=text), \
                    patch.object(build_library, "TEXT_DIR", text_dir), \
                    patch.object(build_library, "DB_PATH", db_path), \
                    patch.object(build_library, "ONLY", None), \
                    patch.object(search, "TEXT_DIR", text_dir):
                db = build_library.open_db()
                self.assertTrue(build_library.build_source(
                    db, "dnd-srd-2024", "Official SRD", "rules", folder,
                    build_library.dnd_srd_docs(folder), source_sha256=item["sha256"]))
                db.close()
                lib = search.Library(db_path)
                try:
                    hits = lib.search("grappled")
                    self.assertEqual(len(hits), 2)
                    pages = {lib.read(hit["id"])["url"] for hit in hits}
                    self.assertEqual(pages, {item["download_url"] + "#page=1",
                                             item["download_url"] + "#page=3"})
                    self.assertTrue(all(hit["official_2024"] for hit in hits))
                    self.assertEqual(lib.stats(), (2, 1))
                finally:
                    lib.db.close()

    def test_srd_pages_reject_changed_pdf_and_empty_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            self.make_srd_fixture(folder)
            with open(os.path.join(folder, "srd.pdf"), "ab") as f:
                f.write(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                list(build_library.dnd_srd_docs(folder))
            self.make_srd_fixture(folder)
            with patch.object(fetch_dnd_srd, "verify_srd_pdf", return_value=" \f "):
                with self.assertRaisesRegex(ValueError, "no extractable text"):
                    list(build_library.dnd_srd_docs(folder))

    def test_srd_build_packages_searchable_page_index(self):
        with tempfile.TemporaryDirectory() as repo:
            raw = os.path.join(repo, "raw")
            source = os.path.join(raw, "dnd-srd")
            library = os.path.join(repo, "built")
            scripts = os.path.join(repo, "packaging")
            os.makedirs(source)
            os.makedirs(scripts)
            self.make_srd_fixture(source)
            shutil.copyfile(os.path.join(ROOT, "packaging", "make_packs.py"),
                            os.path.join(scripts, "make_packs.py"))
            shutil.copyfile(os.path.join(ROOT, "SOURCES.md"), os.path.join(repo, "SOURCES.md"))
            text = ("System Reference Document 5.2.1\n\nGrappled rules on page one."
                    "\fGrappled rules on page two.\f")
            with patch.object(fetch_dnd_srd, "extract_pdf_text", return_value=text), \
                    patch.object(build_library, "LIB", library), \
                    patch.object(build_library, "TEXT_DIR", os.path.join(library, "text")), \
                    patch.object(build_library, "DB_PATH", os.path.join(library, "index.sqlite")), \
                    patch.object(build_library, "RAW_DIR", raw), \
                    patch.object(build_library, "ZIM_DIR", os.path.join(repo, "zim")), \
                    patch.object(build_library, "WIKIHOW_CSV", os.path.join(raw, "wikihow.csv")), \
                    patch.object(build_library, "PUBLIC", True), \
                    patch.object(build_library, "LITE", False), \
                    patch.object(build_library, "ONLY", {"dnd-srd-2024"}), \
                    patch.object(sys, "argv", ["build_library.py"]):
                build_library.main()
            subprocess.run(
                [sys.executable, os.path.join(scripts, "make_packs.py"), "--version", "2026-12-08",
                 "--base-url", "https://example.test/release", "dnd-2024=" + library],
                check=True, capture_output=True, text=True,
            )
            out = os.path.join(repo, "dist", "packs")
            with open(os.path.join(out, "library-packs.json"), encoding="utf-8") as f:
                pack = json.load(f)["packs"][0]
            self.assertEqual(pack["articles"], 2)
            part = os.path.join(out, "library-dnd-2024.zip.000")
            with open(part, "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), pack["parts"][0]["sha256"])
            installed = os.path.join(repo, "installed")
            with zipfile.ZipFile(part) as archive:
                archive.extractall(installed)
            with patch.object(search, "TEXT_DIR", os.path.join(installed, "text")):
                lib = search.Library(os.path.join(installed, "index.sqlite"))
                try:
                    hits = lib.search("grappled")
                    self.assertEqual(len(hits), 2)
                    self.assertEqual({lib.read(hit["id"])["url"].rsplit("#", 1)[-1] for hit in hits},
                                     {"page=1", "page=2"})
                    self.assertTrue(all(hit["official_2024"] for hit in hits))
                finally:
                    lib.db.close()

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
