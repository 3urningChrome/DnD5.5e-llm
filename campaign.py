"""Local SQLite campaign storage.

A campaign has one AI-maintained note per category (people, places, ...) and any
number of free-form human notes. Exports are JSON-compatible dictionaries;
import always creates a new campaign.
"""

import json
import sqlite3
import uuid

CATEGORIES = {
    "people": "People",
    "places": "Places & countries",
    "factions": "Factions & organisations",
    "items": "Items",
    "events": "Events & session log",
    "plot": "Plot threads",
    "house_rules": "House rules",
}
MAX_CATEGORY = 20000
MAX_HUMAN = 20000
VERSION = 2


def _id():
    return uuid.uuid4().hex


def _text(value, label, limit=None):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    if limit and len(value) > limit:
        raise ValueError(f"{label} is too long")
    return value


def _category(category):
    if category not in CATEGORIES:
        raise ValueError("invalid category")
    return category


class CampaignStore:
    """Persistent campaign store. Use one CampaignStore per thread."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY, name TEXT NOT NULL
            );
        """)
        # Serialize migration because the HTTP server opens one connection per request.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > VERSION:
                raise ValueError("campaign database version is newer than this application")
            if version < VERSION:
                # The old record/proposal model is intentionally discarded, not migrated.
                self.db.execute("DROP TABLE IF EXISTS proposals")
                self.db.execute("DROP TABLE IF EXISTS records")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS category_notes (
                    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                    category TEXT NOT NULL, content TEXT NOT NULL,
                    PRIMARY KEY (campaign_id, category)
                )""")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS human_notes (
                    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                    id TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY (campaign_id, id)
                )""")
            self.db.execute(f"PRAGMA user_version={VERSION}")
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _transaction(self, function):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            result = function()
            self.db.execute("COMMIT")
            return result
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def _campaign(self, campaign_id):
        _text(campaign_id, "campaign_id")
        row = self.db.execute("SELECT id, name FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if row is None:
            raise LookupError("campaign not found")
        return dict(row)

    def create_campaign(self, name):
        _text(name, "name", 200)
        campaign_id = _id()
        self.db.execute("INSERT INTO campaigns VALUES (?, ?)", (campaign_id, name))
        return {"id": campaign_id, "name": name}

    def list_campaigns(self):
        return [dict(row) for row in self.db.execute("SELECT id, name FROM campaigns ORDER BY name, id")]

    def get_notes(self, campaign_id):
        """All notes: {"categories": {key: text}, "human": [{"id", "title", "body"}]}."""
        self._campaign(campaign_id)
        categories = {key: "" for key in CATEGORIES}
        for row in self.db.execute("SELECT category, content FROM category_notes WHERE campaign_id=?",
                                   (campaign_id,)):
            categories[row["category"]] = row["content"]
        human = [dict(row) for row in self.db.execute(
            "SELECT id, title, body FROM human_notes WHERE campaign_id=? ORDER BY rowid", (campaign_id,))]
        return {"categories": categories, "human": human}

    def set_category(self, campaign_id, category, content):
        """Replace a category note (an empty string clears it)."""
        _category(category)
        if not isinstance(content, str) or len(content) > MAX_CATEGORY:
            raise ValueError("invalid category note")
        content = content.strip()

        def action():
            self._campaign(campaign_id)
            if content:
                self.db.execute("INSERT OR REPLACE INTO category_notes VALUES (?, ?, ?)",
                                (campaign_id, category, content))
            else:
                self.db.execute("DELETE FROM category_notes WHERE campaign_id=? AND category=?",
                                (campaign_id, category))
            return {"category": category, "content": content}
        return self._transaction(action)

    def append_category(self, campaign_id, category, text):
        """Add a line of text to the end of a category note."""
        _category(category)
        _text(text, "text", MAX_CATEGORY)

        def action():
            self._campaign(campaign_id)
            row = self.db.execute("SELECT content FROM category_notes WHERE campaign_id=? AND category=?",
                                  (campaign_id, category)).fetchone()
            content = (row["content"] + "\n" if row else "") + text.strip()
            if len(content) > MAX_CATEGORY:
                raise ValueError("This category note is full; tidy it up first.")
            self.db.execute("INSERT OR REPLACE INTO category_notes VALUES (?, ?, ?)",
                            (campaign_id, category, content))
            return {"category": category, "content": content}
        return self._transaction(action)

    def create_human(self, campaign_id, title, body):
        _text(title, "title", 200)
        if not isinstance(body, str) or len(body) > MAX_HUMAN:
            raise ValueError("invalid note body")

        def action():
            self._campaign(campaign_id)
            note_id = _id()
            self.db.execute("INSERT INTO human_notes VALUES (?, ?, ?, ?)", (campaign_id, note_id, title, body))
            return {"id": note_id, "title": title, "body": body}
        return self._transaction(action)

    def update_human(self, campaign_id, note_id, title, body):
        _text(title, "title", 200)
        if not isinstance(body, str) or len(body) > MAX_HUMAN:
            raise ValueError("invalid note body")

        def action():
            self._campaign(campaign_id)
            cursor = self.db.execute("UPDATE human_notes SET title=?, body=? WHERE campaign_id=? AND id=?",
                                     (title, body, campaign_id, note_id))
            if not cursor.rowcount:
                raise LookupError("note not found")
            return {"id": note_id, "title": title, "body": body}
        return self._transaction(action)

    def delete_human(self, campaign_id, note_id):
        def action():
            self._campaign(campaign_id)
            cursor = self.db.execute("DELETE FROM human_notes WHERE campaign_id=? AND id=?",
                                     (campaign_id, note_id))
            if not cursor.rowcount:
                raise LookupError("note not found")
        self._transaction(action)

    def export_campaign(self, campaign_id):
        campaign = self._campaign(campaign_id)
        return {"version": VERSION, "name": campaign["name"], **self.get_notes(campaign_id)}

    def import_campaign(self, backup, name=None):
        """Create a new campaign from an export."""
        if (not isinstance(backup, dict) or backup.get("version") != VERSION
                or not isinstance(backup.get("categories"), dict) or not isinstance(backup.get("human"), list)):
            raise ValueError("invalid campaign backup")
        name = name or backup.get("name")
        _text(name, "name", 200)
        categories = {}
        for key, content in backup["categories"].items():
            _category(key)
            if not isinstance(content, str) or len(content) > MAX_CATEGORY:
                raise ValueError("invalid campaign backup")
            if content.strip():
                categories[key] = content.strip()
        human = []
        for note in backup["human"]:
            if (not isinstance(note, dict) or not isinstance(note.get("title"), str)
                    or not note["title"].strip() or len(note["title"]) > 200
                    or not isinstance(note.get("body"), str) or len(note["body"]) > MAX_HUMAN):
                raise ValueError("invalid campaign backup")
            human.append((note["title"], note["body"]))

        def action():
            campaign_id = _id()
            self.db.execute("INSERT INTO campaigns VALUES (?, ?)", (campaign_id, name))
            for key, content in categories.items():
                self.db.execute("INSERT INTO category_notes VALUES (?, ?, ?)", (campaign_id, key, content))
            for title, body in human:
                self.db.execute("INSERT INTO human_notes VALUES (?, ?, ?, ?)", (campaign_id, _id(), title, body))
            return {"id": campaign_id, "name": name}
        return self._transaction(action)
