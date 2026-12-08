"""Read-only search over the offline library built by build_library.py (stdlib only)."""
import json
import os
import re
import sqlite3
import sys


def app_dir():
    """The app's settings folder; retain the old environment override for existing installs and tests."""
    if os.environ.get("SURVIVAL_LLM_APP_DIR"):
        return os.environ["SURVIVAL_LLM_APP_DIR"]
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "DnD 5.5e LLM")
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", home), "DnD 5.5e LLM")
    return os.path.join(home, ".dnd-5.5e-llm")


def chosen_folder(key):
    """A folder the person picked in the app: "library_dir" (the library) or "files_dir" (Your files)."""
    try:
        with open(os.path.join(app_dir(), "settings.json"), encoding="utf-8") as f:
            value = json.load(f).get(key)
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and os.path.isabs(value) else None


def default_library():
    """Where a new library goes: out of sight, with the app's other data (issue #9). On a Mac the ".noindex" keeps
    Spotlight from indexing a million articles; on Windows it goes in the local (not roaming) app data folder."""
    if os.name == "nt":
        return os.path.join(os.environ.get("LOCALAPPDATA") or app_dir(), "DnD 5.5e LLM", "Library")
    return os.path.join(app_dir(), "Library.noindex" if sys.platform == "darwin" else "Library")


def _find_library():
    """Use an explicit override or chosen folder; never auto-discover the former Survival LLM library."""
    if os.environ.get("SURVIVAL_LLM_LIBRARY"):  # explicit override retained for existing installs and tests
        return os.environ["SURVIVAL_LLM_LIBRARY"]
    chosen = chosen_folder("library_dir")
    if chosen:
        return chosen
    return default_library()


LIB = _find_library()
DB_PATH = os.path.join(LIB, "index.sqlite")
TEXT_DIR = os.path.join(LIB, "text")
TOPICS = ("medical", "emergency", "howto", "repair", "encyclopedia", "rules")
# Sources published by a government health/emergency agency, the IFRC or WHO: shown with an "Official" label.
# (Not the UK medicines guide: the NHS terms say an unrefreshed copy must not be presented as the NHS's.)
OFFICIAL_LABEL = {"ready-gov", "cdc-travel", "medlineplus", "military-medicine", "survival-manuals",
                  "first-aid-guides", "usda-canning", "dnd-srd-2024"}

STOPWORDS = set("""a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her here
hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of off on
once only or other our ours ourselves out over own same she should so some such than that the their theirs them
themselves then there these they this those through to too under until up very was we were what when where which
while who whom why will with would you your yours yourself yourselves""".split())


def use_folder(path):
    """Read the library from path from now on (the app moved it, or the person picked another one)."""
    global LIB, DB_PATH, TEXT_DIR
    LIB, DB_PATH, TEXT_DIR = path, os.path.join(path, "index.sqlite"), os.path.join(path, "text")


