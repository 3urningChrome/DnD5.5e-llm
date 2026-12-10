"""Local SQLite campaign storage.

Roles and player actor names control what this API returns; they are not
authentication or encryption. Any local caller can claim any role or actor.
Use one CampaignStore per thread. All identifiers are opaque strings. Record
data must be a JSON object; record kinds are ``entity``, ``session``, and
``house_rule``, and visibility is ``dm`` or ``player`` (visible to both).

Exports are JSON-compatible dictionaries. A DM export is a restorable backup,
including proposal history and deleted-record revisions; a player export
contains player-visible live records and, when an actor is supplied, that
actor's eligible proposals and their necessary player-visible tombstones.
Import always creates a new campaign, preserving record and proposal IDs.
"""

import json
import sqlite3
import uuid


class ConflictError(ValueError):
    """A proposal no longer matches the record revision it was based on."""


def _id():
    return uuid.uuid4().hex


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _role(role):
    if role not in ("dm", "player"):
        raise ValueError("role must be 'dm' or 'player'")


def _dm(role):
    _role(role)
    if role != "dm":
        raise ValueError("DM role required")


def _actor(role, actor):
    _role(role)
    if role == "player":
        _text(actor, "actor")
    elif actor is not None:
        raise ValueError("actor is only used for player proposals")


def _player_session(content):
    return content["kind"] == "session" and content["visibility"] == "player"


def tidy_eligible(record):
    data = record["data"]
    return (set(data) <= {"notes", "origin"} and isinstance(data.get("notes"), str)
            and bool(data["notes"].strip()) and ("origin" not in data or isinstance(data["origin"], str)))


def _record(kind, title, data, visibility):
    if kind not in ("entity", "session", "house_rule"):
        raise ValueError("invalid record kind")
    _text(title, "title")
    if visibility not in ("dm", "player"):
        raise ValueError("invalid visibility")
    if not isinstance(data, dict):
        raise ValueError("data must be a JSON object")
    try:
        # Round-trip both validates and makes an independent JSON-only copy.
        data = json.loads(json.dumps(data, allow_nan=False))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("data must be JSON serializable") from exc
    return {"kind": kind, "title": title, "data": data, "visibility": visibility}


def _dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


