"""Turn the downloaded sources into a plain-text library plus a full-text search index.

Usage: python library/build_library.py [--public] [--rebuild KEY ...]
Re-run any time: sources already indexed are skipped, so new downloads just get added.
--rebuild drops the named D&D sources first so they are converted again.
Set LIBRARY_OUT=DIR to build somewhere other than library.noindex (e.g. a public pack).
Run library/fetch_dnd_srd.py first to fetch the official SRD 5.2.1 PDF.
Run library/community_monsters.py to fetch the optional community monster collection.
Run library/worldbuilding_sources.py to fetch optional folklore, fantasy and historical worldbuilding references.
Writes library.noindex/text/<source>/NNNN.md (plain-text Markdown shards of about 16 MB)
and library.noindex/index.sqlite (SQLite FTS5 over ~1,500-character passages).
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from library.passages import split_passages  # noqa: E402
from library import fetch_dnd_srd  # noqa: E402
from library import community_monsters  # noqa: E402
from library import worldbuilding_sources  # noqa: E402

SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "library.noindex"))
LIB = os.path.abspath(os.environ.get("LIBRARY_OUT", SRC))  # where the text and index go
RAW_DIR = os.path.join(SRC, "raw")
TEXT_DIR = os.path.join(LIB, "text")
DB_PATH = os.path.join(LIB, "index.sqlite")
ARGS = sys.argv[1:]
PUBLIC = "--public" in ARGS  # only what we may redistribute (see SOURCES.md)
LITE = "--lite" in ARGS      # accepted for older build commands
PUBLIC_SOURCES = {"dnd-srd-2024", community_monsters.KEY, *worldbuilding_sources.SOURCES}
SHARD_BYTES = 16 * 1024 * 1024

PDF_SOURCES = {"dnd-srd-2024": ("D&D 2024 System Reference Document 5.2.1 (Wizards of the Coast)", "rules", "dnd-srd")}
SOURCE_METADATA = {
    "dnd-srd-2024": ("SRD 5.2.1", "official_rules"),
    community_monsters.KEY: ("2024-compatible community content", "unofficial"),
    **{key: (source["edition"], "worldbuilding") for key, source in worldbuilding_sources.SOURCES.items()},
}
LICENSES = {
    community_monsters.KEY: community_monsters.LICENSE,
    **{key: source["license"] for key, source in worldbuilding_sources.SOURCES.items()},
    "dnd-srd-2024": "SRD 5.2.1, © Wizards of the Coast LLC, licensed under CC BY 4.0 "
                    "https://creativecommons.org/licenses/by/4.0/. Required attribution: "
                    + fetch_dnd_srd.ATTRIBUTION,
}


def dnd_srd_manifest(folder):
    """Validate and return the pinned official SRD manifest entry."""
    manifest_path = os.path.join(folder, "manifest.json")
    with open(manifest_path, encoding="utf-8") as f:
        items = json.load(f)
    if not isinstance(items, list) or len(items) != 1:
        raise ValueError("D&D SRD manifest must contain exactly one official source document")
    item = items[0]
    if (item.get("edition") != "SRD 5.2.1" or item.get("publisher") != "Wizards of the Coast LLC"
            or item.get("license_url") != "https://creativecommons.org/licenses/by/4.0/"
            or item.get("url") != "https://www.dndbeyond.com/srd"):
        raise ValueError("D&D SRD manifest must identify the official 2024 SRD 5.2.1 and CC BY 4.0")
    if not re.fullmatch(r"[a-f0-9]{64}", item.get("sha256", "")):
        raise ValueError("D&D SRD manifest is missing its source SHA-256")
    download = item.get("download_url", "")
    if not fetch_dnd_srd.is_allowed_pdf_source(download, item["sha256"]):
        raise ValueError("D&D SRD manifest must identify the official PDF or the pinned SRD mirror")
    return item


def dnd_srd_docs(folder):
    """Index the verified SRD as separate PDF pages so searches can return multiple relevant pages."""
    item = dnd_srd_manifest(folder)
    filename = item.get("file", "")
    if not filename or os.path.basename(filename) != filename or not filename.lower().endswith(".pdf"):
        raise ValueError(f"invalid D&D SRD PDF path: {filename!r}")
    path = os.path.join(folder, filename)
    with open(path, "rb") as f:
        data = f.read()
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise ValueError(f"source checksum mismatch: {path}")
    text = fetch_dnd_srd.verify_srd_pdf(data)
    pages = 0
    for number, page in enumerate(text.split("\f"), 1):
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page) if p.strip()]
        normalized = []
        schools = r"(?:Abjuration|Conjuration|Divination|Enchantment|Evocation|Illusion|Necromancy|Transmutation)"
        for i, paragraph in enumerate(paragraphs):
            title = " ".join(paragraph.split())
            if (i + 1 < len(paragraphs) and "\n" not in paragraph and len(title) <= 80
                    and re.match(rf"(?:Level [1-9] {schools}|{schools} Cantrip)\b", paragraphs[i + 1], re.I)):
                title = "## " + title
            normalized.append(title)
        body = "\n\n".join(normalized)
        if body:
            pages += 1
            yield f"{item['title']} - PDF page {number}", f"{item['download_url']}#page={number}", body
    if not pages:
        raise ValueError("D&D SRD PDF has no extractable text")


# ---------- writing shards and the index ----------

class SourceWriter:
    def __init__(self, db, source_id, key, label):
        self.db, self.source_id, self.label = db, source_id, label
        self.dir = os.path.join(TEXT_DIR, key)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.key, self.shard, self.f, self.pos, self.file_id, self.docs = key, -1, None, 0, None, 0

    def _next_shard(self):
        if self.f:
            self.f.close()
        self.shard += 1
        rel = f"{self.key}/{self.shard:04d}.md"
        self.f = open(os.path.join(TEXT_DIR, rel), "wb")
        self.pos = 0
        self.file_id = self.db.execute("INSERT INTO files(path) VALUES(?)", (rel,)).lastrowid

    def _write(self, s):
        b = s.encode("utf-8")
        self.f.write(b)
        self.pos += len(b)
        return len(b)

    def add(self, title, url, text):
        if self.f is None or self.pos > SHARD_BYTES:
            self._next_shard()
        start = self.pos
        self._write(f"# {title}\nSource: {self.label}" + (f" | {url}" if url else "") + "\n\n")
        passages = []
        for heading, chunk in split_passages(text, split_headings=self.key == "dnd-srd-2024"):
            offset = self.pos
            passages.append((offset, self._write(chunk), heading, chunk))
            self._write("\n\n")
        self._write("---\n\n")
        doc_id = self.db.execute(
            "INSERT INTO docs(source_id, title, url, file_id, offset, length) VALUES(?,?,?,?,?,?)",
            (self.source_id, title, url, self.file_id, start, self.pos - start)).lastrowid
        for offset, length, heading, chunk in passages:
            pid = self.db.execute("INSERT INTO passages(doc_id, offset, length) VALUES(?,?,?)",
                                  (doc_id, offset, length)).lastrowid
            self.db.execute("INSERT INTO fts(rowid, title, body) VALUES(?,?,?)",
                            (pid, f"{title} {heading}".strip(), chunk))
        self.docs += 1

    def close(self):
        if self.f:
            self.f.close()


def open_db():
    db = sqlite3.connect(DB_PATH, isolation_level=None)
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=OFF;
        CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, key TEXT UNIQUE, label TEXT, topic TEXT,
                                           origin TEXT, docs INT DEFAULT 0, done INT DEFAULT 0, license TEXT,
                                           edition TEXT, source_type TEXT, source_sha256 TEXT);
        CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, source_id INT, title TEXT, url TEXT,
                                        file_id INT, offset INT, length INT);
        CREATE INDEX IF NOT EXISTS docs_title ON docs(title COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS passages(id INTEGER PRIMARY KEY, doc_id INT, offset INT, length INT);
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(title, body, content='', contentless_delete=1,
                                                          tokenize='porter unicode61 remove_diacritics 2');
    """)
    columns = {c[1] for c in db.execute("PRAGMA table_info(sources)")}
    for column in ("license", "edition", "source_type", "source_sha256"):
        if column not in columns:
            db.execute(f"ALTER TABLE sources ADD COLUMN {column} TEXT")
    return db