class Library:
    def __init__(self, path=None):
        path = path or DB_PATH
        # check_same_thread=False only so a library swap can close it from another thread (see app/server.py)
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        try:
            self.db.execute("SELECT 1 FROM sources LIMIT 1")
        except sqlite3.OperationalError:  # e.g. a WAL-mode file on a read-only disk
            self.db = sqlite3.connect(f"file:{path}?immutable=1", uri=True, check_same_thread=False)

    def stats(self):
        """(articles, sources) that are fully indexed."""
        sources, docs = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(docs), 0) FROM sources WHERE done=1").fetchone()
        return docs, sources

    def labels(self):
        """Names of the indexed sources, largest first, for telling the model what it can search."""
        return [r[0] for r in self.db.execute("SELECT label FROM sources WHERE done=1 ORDER BY docs DESC")]

    @staticmethod
    def _is_official(key, edition, source_type, source_sha256):
        if key == "dnd-srd-2024":
            return (edition == "SRD 5.2.1" and source_type == "official_rules"
                    and re.fullmatch(r"[a-f0-9]{64}", source_sha256 or "") is not None)
        return key in OFFICIAL_LABEL

    def _read(self, file_id, offset, length):
        return self._read_bytes(file_id, offset, length).decode("utf-8", "replace")

    def search(self, query, topic=None, limit=8, scores=False, source_id=None):
        """Best passages for a keyword query, at most one per article. scores=True adds each result's ranking
        score (lower is better) and how many of the query's words its passage contains, for merging result lists."""
        words = query_words(query)
        if not words:
            return []
        terms = ['"' + w.replace('"', "") + '"' for w in words]
        hits = []
        for joiner in (" ", " OR "):  # all words first; any word if that finds too little
            source_filter = (" AND rowid IN (SELECT p.id FROM passages p JOIN docs d ON d.id = p.doc_id "
                             "WHERE d.source_id = ?)") if source_id is not None else ""
            params = [joiner.join(terms)]
            if source_id is not None:
                params.append(source_id)
            hits = self.db.execute(
                "SELECT rowid, rank FROM fts WHERE fts MATCH ? AND rank MATCH 'bm25(4.0, 1.0)' "
                f"{source_filter} ORDER BY rank LIMIT 300", params).fetchall()
            if len(hits) >= 3 or len(words) == 1:
                break
        if not hits:
            return []
        rank = dict(hits)
        marks = ",".join("?" * len(rank))
        info = {r[0]: r for r in self.db.execute(
            "SELECT p.id, d.id, d.title, s.label, s.topic, d.file_id, p.offset, p.length, s.key, d.offset, d.length "
            f"FROM passages p JOIN docs d ON d.id = p.doc_id JOIN sources s ON s.id = d.source_id "
            f"WHERE p.id IN ({marks})", list(rank))}
        order = sorted(info, key=lambda pid: rank[pid])
        results, seen_docs, shown = [], set(), set()
        for pid in order:
            r = info[pid]
            if r[1] in seen_docs or (topic and topic != "any" and r[4] != topic):
                continue
            seen_docs.add(r[1])
            body = self._read_bytes(r[5], r[9], r[10]).split(b"\n\n", 1)[-1]  # the article without its title header
            if body in shown:  # the same article under another title (iFixit's guides for each model variant)
                continue
            shown.add(body)
            text = self._read(r[5], r[6], r[7])
            edition, source_type, source_sha256 = self._source_metadata(r[8])
            official = self._is_official(r[8], edition, source_type, source_sha256)
            results.append({"id": pid, "title": r[2], "source": r[3], "official": official,
                            "official_2024": official and r[8] == "dnd-srd-2024",
                            "edition": edition, "source_type": source_type, "snippet": _snippet(text, words)})
            if scores:
                low = f"{r[2]} {text}".lower()
                results[-1].update(score=rank[pid], matched=sum(w[:5] in low for w in words))
            if len(results) >= limit:
                break
        return results

    def read(self, passage_id, max_chars=5000):
        """Article text starting at a passage, about max_chars long."""
        row = self.db.execute(
            "SELECT p.doc_id, d.title, s.label, d.url, d.file_id, s.key FROM passages p JOIN docs d ON d.id = p.doc_id "
            "JOIN sources s ON s.id = d.source_id WHERE p.id=?", (passage_id,)).fetchone()
        if not row:
            return None
        doc_id, title, label, url, file_id, key = row
        edition, source_type, source_sha256 = self._source_metadata(key)
        parts, size, next_id = [], 0, None
        for pid, offset, length in self.db.execute(
                "SELECT id, offset, length FROM passages WHERE doc_id=? AND id>=? ORDER BY id", (doc_id, passage_id)):
            if parts and size + length > max_chars:
                next_id = pid
                break
            parts.append(self._read(file_id, offset, length))
            size += length
        official = self._is_official(key, edition, source_type, source_sha256)
        return {"title": title, "source": label, "url": url, "official": official,
                "official_2024": official and key == "dnd-srd-2024",
                "edition": edition, "source_type": source_type, "text": "\n\n".join(parts), "next_id": next_id}


    def document(self, passage_id):
        """The whole article holding a passage, split into passages so a viewer can mark the cited one."""
        row = self.db.execute(
            "SELECT d.id, d.title, s.label, d.url, d.file_id, d.offset, d.length, s.key FROM passages p "
            "JOIN docs d ON d.id = p.doc_id JOIN sources s ON s.id = d.source_id WHERE p.id=?",
            (passage_id,)).fetchone()
        if not row:
            return None
        doc_id, title, label, url, file_id, start, length, key = row
        edition, source_type, source_sha256 = self._source_metadata(key)
        raw = self._read_bytes(file_id, start, length)
        parts = [{"id": pid, "text": raw[off - start:off - start + n].decode("utf-8", "replace")}
                 for pid, off, n in self.db.execute(
                     "SELECT id, offset, length FROM passages WHERE doc_id=? ORDER BY id", (doc_id,))]
        official = self._is_official(key, edition, source_type, source_sha256)
        return {"doc_id": doc_id, "title": title, "source": label, "url": url, "official": official,
                "official_2024": official and key == "dnd-srd-2024",
                "edition": edition, "source_type": source_type, "license": self.license(key),
                "focus": passage_id, "parts": parts}

    def _source_metadata(self, key):
        """Return source metadata when present, while remaining compatible with older and MyFiles indexes."""
        try:
            row = self.db.execute(
                "SELECT edition, source_type, source_sha256 FROM sources WHERE key=?", (key,)).fetchone()
        except sqlite3.OperationalError:
            return "", "", ""
        return (row[0] or "", row[1] or "", row[2] or "") if row else ("", "", "")

    def license(self, key):
        """The source's license line, from libraries built since licenses were kept ('' before that)."""
        try:
            row = self.db.execute("SELECT license FROM sources WHERE key=?", (key,)).fetchone()
        except sqlite3.OperationalError:  # no license column yet
            return ""
        return (row and row[0]) or ""

    def _read_bytes(self, file_id, offset, length):
        (path,) = self.db.execute("SELECT path FROM files WHERE id=?", (file_id,)).fetchone()
        with open(os.path.join(TEXT_DIR, path), "rb") as f:
            f.seek(offset)
            return f.read(length)