class CampaignStore:
    """Persistent campaign store with DM and local player-view workflows."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY, name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS records (
                campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                id TEXT NOT NULL, revision INTEGER NOT NULL, deleted INTEGER NOT NULL,
                content TEXT NOT NULL, PRIMARY KEY (campaign_id, id)
            );
            CREATE TABLE IF NOT EXISTS proposals (
                campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                id TEXT NOT NULL, record_id TEXT NOT NULL, operation TEXT NOT NULL,
                base_revision INTEGER NOT NULL, before_content TEXT, after_content TEXT,
                status TEXT NOT NULL, applied_revision INTEGER,
                owner_role TEXT NOT NULL DEFAULT 'dm', owner_id TEXT,
                PRIMARY KEY (campaign_id, id),
                FOREIGN KEY (campaign_id, record_id) REFERENCES records(campaign_id, id)
                    DEFERRABLE INITIALLY DEFERRED
            );
        """)
        # Serialize migration because the HTTP server opens one connection per request.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise ValueError("campaign database version is newer than this application")
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(proposals)")}
            if "owner_role" not in columns:
                self.db.execute("ALTER TABLE proposals ADD COLUMN owner_role TEXT NOT NULL DEFAULT 'dm'")
            if "owner_id" not in columns:
                self.db.execute("ALTER TABLE proposals ADD COLUMN owner_id TEXT")
            self.db.execute("PRAGMA user_version=1")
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

    def create_campaign(self, name, *, role):
        _dm(role)
        _text(name, "name")
        campaign_id = _id()
        self.db.execute("INSERT INTO campaigns VALUES (?, ?)", (campaign_id, name))
        return {"id": campaign_id, "name": name}

    def list_campaigns(self, *, role):
        _role(role)
        return [dict(row) for row in self.db.execute("SELECT id, name FROM campaigns ORDER BY name, id")]

    def _row(self, campaign_id, record_id):
        _text(record_id, "record_id")
        row = self.db.execute("SELECT * FROM records WHERE campaign_id=? AND id=?",
                              (campaign_id, record_id)).fetchone()
        if row is None:
            raise LookupError("record not found")
        return row

    @staticmethod
    def _public_record(row):
        return {"id": row["id"], "revision": row["revision"], **json.loads(row["content"])}

    def _writable_row(self, campaign_id, record_id, role):
        row = self._row(campaign_id, record_id)
        if row["deleted"] or (role == "player" and not _player_session(json.loads(row["content"]))):
            raise LookupError("record not found")
        return row

    def get_record(self, campaign_id, record_id, *, role):
        _role(role)
        self._campaign(campaign_id)
        row = self._row(campaign_id, record_id)
        if row["deleted"] or (role == "player" and json.loads(row["content"])["visibility"] != "player"):
            raise LookupError("record not found")
        return self._public_record(row)

    def list_records(self, campaign_id, *, role, kind=None, query=None):
        _role(role)
        self._campaign(campaign_id)
        if kind is not None and kind not in ("entity", "session", "house_rule"):
            raise ValueError("invalid record kind")
        if query is not None and not isinstance(query, str):
            raise ValueError("query must be a string")
        results = []
        rows = self.db.execute("SELECT * FROM records WHERE campaign_id=? AND deleted=0 ORDER BY id",
                               (campaign_id,))
        for row in rows:
            record = self._public_record(row)
            if role == "player" and record["visibility"] != "player":
                continue
            if kind is not None and record["kind"] != kind:
                continue
            if query is not None and query.casefold() not in (
                    record["title"] + " " + _dump(record["data"])).casefold():
                continue
            results.append(record)
        return results

    def create_record(self, campaign_id, kind, title, data, visibility, *, role):
        _role(role)
        content = _record(kind, title, data, visibility)
        if role == "player" and not _player_session(content):
            raise ValueError("players may only write player-visible session records")
        def action():
            self._campaign(campaign_id)
            record_id = _id()
            self.db.execute("INSERT INTO records VALUES (?, ?, 1, 0, ?)",
                            (campaign_id, record_id, _dump(content)))
            return self.get_record(campaign_id, record_id, role="dm")
        return self._transaction(action)

    def update_record(self, campaign_id, record_id, kind, title, data, visibility, *, role):
        _role(role)
        content = _record(kind, title, data, visibility)
        if role == "player" and not _player_session(content):
            raise ValueError("players may only write player-visible session records")
        def action():
            self._campaign(campaign_id)
            self._writable_row(campaign_id, record_id, role)
            self.db.execute("UPDATE records SET revision=revision+1, content=? WHERE campaign_id=? AND id=?",
                            (_dump(content), campaign_id, record_id))
            return self.get_record(campaign_id, record_id, role="dm")
        return self._transaction(action)

    def delete_record(self, campaign_id, record_id, *, role):
        _role(role)
        def action():
            self._campaign(campaign_id)
            self._writable_row(campaign_id, record_id, role)
            self.db.execute("UPDATE records SET revision=revision+1, deleted=1 WHERE campaign_id=? AND id=?",
                            (campaign_id, record_id))
        self._transaction(action)

    def apply_tidy(self, campaign_id, groups, *, role, actor=None):
        """Apply reviewed merges atomically, recording each change for undo."""
        _actor(role, actor)
        if not isinstance(groups, list) or not groups:
            raise ValueError("Select at least one tidy suggestion.")

        def action():
            self._campaign(campaign_id)
            changes, seen = [], set()
            for group in groups:
                if not isinstance(group, dict) or not isinstance(group.get("sources"), list) or len(group["sources"]) < 2:
                    raise ValueError("Invalid tidy suggestion.")
                rows = []
                for source in group["sources"]:
                    if not isinstance(source, dict) or not isinstance(source.get("id"), str) or type(source.get("revision")) is not int:
                        raise ValueError("Invalid tidy source.")
                    if source["id"] in seen:
                        raise ValueError("A record may only be used once.")
                    seen.add(source["id"])
                    try:
                        row = self._writable_row(campaign_id, source["id"], role)
                    except LookupError as exc:
                        raise ConflictError("A source record is no longer available.") from exc
                    if row["revision"] != source["revision"]:
                        raise ConflictError("A source record changed since the tidy preview.")
                    record = self._public_record(row)
                    if not tidy_eligible(record):
                        raise ValueError("A source record cannot be tidied.")
                    rows.append((row, record))
                first = rows[0][1]
                if any((r["kind"], r["visibility"], r["data"].get("origin")) !=
                       (first["kind"], first["visibility"], first["data"].get("origin")) for _, r in rows):
                    raise ValueError("Tidy sources must have matching type, visibility and origin.")
                title, notes = group.get("title"), group.get("notes")
                if not isinstance(title, str) or not title.strip() or len(title) > 200 or not isinstance(
                        notes, str) or not notes.strip() or len(notes) > 10000:
                    raise ValueError("Invalid consolidated title or notes.")
                data = {**first["data"], "notes": notes.strip()}
                after = _record(first["kind"], title.strip(), data, first["visibility"])
                changes.append((rows, after))
            for rows, after in changes:
                for index, (row, _) in enumerate(rows):
                    operation = "update" if index == 0 else "delete"
                    content = _dump(after) if index == 0 else row["content"]
                    revision = row["revision"] + 1
                    self.db.execute("UPDATE records SET revision=?, deleted=?, content=? WHERE campaign_id=? AND id=?",
                                    (revision, int(index != 0), content, campaign_id, row["id"]))
                    self.db.execute("""INSERT INTO proposals
                        (campaign_id, id, record_id, operation, base_revision, before_content, after_content,
                         status, applied_revision, owner_role, owner_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?, ?)""",
                                    (campaign_id, _id(), row["id"], operation, row["revision"], row["content"],
                                     _dump(after) if index == 0 else None, revision, role, actor))
            return {"merged": len(changes)}
        return self._transaction(action)

    def propose_change(self, campaign_id, operation, *, role, actor=None, record_id=None,
                       kind=None, title=None, data=None, visibility=None):
        """Create a pending create/update/delete proposal without changing live records."""
        _actor(role, actor)
        if operation not in ("create", "update", "delete"):
            raise ValueError("invalid proposal operation")
        if operation == "create" and record_id is not None:
            raise ValueError("create proposal cannot specify record_id")
        if operation == "delete":
            if any(value is not None for value in (kind, title, data, visibility)):
                raise ValueError("delete proposal cannot specify content")
            after = None
        else:
            after = _record(kind, title, data, visibility)
            if role == "player" and not _player_session(after):
                raise ValueError("players may only propose player-visible session records")
        def action():
            self._campaign(campaign_id)
            if operation == "create":
                target = _id()
                base, before = 0, None
                # Reserve the ID as a tombstone; it is not visible to record readers.
                self.db.execute("INSERT INTO records VALUES (?, ?, 0, 1, ?)",
                                (campaign_id, target, _dump(after)))
            else:
                target = _text(record_id, "record_id")
                row = self._writable_row(campaign_id, target, role)
                base, before = row["revision"], row["content"]
            proposal_id = _id()
            self.db.execute("""INSERT INTO proposals
                (campaign_id, id, record_id, operation, base_revision, before_content, after_content,
                 status, applied_revision, owner_role, owner_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?)""",
                            (campaign_id, proposal_id, target, operation, base, before,
                             _dump(after) if after is not None else None, role, actor))
            return self.get_proposal(campaign_id, proposal_id, role=role, actor=actor)
        return self._transaction(action)

    @staticmethod
    def _public_proposal(row):
        return {"id": row["id"], "record_id": row["record_id"], "operation": row["operation"],
                "base_revision": row["base_revision"], "before": json.loads(row["before_content"])
                if row["before_content"] is not None else None,
                "after": json.loads(row["after_content"]) if row["after_content"] is not None else None,
                "status": row["status"], "applied_revision": row["applied_revision"],
                "owner_role": row["owner_role"], "owner_id": row["owner_id"]}

    def _proposal(self, campaign_id, proposal_id):
        _text(proposal_id, "proposal_id")
        row = self.db.execute("SELECT * FROM proposals WHERE campaign_id=? AND id=?",
                              (campaign_id, proposal_id)).fetchone()
        if row is None:
            raise LookupError("proposal not found")
        return row

    def _proposal_visible(self, proposal, role, actor):
        if role == "dm":
            return True
        if proposal["owner_role"] != "player" or proposal["owner_id"] != actor:
            return False
        row = self._row(proposal["campaign_id"], proposal["record_id"])
        return _player_session(json.loads(row["content"]))

    def _accessible_proposal(self, campaign_id, proposal_id, role, actor):
        proposal = self._proposal(campaign_id, proposal_id)
        if not self._proposal_visible(proposal, role, actor):
            raise LookupError("proposal not found")
        return proposal

    def get_proposal(self, campaign_id, proposal_id, *, role, actor=None):
        _actor(role, actor)
        self._campaign(campaign_id)
        return self._public_proposal(self._accessible_proposal(campaign_id, proposal_id, role, actor))

    def list_proposals(self, campaign_id, *, role, actor=None):
        _actor(role, actor)
        self._campaign(campaign_id)
        return [self._public_proposal(row) for row in self.db.execute(
            "SELECT * FROM proposals WHERE campaign_id=? ORDER BY rowid", (campaign_id,))
                if self._proposal_visible(row, role, actor)]

    def review_proposal(self, campaign_id, proposal_id, decision, *, role, actor=None):
        """Approve or reject a pending proposal; approval checks its base revision."""
        _actor(role, actor)
        if decision not in ("approve", "reject"):
            raise ValueError("decision must be 'approve' or 'reject'")
        def action():
            self._campaign(campaign_id)
            proposal = self._accessible_proposal(campaign_id, proposal_id, role, actor)
            if proposal["status"] != "pending":
                raise ConflictError("proposal is not pending")
            if decision == "reject":
                self.db.execute("UPDATE proposals SET status='rejected' WHERE campaign_id=? AND id=?",
                                (campaign_id, proposal_id))
            else:
                row = self._row(campaign_id, proposal["record_id"])
                if row["revision"] != proposal["base_revision"] or bool(row["deleted"]) != (
                        proposal["operation"] == "create"):
                    raise ConflictError("record changed since proposal")
                revision = row["revision"] + 1
                content = proposal["after_content"] if proposal["after_content"] is not None else row["content"]
                self.db.execute("UPDATE records SET revision=?, deleted=?, content=? WHERE campaign_id=? AND id=?",
                                (revision, int(proposal["operation"] == "delete"), content,
                                 campaign_id, proposal["record_id"]))
                self.db.execute("UPDATE proposals SET status='approved', applied_revision=? WHERE campaign_id=? AND id=?",
                                (revision, campaign_id, proposal_id))
            return self.get_proposal(campaign_id, proposal_id, role=role, actor=actor)
        return self._transaction(action)

    def undo_proposal(self, campaign_id, proposal_id, *, role, actor=None):
        """Undo an approved proposal only if its applied revision is still current."""
        _actor(role, actor)
        def action():
            self._campaign(campaign_id)
            proposal = self._accessible_proposal(campaign_id, proposal_id, role, actor)
            if proposal["status"] != "approved":
                raise ConflictError("proposal is not approved")
            row = self._row(campaign_id, proposal["record_id"])
            if row["revision"] != proposal["applied_revision"]:
                raise ConflictError("record changed since approval")
            content = proposal["before_content"] if proposal["before_content"] is not None else row["content"]
            self.db.execute("UPDATE records SET revision=revision+1, deleted=?, content=? WHERE campaign_id=? AND id=?",
                            (int(proposal["operation"] == "create"), content, campaign_id, proposal["record_id"]))
            self.db.execute("UPDATE proposals SET status='undone' WHERE campaign_id=? AND id=?",
                            (campaign_id, proposal_id))
            return self.get_proposal(campaign_id, proposal_id, role=role, actor=actor)
        return self._transaction(action)

    def export_campaign(self, campaign_id, *, role, actor=None):
        """Return a consistent, JSON-serializable DM backup or filtered player export."""
        _role(role)
        if actor is not None:
            _actor(role, actor)
        def action():
            campaign = self._campaign(campaign_id)
            if role == "dm":
                proposals = self.list_proposals(campaign_id, role="dm")
            elif actor is not None:
                proposals = self.list_proposals(campaign_id, role="player", actor=actor)
            else:
                proposals = []
            proposal_records = {proposal["record_id"] for proposal in proposals}
            rows = self.db.execute("SELECT * FROM records WHERE campaign_id=? ORDER BY id",
                                   (campaign_id,)).fetchall()
            records = []
            for row in rows:
                content = json.loads(row["content"])
                if role == "player" and (content["visibility"] != "player" or
                                         (row["deleted"] and row["id"] not in proposal_records)):
                    continue
                records.append({"id": row["id"], "revision": row["revision"],
                                "deleted": bool(row["deleted"]), "content": content})
            return {"format": "campaign-v1", "name": campaign["name"], "records": records,
                    "proposals": proposals}
        return self._transaction(action)

    def import_campaign(self, backup, *, role, name=None):
        """Import an export into a new campaign; invalid backups roll back completely."""
        _dm(role)
        if not isinstance(backup, dict) or backup.get("format") != "campaign-v1":
            raise ValueError("invalid campaign backup format")
        name = _text(name if name is not None else backup.get("name"), "name")
        records, proposals = backup.get("records"), backup.get("proposals")
        if not isinstance(records, list) or not isinstance(proposals, list):
            raise ValueError("invalid campaign backup lists")
        def content(value):
            if not isinstance(value, dict) or set(value) != {"kind", "title", "data", "visibility"}:
                raise ValueError("invalid record content")
            return _record(value["kind"], value["title"], value["data"], value["visibility"])
        def action():
            campaign_id = _id()
            self.db.execute("INSERT INTO campaigns VALUES (?, ?)", (campaign_id, name))
            seen = set()
            for rec in records:
                if not isinstance(rec, dict) or set(rec) != {"id", "revision", "deleted", "content"}:
                    raise ValueError("invalid backup record")
                rid = _text(rec["id"], "record id")
                revision, deleted = rec["revision"], rec["deleted"]
                if (rid in seen or type(revision) is not int or revision < 0 or
                        type(deleted) is not bool or (revision == 0 and not deleted)):
                    raise ValueError("invalid backup record revision or id")
                seen.add(rid)
                self.db.execute("INSERT INTO records VALUES (?, ?, ?, ?, ?)",
                                (campaign_id, rid, revision, int(deleted), _dump(content(rec["content"]))))
            proposal_ids = set()
            for p in proposals:
                keys = {"id", "record_id", "operation", "base_revision", "before", "after",
                        "status", "applied_revision"}
                if not isinstance(p, dict) or set(p) not in (keys, keys | {"owner_role", "owner_id"}):
                    raise ValueError("invalid backup proposal")
                pid = _text(p["id"], "proposal id")
                rid = _text(p["record_id"], "record id")
                operation, status, base, applied = p["operation"], p["status"], p["base_revision"], p["applied_revision"]
                owner_role, owner_id = p.get("owner_role", "dm"), p.get("owner_id")
                if (pid in proposal_ids or rid not in seen or operation not in ("create", "update", "delete")
                        or status not in ("pending", "rejected", "approved", "undone")
                        or owner_role not in ("dm", "player")
                        or (owner_role == "dm" and owner_id is not None)
                        or (owner_role == "player" and
                            (not isinstance(owner_id, str) or not owner_id.strip()))
                        or type(base) is not int or base < 0
                        or (status in ("approved", "undone") and
                            (type(applied) is not int or applied != base + 1))
                        or (status in ("pending", "rejected") and applied is not None)
                        or (operation == "create" and (base != 0 or p["before"] is not None))
                        or (operation != "create" and (base < 1 or p["before"] is None))
                        or (operation == "delete") != (p["after"] is None)):
                    raise ValueError("invalid backup proposal state")
                before_content = content(p["before"]) if p["before"] is not None else None
                after_content = content(p["after"]) if p["after"] is not None else None
                if owner_role == "player" and any(
                        value is not None and not _player_session(value)
                        for value in (before_content, after_content)):
                    raise ValueError("invalid player proposal content")
                before = _dump(before_content) if before_content is not None else None
                after = _dump(after_content) if after_content is not None else None
                proposal_ids.add(pid)
                self.db.execute("""INSERT INTO proposals
                    (campaign_id, id, record_id, operation, base_revision, before_content, after_content,
                     status, applied_revision, owner_role, owner_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (campaign_id, pid, rid, operation, base, before, after, status, applied,
                                 owner_role, owner_id))
            return {"id": campaign_id, "name": name}
        return self._transaction(action)
