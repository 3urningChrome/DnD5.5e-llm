"""Focused tests for official SRD discovery, edition metadata, and source-neutral ranking."""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from library import build_library, community_monsters, fetch_dnd_srd, search, worldbuilding_sources  # noqa: E402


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
        title = "Grappling guide"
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

    def test_worldbuilding_text_is_verified_filtered_and_searchable(self):
        key = "indian-fairy-tales"
        source = worldbuilding_sources.SOURCES[key]
        prefix = f"{source['repo']}-{source['revision']}/src/epub/text/"
        data = io.BytesIO()
        template = ('<html xmlns="http://www.w3.org/1999/xhtml" '
                    'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Test Story</title></head>'
                    '<body epub:type="{}"><section><hgroup><p>Heading</p></hgroup>'
                    '<p>A silver palace<a epub:type="noteref" href="endnotes.xhtml">999</a> shines.</p>'
                    '</section></body></html>')
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            for name, kind in (("story.xhtml", "bodymatter z3998:fiction"),
                               ("notes.xhtml", "backmatter"),
                               ("preface.xhtml", "frontmatter z3998:fiction")):
                body = template.format(kind).encode()
                member = tarfile.TarInfo(prefix + name)
                member.size = len(body)
                archive.addfile(member, io.BytesIO(body))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, key + ".tar.gz")
            with open(path, "wb") as f:
                f.write(data.getvalue())
            text_dir = os.path.join(folder, "text")
            db_path = os.path.join(folder, "index.sqlite")
            os.mkdir(text_dir)
            patched_source = {**source, "sha256": hashlib.sha256(data.getvalue()).hexdigest()}
            with patch.dict(worldbuilding_sources.SOURCES, {key: patched_source}), \
                    patch.object(build_library, "TEXT_DIR", text_dir), \
                    patch.object(build_library, "DB_PATH", db_path), \
                    patch.object(build_library, "PUBLIC", True), \
                    patch.object(build_library, "ONLY", None), \
                    patch.object(search, "TEXT_DIR", text_dir):
                docs = list(worldbuilding_sources.documents(key, path))
                self.assertEqual(len(docs), 1)
                self.assertEqual(docs[0][2], "A silver palace shines.")
                self.assertIn("story.xhtml", docs[0][1])
                db = build_library.open_db()
                build_library.build_source(db, key, source["label"], "worldbuilding", path, iter(docs),
                                           source_sha256=patched_source["sha256"])
                db.close()
                lib = search.Library(db_path)
                try:
                    hit = lib.search("silver palace", topic="worldbuilding")[0]
                    self.assertEqual(hit["source_type"], "worldbuilding")
                    self.assertFalse(hit["official"])
                    self.assertIn("folklore", hit["source"])
                    self.assertEqual(lib.search("silver palace", topic="rules"), [])
                finally:
                    lib.db.close()
            with self.assertRaisesRegex(ValueError, "checksum"):
                list(worldbuilding_sources.documents(key, path))

    def test_ancient_history_is_split_into_searchable_passages(self):
        key = "herodotus-histories"
        source = worldbuilding_sources.SOURCES[key]
        prefix = f"{source['repo']}-{source['revision']}/src/epub/text/"
        data = io.BytesIO()
        book = (b'<html xmlns="http://www.w3.org/1999/xhtml" '
                b'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Book I</title></head>'
                b'<body epub:type="bodymatter z3998:non-fiction"><section>'
                b'<hgroup><p>Chapter heading</p></hgroup>'
                b'<p>First account.</p><blockquote><p>Second account.</p></blockquote>'
                b'</section></body></html>')
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            member = tarfile.TarInfo(prefix + "book-1.xhtml")
            member.size = len(book)
            archive.addfile(member, io.BytesIO(book))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, key + ".tar.gz")
            with open(path, "wb") as f:
                f.write(data.getvalue())
            patched_source = {**source, "sha256": hashlib.sha256(data.getvalue()).hexdigest()}
            with patch.dict(worldbuilding_sources.SOURCES, {key: patched_source}):
                docs = list(worldbuilding_sources.documents(key, path))
            self.assertEqual([(title, text) for title, _, text in docs],
                             [("Book I - passage 1", "First account."),
                              ("Book I - passage 2", "Second account.")])

    def test_community_monsters_are_verified_filtered_and_searchable(self):
        data = io.BytesIO()
        prefix = f"monsters-{community_monsters.REVISION}/Monsters/"
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            for name, body in (
                ("Moss Dragon.md", "# Moss Dragon\n\n- **Initiative** +3\n\nA [[Grappled]] target."),
                ("Legacy.md", "# Legacy\n\nAn old monster."),
                ("Nested/Other.md", "# Other\n\n- **Initiative** +1"),
            ):
                encoded = body.encode()
                item = tarfile.TarInfo(prefix + name)
                item.size = len(encoded)
                archive.addfile(item, io.BytesIO(encoded))
        digest = hashlib.sha256(data.getvalue()).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, community_monsters.FILENAME)
            with open(path, "wb") as f:
                f.write(data.getvalue())
            with patch.object(community_monsters, "SHA256", digest), \
                    patch.object(build_library, "TEXT_DIR", os.path.join(folder, "text")), \
                    patch.object(build_library, "DB_PATH", os.path.join(folder, "index.sqlite")), \
                    patch.object(build_library, "PUBLIC", True), \
                    patch.object(build_library, "ONLY", None):
                docs = list(community_monsters.documents(path))
                self.assertEqual(len(docs), 1)
                self.assertEqual(docs[0][0], "Moss Dragon")
                self.assertIn("Moss%20Dragon.md", docs[0][1])
                self.assertIn("A Grappled target", docs[0][2])
                self.assertNotIn("[[", docs[0][2])
                os.mkdir(os.path.join(folder, "text"))
                db = build_library.open_db()
                build_library.build_source(db, community_monsters.KEY, community_monsters.LABEL, "rules", path,
                                           iter(docs), source_sha256=digest)
                db.execute("UPDATE sources SET license=? WHERE key=?", (community_monsters.LICENSE,
                                                                        community_monsters.KEY))
                db.close()
                with patch.object(search, "TEXT_DIR", os.path.join(folder, "text")):
                    lib = search.Library(os.path.join(folder, "index.sqlite"))
                    try:
                        hit = lib.search("moss dragon")[0]
                        self.assertFalse(hit["official"])
                        self.assertEqual(hit["source_type"], "unofficial")
                        self.assertIn("your5e.com", lib.document(hit["id"])["license"])
                    finally:
                        lib.db.close()
            with self.assertRaisesRegex(ValueError, "checksum"):
                list(community_monsters.documents(path))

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
            ("community", "Community", "", "", "", "Grappling alpha."),
            ("homebrew", "Homebrew", "", "", "", "Grappling bravo."),
        ])
        results = lib.search("grappling")
        self.assertEqual([result["source"] for result in results], ["Community", "Homebrew"])
        self.assertFalse(results[1]["official_2024"])

    def test_only_verified_srd_documents_are_marked_2024(self):
        lib = memory_library([
            ("dnd-srd-2024", "D&D 2024 System Reference Document 5.2.1",
             "SRD 5.2.1", "official_rules", "CC BY 4.0", "Grappling alpha."),
            ("my-files", "Your files", "", "", "", "Grappling bravo."),
        ])
        results = lib.search("grappling")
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
            ("dnd-srd-2024", "Legacy D&D index", "", "", "", "Grappling alpha."),
        ])
        result = lib.search("grappling")[0]
        self.assertFalse(result["official"])
        self.assertFalse(result["official_2024"])

    def test_topic_filter_is_applied_before_search_limit(self):
        rows = [("dnd-srd-2024", "Official SRD", "SRD 5.2.1", "official_rules",
                 "CC BY 4.0", "Grappling alpha.")]
        rows.extend((f"world-{i}", "Worldbuilding", "", "worldbuilding", "", "Grappling grappling grappling.")
                    for i in range(310))
        lib = memory_library(rows)
        lib.db.execute("UPDATE sources SET topic='worldbuilding' WHERE id > 1")
        self.assertEqual([hit["id"] for hit in lib.search("grappling", topic="rules")], [1])
        self.assertTrue(all(hit["source"] == "Worldbuilding"
                            for hit in lib.search("grappling", topic="worldbuilding")))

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
                    CREATE TABLE files(path TEXT);
                    INSERT INTO files VALUES('rules.md');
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
            extra = os.path.join(folder, "text", "orphan.md")
            with open(extra, "w", encoding="utf-8") as f:
                f.write("Unindexed text")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("exactly the indexed library files", result.stderr)
            os.remove(extra)
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.execute("INSERT INTO sources VALUES(?,1,?,?,?,?,?)",
                           (community_monsters.KEY, "2024-compatible community content", "unofficial",
                            community_monsters.LICENSE, 1, community_monsters.SHA256))
            subprocess.run(command, check=True, capture_output=True, text=True)
            with open(os.path.join(out, "library-packs.json"), encoding="utf-8") as f:
                pack = json.load(f)["packs"][0]
            self.assertEqual(pack["articles"], 2)
            self.assertIn("community content", pack["label"])
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.execute("UPDATE sources SET source_sha256=? WHERE key=?", ("b" * 64, community_monsters.KEY))
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.execute("UPDATE sources SET source_sha256=? WHERE key=?",
                           (community_monsters.SHA256, community_monsters.KEY))
                for key, source in worldbuilding_sources.SOURCES.items():
                    db.execute("INSERT INTO sources VALUES(?,1,?,?,?,?,?)",
                               (key, source["edition"], "worldbuilding", source["license"], 1, source["sha256"]))
            subprocess.run(command, check=True, capture_output=True, text=True)
            with open(os.path.join(out, "library-packs.json"), encoding="utf-8") as f:
                self.assertIn("worldbuilding references", json.load(f)["packs"][0]["label"])
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.execute("UPDATE sources SET source_sha256=? WHERE key=?", ("b" * 64, "herodotus-histories"))
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            with sqlite3.connect(os.path.join(folder, "index.sqlite")) as db:
                db.execute("UPDATE sources SET source_sha256=? WHERE key=?",
                           (worldbuilding_sources.SOURCES["herodotus-histories"]["sha256"], "herodotus-histories"))
                db.execute("UPDATE sources SET source_sha256=? WHERE key=?", ("b" * 64, "wonderful-wizard-of-oz"))
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_app_dir_override_is_preserved(self):
        with patch.dict(os.environ, {"DND_LLM_APP_DIR": "/custom/app-data"}):
            self.assertEqual(search.app_dir(), "/custom/app-data")

    def test_default_app_dir_and_library(self):
        with patch.dict(os.environ, {"HOME": "/home/test"}), patch.object(search.sys, "platform", "linux"):
            self.assertEqual(search.app_dir(), "/home/test/.dnd-5.5e-llm")
        with patch.dict(os.environ, {"DND_LLM_LIBRARY": ""}), \
                patch.object(search, "chosen_folder", return_value=None), \
                patch.object(search, "default_library", return_value="/new/dnd-library"):
            self.assertEqual(search._find_library(), "/new/dnd-library")

    def test_builder_only_accepts_supported_sources(self):
        with patch.object(build_library, "PUBLIC", True), patch.object(build_library, "LITE", False):
            self.assertTrue(build_library.wanted("dnd-srd-2024"))
            self.assertFalse(build_library.wanted("unsupported"))
        with patch.object(build_library, "PUBLIC", False), patch.object(build_library, "LITE", False):
            self.assertTrue(build_library.wanted("dnd-srd-2024"))
            self.assertFalse(build_library.wanted("unsupported"))

    def test_build_rejects_existing_unsupported_source_without_deleting_it(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE sources (key TEXT)")
        db.execute("INSERT INTO sources VALUES ('unsupported')")
        with self.assertRaisesRegex(ValueError, "fresh LIBRARY_OUT"):
            build_library.build_all(db)
        self.assertEqual(db.execute("SELECT key FROM sources").fetchone()[0], "unsupported")


if __name__ == "__main__":
    unittest.main()