class OfficialRulesLibrary:
    """A view of the SRD source with the expected metadata, for campaign chats."""

    def __init__(self, library, source_id, label, docs):
        self.library, self.source_id, self.label, self.docs = library, source_id, label, docs

    @classmethod
    def open(cls, library):
        try:
            row = library.db.execute(
                "SELECT id, label, docs, edition, source_type, source_sha256 FROM sources "
                "WHERE key=? AND done=1 AND docs>0", ("dnd-srd-2024",)).fetchone()
        except sqlite3.OperationalError:  # Older indexes do not have SRD metadata.
            return None
        if not row or not Library._is_official("dnd-srd-2024", *row[3:]):
            return None
        return cls(library, row[0], row[1], row[2])

    def stats(self):
        return self.docs, 1

    def labels(self):
        return [self.label]

    def search(self, query, topic=None, limit=8):
        return self.library.search(query, topic=topic, limit=limit, source_id=self.source_id)

    def _contains(self, passage_id):
        return self.library.db.execute(
            "SELECT 1 FROM passages p JOIN docs d ON d.id=p.doc_id WHERE p.id=? AND d.source_id=?",
            (passage_id, self.source_id)).fetchone() is not None

    def read(self, passage_id, max_chars=5000):
        return self.library.read(passage_id, max_chars) if self._contains(passage_id) else None

    def document(self, passage_id):
        return self.library.document(passage_id) if self._contains(passage_id) else None


def query_words(query):
    """The words of a query worth searching for."""
    return [w for w in re.findall(r"[\w']+", query.lower()) if w not in STOPWORDS and len(w) > 1][:12]


def _snippet(text, words, width=360):
    flat = " ".join(line.lstrip("#").strip() for line in text.splitlines() if line.strip())
    low = flat.lower()
    hits = [low.find(w) for w in words if low.find(w) >= 0]
    start = max(0, min(hits) - 80) if hits else 0
    out = flat[start:start + width]
    return ("..." if start else "") + out + ("..." if start + width < len(flat) else "")