ONLY = set(ARGS[ARGS.index("--only") + 1].split(",")) if "--only" in ARGS else None  # e.g. for test packs


def wanted(key):
    return key in PUBLIC_SOURCES and (ONLY is None or key in ONLY)


def build_source(db, key, label, topic, origin, docs_iter, source_sha256=""):
    if not wanted(key):
        return False
    row = db.execute("SELECT done, source_sha256 FROM sources WHERE key=?", (key,)).fetchone()
    if row and row[0]:
        if not source_sha256 or row[1] == source_sha256:
            return False
        drop_source(db, key)
    start = time.time()
    print(f"building {key} from {os.path.basename(origin)}", flush=True)
    db.execute("BEGIN")
    try:
        db.execute("DELETE FROM sources WHERE key=?", (key,))  # leftover from an interrupted run
        edition, source_type = SOURCE_METADATA.get(key, ("", ""))
        source_id = db.execute(
            "INSERT INTO sources(key, label, topic, origin, edition, source_type, source_sha256) "
            "VALUES(?,?,?,?,?,?,?)",
            (key, label, topic, os.path.basename(origin), edition, source_type, source_sha256)).lastrowid
        writer = SourceWriter(db, source_id, key, label)
        copies = set()
        for title, url, text in docs_iter:
            digest = hashlib.blake2b(f"{title}\n{text}".encode(), digest_size=16).digest()
            if digest in copies:
                continue
            copies.add(digest)
            writer.add(title, url, text)
            if writer.docs % 20000 == 0:
                print(f"    {writer.docs:,} articles, {time.time() - start:.0f}s", flush=True)
        writer.close()
        db.execute("UPDATE sources SET docs=?, done=1 WHERE id=?", (writer.docs, source_id))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    print(f"    done: {writer.docs:,} articles in {time.time() - start:.0f}s", flush=True)
    return True


