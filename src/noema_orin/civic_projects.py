"""Bounded public-need evidence in an existing scoped WorldMap connection.

Advisory Controller-local records only. Callers authenticate observations and
normalize settled receipts. No command, reservation or world authority lives here.
"""
from contextlib import contextmanager
import hashlib
import json
import re
import sqlite3

_ROLES = frozenset({"founder", "surveyor", "custodian", "quartermaster", "archivist", "speaker"})
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}\Z")
_SCOPE = re.compile(r"[0-9a-f]{64}\Z")
_MAX_SCOPE_RECEIPTS = 2048
_RECEIPT_KEYS = frozenset({"label", "status", "settled", "scope", "receipt_id", "target_id", "action",
                           "before_sequence", "after_sequence", "before_condition", "after_condition"})


def _identifier(value):
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def _integer(value, maximum=2**63 - 10001):
    return type(value) is int and 0 <= value <= maximum


def _hash(parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


class SharedProjects:
    """At most 64 projects and 2048 durable single-use receipt hashes per scope.

    Receipt capacity fails closed rather than evicting replay protection. Existing
    per-project receipt hashes are migrated, but already deleted legacy evidence
    cannot be reconstructed. The caller still owns receipt authentication.

    A valid hash is not authentication. The caller must derive it from verified
    PersistenceScope and supply its existing physical scoped map connection.
    This object never closes the caller's DB or changes its connection settings.
    """
    def __init__(self, db: sqlite3.Connection, *, scope: str, ttl: int = 128):
        if not isinstance(scope, str) or not _SCOPE.fullmatch(scope):
            raise ValueError("explicit verified shared scope hash required")
        if not _integer(ttl, 10000) or ttl < 1:
            raise ValueError("invalid project TTL")
        self.db, self.scope, self.ttl = db, scope, ttl
        with self._transaction():
            db.execute("CREATE TABLE IF NOT EXISTS civic_projects_v1 (scope TEXT NOT NULL, project_id TEXT NOT NULL, "
                       "sequence INTEGER NOT NULL, expires INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(scope,project_id))")
            db.execute("CREATE TABLE IF NOT EXISTS civic_project_clock_v1 (scope TEXT PRIMARY KEY, sequence INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS civic_receipt_fence_v1 (scope TEXT NOT NULL, "
                       "receipt TEXT NOT NULL, project_id TEXT NOT NULL, PRIMARY KEY(scope,receipt))")
            # Upgrade only surviving legacy evidence. BEGIN IMMEDIATE serializes
            # migration and admission across independent compatible actors.
            for project_id, body in db.execute(
                    "SELECT project_id,body FROM civic_projects_v1 WHERE scope=?", (scope,)).fetchall():
                for receipt in json.loads(body)["receipts"]:
                    db.execute("INSERT OR IGNORE INTO civic_receipt_fence_v1 VALUES (?,?,?)",
                               (scope, receipt, project_id))

    @contextmanager
    def _transaction(self):
        if self.db.in_transaction:
            raise ValueError("caller transaction must remain untouched")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _clock(self):
        row = self.db.execute("SELECT sequence FROM civic_project_clock_v1 WHERE scope=?", (self.scope,)).fetchone()
        return row[0] if row else 0

    def _advance(self, sequence):
        self.db.execute("INSERT INTO civic_project_clock_v1 VALUES (?,?) ON CONFLICT(scope) DO UPDATE SET "
                        "sequence=max(sequence,excluded.sequence)", (self.scope, sequence))
        self.db.execute("DELETE FROM civic_projects_v1 WHERE scope=? AND expires<?", (self.scope, self._clock()))

    def _row(self, project_id):
        row = self.db.execute("SELECT body FROM civic_projects_v1 WHERE scope=? AND project_id=?",
                              (self.scope, project_id)).fetchone()
        return json.loads(row[0]) if row else None

    def _save(self, row):
        self.db.execute("INSERT INTO civic_projects_v1 VALUES (?,?,?,?,?) ON CONFLICT(scope,project_id) DO UPDATE SET "
                        "sequence=excluded.sequence, expires=excluded.expires, body=excluded.body",
                        (self.scope, row["project_id"], row["sequence"], row["sequence"] + self.ttl,
                         json.dumps(row, sort_keys=True, separators=(",", ":"))))
        self.db.execute("DELETE FROM civic_projects_v1 WHERE scope=? AND project_id IN "
                        "(SELECT project_id FROM civic_projects_v1 WHERE scope=? ORDER BY sequence DESC,project_id LIMIT -1 OFFSET 64)",
                        (self.scope, self.scope))

    def observe(self, canonical: dict, role: str) -> int:
        """Record only explicit infrastructure condition and material-block evidence.

        Healthy first sightings create no need. Later restoration is observation
        progress, never proof of any actor's accepted contribution.
        """
        if not isinstance(role, str) or role not in _ROLES or not isinstance(canonical, dict) or not _integer(canonical.get("sequence")):
            return 0
        sequence = canonical["sequence"]
        location = canonical.get("location")
        if not isinstance(location, dict) or not _identifier(location.get("room_id")):
            return 0
        entities = location.get("entities", [])
        if not isinstance(entities, list):
            return 0
        affordances = canonical.get("affordances", [])
        if not isinstance(affordances, list):
            affordances = []
        changed = 0
        with self._transaction():
            if sequence < self._clock():
                return 0
            self._advance(sequence)
            for entity in entities[:256]:
                if not isinstance(entity, dict):
                    continue
                target = _identifier(entity.get("entity_id"))
                kind = entity.get("entity_type")
                condition = entity.get("condition")
                if not target or kind != "INFRASTRUCTURE" or not _integer(condition, 100):
                    continue
                project_id = _hash(["civic.project.v1", self.scope, target])
                row = self._row(project_id)
                if row is None:
                    if condition == 100:
                        continue
                    row = {"project_id": project_id, "target_id": target, "room_id": location["room_id"],
                           "need_sequence": sequence, "sequence": sequence, "condition": condition,
                           "status": "active", "roles": [], "receipts": {}, "contributions": 0,
                           "materials_required": False}
                if sequence < row["sequence"]:
                    continue
                # Equal-sequence contradictory observations never overwrite evidence.
                if sequence == row["sequence"] and (condition != row["condition"]
                                                       or location["room_id"] != row["room_id"]):
                    continue
                if condition < row["condition"]:
                    row["need_sequence"] = sequence
                    row["status"] = "active"
                elif condition == 100 and row["status"] != "completed":
                    row["status"] = "restored_observed"
                row.update(sequence=sequence, condition=condition, room_id=location["room_id"])
                row["roles"] = sorted(set(row["roles"]) | {role})
                matching = [a for a in affordances[:256] if isinstance(a, dict)
                            and a.get("action") == "REPAIR" and a.get("target_id") == target]
                if matching:
                    row["materials_required"] = any(a.get("available") is False and a.get("reason") in
                        ("INSUFFICIENT_MATERIALS", "MATERIALS_REQUIRED", "materials") for a in matching)
                self._save(row)
                changed += 1
        return changed

    def record_outcome(self, project_id: str, role: str, receipt_evidence: dict) -> bool:
        """Accept only bounded normalized, settled original-target benefit evidence.

        Raw receipts, observations alone, unknown/rejected responses and predictions
        are not accepted. The root journal owns exact receipt authentication.
        """
        e = receipt_evidence
        if (not isinstance(role, str) or role not in _ROLES or not isinstance(project_id, str)
                or not isinstance(e, dict) or set(e) != _RECEIPT_KEYS
                or e["label"] != "OBSERVED" or e["status"] != "accepted" or e["settled"] is not True
                or e["scope"] != self.scope or not _identifier(e["receipt_id"])
                or not _identifier(e["target_id"]) or e["action"] != "REPAIR"
                or not all(_integer(e[k]) for k in ("before_sequence", "after_sequence"))
                or e["after_sequence"] <= e["before_sequence"]
                or not all(_integer(e[k], 100) for k in ("before_condition", "after_condition"))
                or e["after_condition"] <= e["before_condition"]):
            return False
        with self._transaction():
            row = self._row(project_id)
            if (row is None or row["target_id"] != e["target_id"]
                    or e["before_sequence"] < row["need_sequence"]
                    or (e["before_sequence"] == row["sequence"] and e["before_condition"] != row["condition"])
                    or row["sequence"] + self.ttl < self._clock()):
                return False
            receipt = _hash([self.scope, e["receipt_id"]])
            if (receipt in row["receipts"] or len(row["receipts"]) >= 32
                    or self.db.execute("SELECT 1 FROM civic_receipt_fence_v1 WHERE scope=? AND receipt=?",
                                       (self.scope, receipt)).fetchone()
                    or self.db.execute("SELECT count(*) FROM civic_receipt_fence_v1 WHERE scope=?",
                                       (self.scope,)).fetchone()[0] >= _MAX_SCOPE_RECEIPTS
                    or any(e["before_sequence"] < prior["after_sequence"] and e["after_sequence"] > prior["before_sequence"]
                           for prior in row["receipts"].values())
                    or (e["after_sequence"] == row["sequence"] and e["after_condition"] != row["condition"])):
                return False
            self.db.execute("INSERT INTO civic_receipt_fence_v1 VALUES (?,?,?)",
                            (self.scope, receipt, project_id))
            row["receipts"][receipt] = {"role": role, "before_sequence": e["before_sequence"], "after_sequence": e["after_sequence"]}
            row["contributions"] += 1
            row["roles"] = sorted(set(row["roles"]) | {role})
            if e["after_sequence"] >= row["sequence"]:
                row["condition"] = e["after_condition"]
                row["sequence"] = e["after_sequence"]
                row["status"] = "completed" if e["after_condition"] == 100 else "active"
                if e["after_condition"] == 100:
                    row["materials_required"] = False
            self._advance(row["sequence"])
            self._save(row)
        return True

    def current_rows(self, current_seq: int | None = None) -> list[dict]:
        """Bounded public need rows for local independent role evaluation."""
        if current_seq is not None and not _integer(current_seq):
            raise ValueError("invalid current sequence")
        sequence = max(self._clock(), current_seq or 0)
        rows = self.db.execute("SELECT body FROM civic_projects_v1 WHERE scope=? AND expires>=? "
                               "ORDER BY sequence DESC,project_id LIMIT 64", (self.scope, sequence)).fetchall()
        result = []
        for (body,) in rows:
            row = json.loads(body)
            row.pop("receipts")
            materials = row.pop("materials_required")
            row["dependencies"] = {"assess": "observed", "materials": "required" if materials else "not_evidenced",
                                   "work": "blocked" if materials else "needs_verified_affordance",
                                   "verify": "accepted_benefit" if row["status"] == "completed" else "receipt_required"}
            result.append(row)
        return result

    def snapshot(self, current_seq: int | None = None) -> dict:
        """Aggregate telemetry only, without targets, roles, identities or text."""
        rows = self.current_rows(current_seq)
        return {"label": "TELEMETRY", "total": len(rows),
                **{status: sum(r["status"] == status for r in rows)
                   for status in ("active", "restored_observed", "completed")},
                "contributions": sum(r["contributions"] for r in rows),
                "blocked_materials": sum(r["dependencies"]["materials"] == "required" for r in rows)}