def drop_source(db, key):
    """Remove one source from the index and disk so the next build redoes it."""
    row = db.execute("SELECT id FROM sources WHERE key=?", (key,)).fetchone()
    if row:
        db.execute("BEGIN")
        db.execute("DELETE FROM fts WHERE rowid IN (SELECT p.id FROM passages p JOIN docs d ON d.id = p.doc_id "
                   "WHERE d.source_id=?)", row)
        db.execute("DELETE FROM passages WHERE doc_id IN (SELECT id FROM docs WHERE source_id=?)", row)
        db.execute("DELETE FROM files WHERE id IN (SELECT DISTINCT file_id FROM docs WHERE source_id=?)", row)
        db.execute("DELETE FROM docs WHERE source_id=?", row)
        db.execute("DELETE FROM sources WHERE id=?", row)
        db.execute("COMMIT")
    shutil.rmtree(os.path.join(TEXT_DIR, key), ignore_errors=True)
    print(f"dropped {key}", flush=True)


def main():
    os.makedirs(TEXT_DIR, exist_ok=True)
    print(f"building into {LIB}" + (" (lite public pack)" if LITE else " (public pack)" if PUBLIC else ""), flush=True)
    with open(os.path.join(LIB, ".build.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("another build is already running")
        db = open_db()
        try:
            build_all(db)
        finally:
            db.close()


def build_all(db):
    unsupported = {key for (key,) in db.execute("SELECT key FROM sources")} - PUBLIC_SOURCES
    if unsupported:
        raise ValueError("Existing index contains unsupported sources; use a fresh LIBRARY_OUT: "
                         + ", ".join(sorted(unsupported)))
    if sys.argv[1:2] == ["--rebuild"]:
        for key in sys.argv[2:]:
            if key.startswith("--"):
                break
            if key not in PUBLIC_SOURCES:
                sys.exit(f"unknown source: {key}")
            drop_source(db, key)
    changed = False
    for key, (label, topic, sub) in PDF_SOURCES.items():
        folder = os.path.join(RAW_DIR, sub)
        if os.path.exists(os.path.join(folder, "manifest.json")):
            changed |= build_source(db, key, label, topic, folder, dnd_srd_docs(folder),
                                    source_sha256=dnd_srd_manifest(folder)["sha256"])
    community_path = os.path.join(RAW_DIR, community_monsters.FILENAME)
    if os.path.isfile(community_path) and wanted(community_monsters.KEY):
        changed |= build_source(db, community_monsters.KEY, community_monsters.LABEL, "rules", community_path,
                                community_monsters.documents(community_path), source_sha256=community_monsters.SHA256)
    for key, source in worldbuilding_sources.SOURCES.items():
        path = os.path.join(RAW_DIR, key + ".tar.gz")
        if os.path.isfile(path) and wanted(key):
            changed |= build_source(db, key, source["label"], "worldbuilding", path,
                                    worldbuilding_sources.documents(key, path), source_sha256=source["sha256"])
    for key, text in LICENSES.items():
        db.execute("UPDATE sources SET license=? WHERE key=?", (text, key))
    if changed:
        print("optimizing index", flush=True)
        db.execute("INSERT INTO fts(fts) VALUES('optimize')")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    if sys.argv[1:2] == ["--rebuild"]:  # the dropped sources' pages stay in the file, and in a pack's zip, until this
        print("compacting index", flush=True)
        db.execute("VACUUM")
    try:  # one self-contained file, so read-only copies (packs, read-only disks) open cleanly
        db.execute("PRAGMA journal_mode=DELETE")
    except sqlite3.OperationalError:
        pass  # the app has it open; it stays in WAL mode until the next build
    total = db.execute("SELECT COUNT(*), COALESCE(SUM(docs), 0) FROM sources WHERE done=1").fetchone()
    print(f"library: {total[1]:,} articles from {total[0]} sources", flush=True)


if __name__ == "__main__":
    main()
