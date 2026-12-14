"""SQLite ledger with per-event keys, scope policies and derivation links.

Erasure removes keys and projection values in the live database. Backups,
filesystem remnants and caller-owned copies are outside this contract.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from . import versions
from .privacy import EffectiveScopePolicy, OnDevicePrivacyDetector, PrivacyLevel
from .types import (
    CognitiveEntry,
    EpistemicStatus,
    MemoryEvent,
    Modality,
    ScopeHeader,
    TrustTier,
    new_id,
)


@dataclass(frozen=True)
class EventHeader:
    """Metadata for policy decisions, without event text, ciphertext or keys."""

    event_id: str
    scope: ScopeHeader
    created_at_ms: int
    impact_tags: List[str]
    policy: EffectiveScopePolicy
    parents: tuple[str, ...] = ()


def _xor_keystream(data: bytes, key: bytes, nonce: bytes) -> bytes:
    """Deterministic SHA-256 CTR-mode stream cipher (zero external dependencies)."""
    out = bytearray(len(data))
    block_idx = 0
    offset = 0
    while offset < len(data):
        counter = block_idx.to_bytes(8, "big")
        keystream = hashlib.sha256(key + nonce + counter).digest()
        chunk = data[offset : offset + len(keystream)]
        for i, b in enumerate(chunk):
            out[offset + i] = b ^ keystream[i]
        offset += len(chunk)
        block_idx += 1
    return bytes(out)


class KeyVault:
    """Per-event encryption key store supporting irreversible Crypto-Shredding."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = conn
        self._lock = lock
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS key_vault (
                    key_id TEXT PRIMARY KEY,
                    key_material BLOB NOT NULL,
                    created_at_ms INTEGER NOT NULL
                )
                """
            )
            self._conn.commit()

    def create_key(self, *, commit: bool = True) -> tuple[str, bytes]:
        key_id = new_id("key")
        material = secrets.token_bytes(32)
        with self._lock:
            self._conn.execute(
                "INSERT INTO key_vault (key_id, key_material, created_at_ms) VALUES (?, ?, ?)",
                (key_id, material, int(time.time() * 1000)),
            )
            if commit:
                self._conn.commit()
        return key_id, material

    def get_key(self, key_id: str) -> Optional[bytes]:
        with self._lock:
            row = self._conn.execute(
                "SELECT key_material FROM key_vault WHERE key_id = ?", (key_id,)
            ).fetchone()
            return row[0] if row else None

    def shred_key(self, key_id: str) -> bool:
        """Irreversibly destroy the encryption key for an event."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM key_vault WHERE key_id = ?", (key_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0


class ImmutableColdLedger:
    """Append-only encrypted event log backed by SQLite (in-memory or disk)."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._recall_cache = None
        self._db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        try:
            self._configure(db_path)
        except BaseException:
            self._conn.close()
            raise

    @classmethod
    def open_reader(cls, db_path):
        """Open an existing upgraded file without schema changes or write services."""
        reader = cls.__new__(cls)
        reader._recall_cache = None
        reader._db_path = str(db_path)
        reader._lock = threading.RLock()
        uri = Path(db_path).expanduser().resolve(strict=True).as_uri() + "?mode=ro"
        reader._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        try:
            reader._conn.execute("PRAGMA query_only=ON")
            reader._conn.execute("SELECT event_id FROM inactive_versions LIMIT 0")
        except BaseException:
            reader.close()
            raise
        return reader

    def _configure(self, db_path: str) -> None:
        if db_path != ":memory:":
            # The ledger and procedural register share this connection. WAL
            # keeps readers available during a writer transaction, while the
            # busy timeout makes short concurrent writes retry inside SQLite.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        self._vault = KeyVault(self._conn, self._lock)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    lamport_ts INTEGER NOT NULL,
                    session_id TEXT NOT NULL,
                    trust_tier TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    valid_from_ms INTEGER NOT NULL,
                    valid_until_ms INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    impact_tags TEXT NOT NULL,
                    encryption_key_id TEXT NOT NULL,
                    nonce BLOB NOT NULL,
                    ciphertext BLOB NOT NULL,
                    mac BLOB NOT NULL,
                    shredded INTEGER NOT NULL DEFAULT 0,
                    created_at_ms INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_entity ON events(entity_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_lamport ON events(lamport_ts)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS procedural_events (
                    event_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    slot TEXT NOT NULL,
                    value TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('assert', 'correct')),
                    temporary INTEGER NOT NULL CHECK(temporary IN (0, 1)),
                    expires_at_ms INTEGER NOT NULL,
                    created_at_ms INTEGER NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0, 1))
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_procedural_scope "
                "ON procedural_events(entity_id, modality, domain, slot)"
            )
            legacy = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='event_policies'"
            ).fetchone() is None
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS event_policies (
                    event_id TEXT PRIMARY KEY,
                    policy TEXT NOT NULL,
                    expires_at_ms INTEGER NOT NULL,
                    projection TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_policy_expiry ON event_policies(expires_at_ms);
                CREATE TABLE IF NOT EXISTS event_lineage (
                    parent_id TEXT NOT NULL,
                    child_id TEXT NOT NULL,
                    PRIMARY KEY(parent_id, child_id),
                    CHECK(parent_id != child_id)
                );
                CREATE INDEX IF NOT EXISTS idx_child ON event_lineage(child_id);
                BEGIN IMMEDIATE;
                CREATE TEMP TABLE version_migration AS
                    SELECT 1 WHERE NOT EXISTS (
                        SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_versions'
                    );
                CREATE TABLE IF NOT EXISTS memory_versions(
                    seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
                    entity TEXT NOT NULL, mode TEXT NOT NULL, domain TEXT NOT NULL,
                    slot TEXT NOT NULL, temporary INTEGER NOT NULL, retired INTEGER NOT NULL DEFAULT 0
                );
                -- Pre-version Desk records remain manageable, not automatically
                -- injected into the SDK. Reconfirmation creates a separate event.
                INSERT INTO memory_versions(event_id,entity,mode,domain,slot,temporary,retired)
                SELECT event_id,entity_id,modality,domain,'legacy',0,1 FROM events
                WHERE EXISTS (SELECT 1 FROM version_migration)
                  AND substr(session_id,1,5)='desk-' AND shredded=0;
                DROP TABLE version_migration;
                CREATE INDEX IF NOT EXISTS idx_version_scope ON memory_versions(
                    entity, mode, domain, slot, retired, temporary, seq
                );
                CREATE VIEW IF NOT EXISTS inactive_versions AS
                    WITH RECURSIVE hidden(event_id, until_ms) AS (
                        SELECT event_id, 0 FROM memory_versions WHERE retired=1
                        UNION
                        SELECT m.event_id, MAX(p.expires_at_ms)
                        FROM memory_versions m JOIN memory_versions t
                          ON t.entity=m.entity AND t.mode=m.mode AND t.domain=m.domain
                         AND t.slot=m.slot AND t.retired=0 AND t.temporary=1 AND t.seq>m.seq
                        JOIN event_policies p ON p.event_id=t.event_id
                        WHERE m.retired=0 GROUP BY m.event_id
                        UNION
                        SELECT l.child_id, h.until_ms FROM hidden h
                        JOIN event_lineage l ON l.parent_id=h.event_id
                    ) SELECT event_id, until_ms FROM hidden;
            """)
            # Migrate legacy tombstones that still contained the original value.
            self._conn.execute("UPDATE procedural_events SET value='' WHERE revoked=1 AND value!=''")
            if legacy:
                self._migrate_procedure_policies()
            self._conn.commit()

    def _migrate_procedure_policies(self) -> None:
        """Recover old preferences once. Never infer consent or reset the original lease."""
        detector = OnDevicePrivacyDetector()
        rows = self._conn.execute("""
            SELECT p.event_id, p.slot, p.value, p.created_at_ms
            FROM procedural_events p LEFT JOIN events e USING(event_id)
            LEFT JOIN event_policies a USING(event_id)
            WHERE p.revoked=0 AND p.value!='' AND a.event_id IS NULL
              AND COALESCE(e.shredded,0)=0
        """).fetchall()
        for eid, slot, text, created in rows:
            assessment = detector.detect(f"{slot}: {text}", use_local_7b=False)
            if assessment.level in (PrivacyLevel.S3_HIGH, PrivacyLevel.S4_CRITICAL_FORBIDDEN):
                continue
            policy = assessment.recommended_policy
            if policy.ttl_hours:
                policy.expires_at_ms = created + policy.ttl_hours * 3_600_000
            self._save_policy(eid, policy, {})

    def parents(self, event_id: str) -> List[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT parent_id FROM event_lineage WHERE child_id=? ORDER BY parent_id", (event_id,)
            )]

    def children(self, event_id: str) -> List[str]:
        """Direct dependencies only; never promote a transitive edge to a grant."""
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT child_id FROM event_lineage WHERE parent_id=? ORDER BY child_id", (event_id,)
            )]

    def pending_replacements(self, *, session_prefix: str, marker: str) -> List[str]:
        """Live predecessors referenced by committed edits, including expired edits.

        Both ends must be in the same namespace. Read only control metadata:
        recovery must not decrypt every record in the owner's other sessions.
        """
        with self._lock:
            rows = self._conn.execute("""
                SELECT DISTINCT prior.event_id
                FROM events AS edit, json_each(edit.impact_tags) AS tag
                JOIN events AS prior ON prior.event_id = substr(tag.value, 10)
                WHERE substr(tag.value, 1, 9) = 'replaces:'
                  AND prior.shredded = 0
                  AND substr(edit.session_id, 1, length(?1)) = ?1
                  AND substr(prior.session_id, 1, length(?1)) = ?1
                  AND EXISTS (SELECT 1 FROM json_each(edit.impact_tags) WHERE value = ?2)
                ORDER BY prior.event_id
            """, (session_prefix, marker))
            return [row[0] for row in rows]

    def parents_by_child(self, event_ids: Sequence[str]) -> Dict[str, List[str]]:
        """Direct parents only, grouped for a batch of view authorizations."""
        parents: Dict[str, List[str]] = {}
        if event_ids:
            with self._lock:
                rows = self._conn.execute("""
                    SELECT child_id, parent_id FROM event_lineage
                    WHERE child_id IN (SELECT value FROM json_each(?))
                    ORDER BY child_id, parent_id
                """, (json.dumps(list(event_ids)),))
                for child, parent in rows:
                    parents.setdefault(child, []).append(parent)
        return parents

    def descendants_by_root(self, event_ids: Sequence[str]) -> Dict[str, List[str]]:
        """Separate each root's closure, retaining shared descendants once per root."""
        children: Dict[str, List[str]] = {}
        if event_ids:
            with self._lock:
                # A single JSON parameter also works on SQLite builds with low
                # variable limits. UNION de-duplicates diamonds and breaks cycles.
                rows = self._conn.execute("""
                    WITH RECURSIVE closure(root, id) AS (
                        SELECT parent_id, child_id FROM event_lineage
                        WHERE parent_id IN (SELECT value FROM json_each(?))
                        UNION
                        SELECT root, child_id FROM event_lineage
                        JOIN closure ON parent_id = closure.id
                    )
                    SELECT root, id FROM closure WHERE id != root ORDER BY root, id
                """, (json.dumps(list(event_ids)),))
                for root, child in rows:
                    children.setdefault(root, []).append(child)
        return children

    def descendants(self, event_ids: Sequence[str]) -> List[str]:
        """Return registered descendants, excluding the supplied roots."""
        if not event_ids:
            return []
        roots = set(event_ids)
        with self._lock:
            rows = self._conn.execute("""
                WITH RECURSIVE closure(id) AS (
                    SELECT value FROM json_each(?)
                    UNION
                    SELECT child_id FROM event_lineage JOIN closure ON parent_id=closure.id
                ) SELECT id FROM closure ORDER BY id
            """, (json.dumps(sorted(roots)),))
            return [r[0] for r in rows if r[0] not in roots]

    def expired_ids(self, now_ms: int) -> List[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute(
                "SELECT event_id FROM event_policies WHERE expires_at_ms>0 AND expires_at_ms<=?",
                (now_ms,),
            )]

    def data_version(self) -> int:
        with self._lock:
            return self._conn.execute("PRAGMA data_version").fetchone()[0]

    def read_stamp(self):
        """Local DML (even rolled back) + commits from other connections.

        Take before a read, never after it. A transaction can observe a stale
        snapshot or an intermediate write: never reuse/store one in that case.
        """
        with self._lock:
            if self._conn.in_transaction:
                return None
            return self._conn.total_changes, self.data_version()

    def management_rows(self, prefix: str):
        """Private card inputs, with policy and visibility in the same SQL snapshot."""
        events, policies, inactive = {}, {}, set()
        with self._lock:
            rows = self._conn.execute("""
                SELECT e.*, k.key_material, p.policy, e.event_id IN (
                    SELECT event_id FROM inactive_versions WHERE until_ms=0 OR until_ms>?
                )
                FROM events e LEFT JOIN key_vault k ON k.key_id=e.encryption_key_id
                LEFT JOIN event_policies p ON p.event_id=e.event_id
                WHERE e.shredded=0 AND substr(e.session_id,1,length(?))=?
                ORDER BY e.lamport_ts, e.rowid
            """, (int(time.time()*1000), prefix, prefix))
            for row in rows:
                event = self._row_to_event(row[:-2])
                key = event.event_id
                events[key] = event
                if row[-2] is not None:
                    policies[key] = EffectiveScopePolicy(**json.loads(row[-2]))
                if row[-1]:
                    inactive.add(key)
        return events, policies, inactive

    def retired_ids(self):
        """Only permanent retirement evicts a page; leases merely mask it."""
        with self._lock:
            return {row[0] for row in self._conn.execute(
                "SELECT event_id FROM memory_versions WHERE retired=1"
            )}

    def policies(self, event_ids: Sequence[str], *, current_only=False, inactive=None, now_ms=None) -> Dict[str, EffectiveScopePolicy]:
        """Fetch current persisted policies in one query, including external revocations."""
        if not event_ids:
            return {}
        with self._lock:
            params = []
            check = "0"
            if current_only or inactive is not None:
                check = "event_id IN (SELECT event_id FROM inactive_versions WHERE until_ms=0 OR until_ms>?)"
                params.append(int(time.time()*1000) if now_ms is None else now_ms)
            params.append(json.dumps(list(event_ids)))
            rows = self._conn.execute(
                f"SELECT event_id, policy, {check} FROM event_policies WHERE event_id IN "
                "(SELECT value FROM json_each(?))", params,
            )
            result = {}
            for eid, raw, hidden in rows:
                if hidden and inactive is not None:
                    inactive.add(eid)
                if not hidden or not current_only:
                    result[eid] = EffectiveScopePolicy(**json.loads(raw))
            return result

    def recall_index(self, *, session_prefix: str, domain: str, now_ms=None) -> dict[str, EventHeader]:
        """Independent public snapshot; cached policy objects stay internal."""
        from copy import deepcopy

        return deepcopy(self._recall_index(
            session_prefix=session_prefix, domain=domain, now_ms=now_ms
        ))

    def _recall_index(self, *, session_prefix: str, domain: str, now_ms=None) -> dict[str, EventHeader]:
        """One bounded metadata snapshot. Never retain keys, text or query results.

        The earliest lease anywhere may unmask an older version, even if that
        lease itself is absent from this index. Also handle clocks going back.
        """
        with self._lock:
            now = int(time.time()*1000) if now_ms is None else now_ms
            stamp = self.read_stamp()
            key = (stamp, session_prefix, domain)
            if stamp is not None and self._recall_cache is not None:
                previous, start, until, index = self._recall_cache
                if key == previous and start <= now and (until is None or now < until):
                    return index
            self._recall_cache = None
            rows = self._conn.execute("""
                SELECT e.event_id, e.entity_id, e.modality, e.valid_from_ms, e.valid_until_ms,
                       e.created_at_ms, e.impact_tags, p.policy,
                       (SELECT json_group_array(parent_id) FROM event_lineage
                        WHERE child_id=e.event_id),
                       (SELECT min(expires_at_ms) FROM event_policies WHERE expires_at_ms>?)
                FROM events e JOIN event_policies p USING(event_id)
                WHERE e.shredded=0 AND e.domain=? AND e.status='confirmed'
                  AND e.entity_id='user:self' AND e.modality='real'
                  AND e.event_id NOT IN (SELECT event_id FROM inactive_versions WHERE until_ms=0 OR until_ms>?)
                  AND substr(e.session_id, 1, length(?))=?
                ORDER BY e.lamport_ts, e.rowid
            """, (now, domain, now, session_prefix, session_prefix))
            index = {}
            until = None
            for eid, entity, mode, start, end, created, tags, raw, parents, until in rows:
                index[eid] = EventHeader(
                    eid, ScopeHeader(entity, Modality(mode), domain, start, end),
                    created, json.loads(tags), EffectiveScopePolicy(**json.loads(raw)),
                    tuple(json.loads(parents)),
                )
            if stamp is not None and index:
                self._recall_cache = key, now, until, index
            return index

    def confirm_entry(
        self, entry: CognitiveEntry, *, hard: bool, procedure_slot: Optional[str] = None,
    ) -> bool:
        """Confirm one hypothesis without extending or replacing any source policy.

        A repeated observation has several sources but just one projection.
        Return False for stale feedback. SQLite failures propagate and roll back.
        """
        ids = list(dict.fromkeys(entry.source_event_ids))
        if not ids:
            return False
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            sources = self.list_events(event_ids=ids)
            policies = self.policies(ids)
            now = int(time.time() * 1000)
            if len(sources) != len(ids) or any(
                event.shredded
                or event.status != EpistemicStatus.TENTATIVE
                or event.event_id not in policies
                or policies[event.event_id].is_expired(now)
                or event.scope.entity_id != entry.scope.entity_id
                or event.scope.modality != entry.scope.modality
                or event.scope.domain != entry.scope.domain
                or event.content.strip().lower() != entry.content.strip().lower()
                for event in sources
            ):
                return False
            projection = {
                "kind": "entry", "entry_id": entry.entry_id,
                "hard": hard, "priority": entry.priority,
                "source_event_ids": ids, "reinforcement_count": entry.reinforcement_count,
                "created_at_ms": entry.created_at_ms,
            }
            self._conn.execute("""
                UPDATE events SET status=?
                WHERE event_id IN (SELECT value FROM json_each(?))
            """, (EpistemicStatus.CONFIRMED.value, json.dumps(ids)))
            self._conn.execute("""
                UPDATE event_policies SET projection='{}'
                WHERE event_id IN (SELECT value FROM json_each(?))
            """, (json.dumps(ids[1:]),))
            # Append the projection at confirmation time, not observation time:
            # a delayed correction must replay after intervening confirmations.
            # Only the projection moves; original event order and leases stay intact.
            self._conn.execute("""
                INSERT OR REPLACE INTO event_policies(event_id, policy, expires_at_ms, projection)
                SELECT event_id, policy, expires_at_ms, ? FROM event_policies WHERE event_id=?
            """, (json.dumps(projection), ids[0]))
            if not self.parents(ids[0]):
                versions.register(self._conn, ids[0], entry.scope, entry.content, entry.impact_tags)
            if len(ids) == 1 and procedure_slot and not sources[0].session_id.startswith("desk-"):
                self._insert_procedure_projection(ids[0], procedure_slot)
            return True

    def replay_entries(self):
        """Replay confirmed projections in mounting order, never orphaned evidence."""
        with self._lock:
            now = int(time.time() * 1000)
            rows = self._conn.execute("""
                SELECT e.*, k.key_material, p.projection FROM events e
                JOIN event_policies p USING(event_id)
                JOIN key_vault k ON k.key_id=e.encryption_key_id
                WHERE e.shredded=0 AND e.status=? AND p.projection!='{}'
                  AND substr(e.session_id,1,5)!='desk-'
                  AND e.event_id NOT IN (SELECT event_id FROM memory_versions WHERE retired=1)
                  AND (p.expires_at_ms=0 OR p.expires_at_ms>?)
                  AND NOT EXISTS (
                      SELECT 1 FROM json_each(p.projection, '$.source_event_ids') s
                      LEFT JOIN events src ON src.event_id=s.value
                      LEFT JOIN event_policies a ON a.event_id=s.value
                      LEFT JOIN key_vault v ON v.key_id=src.encryption_key_id
                      WHERE a.event_id IS NULL OR v.key_id IS NULL OR src.shredded=1
                         OR src.status!=e.status OR (a.expires_at_ms>0 AND a.expires_at_ms<=?)
                  )
                ORDER BY p.rowid
            """, (EpistemicStatus.CONFIRMED.value, now, now)).fetchall()
            return [(self._row_to_event(row[:-1]), json.loads(row[-1])) for row in rows]

    def _save_policy(self, event_id, policy, projection):
        self._conn.execute(
            "INSERT INTO event_policies VALUES(?,?,?,?)",
            (event_id, json.dumps(asdict(policy)), policy.expires_at_ms, json.dumps(projection)),
        )

    def _insert_procedure_projection(self, event_id: str, slot: str) -> None:
        """Share the source transaction, policy and text. Do not open a nested commit."""
        self._conn.execute("""
            INSERT INTO procedural_events (
                event_id, session_id, entity_id, slot, value, modality, domain,
                kind, temporary, expires_at_ms, created_at_ms, revoked
            )
            SELECT event_id, session_id, entity_id, ?, '', modality, domain,
                   'correct', 0, 0, created_at_ms, 0
            FROM events WHERE event_id=?
        """, (slot, event_id))

    def list_procedural_events(self, *, include_revoked: bool = False) -> List[dict]:
        """Read the structured procedure stream from the main SQLite database."""
        with self._lock:
            # Older versions also persisted projections of tentative and
            # multi-source claims. They cannot be restored as independent rules.
            rows = self._conn.execute("""
                SELECT r.event_id, r.session_id, r.entity_id, r.slot, r.value, r.modality,
                       r.domain, r.kind, r.temporary, r.expires_at_ms, r.created_at_ms, r.revoked
                FROM procedural_events r
                LEFT JOIN events e USING(event_id)
                LEFT JOIN event_policies p USING(event_id)
                WHERE (r.revoked=1 AND ?) OR (
                    r.revoked=0 AND p.event_id IS NOT NULL AND (
                        e.event_id IS NULL OR (
                            e.status=? AND e.shredded=0 AND substr(e.session_id,1,5)!='desk-'
                            AND json_extract(p.projection, '$.kind')='entry'
                            AND coalesce(json_array_length(p.projection, '$.source_event_ids'),1)=1
                        )
                    )
                ) ORDER BY r.rowid
            """, (include_revoked, EpistemicStatus.CONFIRMED.value)).fetchall()
        result = [
            {
                "event_id": row[0],
                "session_id": row[1],
                "entity_id": row[2],
                "slot": row[3],
                "value": row[4],
                "modality": row[5],
                "domain": row[6],
                "correction": row[7] == "correct",
                "temporary": bool(row[8]),
                "ttl_ms": max(0, int(row[9]) - int(row[10])) if row[8] else 0,
                "created_at_ms": row[10],
                "revoked": bool(row[11]),
            }
            for row in rows
        ]
        for item in result:
            if not item["value"] and not item["revoked"]:
                source = self.get(item["event_id"])
                if source and not source.shredded:
                    item["value"] = source.content.strip()
        return [item for item in result if item["revoked"] or item["value"]]

    def save_procedural_event(
        self, event: Mapping[str, object], *, policy: Optional[EffectiveScopePolicy] = None,
    ) -> None:
        """Commit one procedure event in the shared WAL-backed SQLite file."""
        with self._lock, self._conn:
            if policy is not None:
                self._save_policy(str(event["event_id"]), policy, {})
            elif not self._conn.execute(
                "SELECT 1 FROM events WHERE event_id=? AND shredded=0", (event["event_id"],)
            ).fetchone():
                raise ValueError("Missing or erased procedure source")
            self._conn.execute(
                """
                INSERT INTO procedural_events (
                    event_id, session_id, entity_id, slot, value, modality,
                    domain, kind, temporary, expires_at_ms, created_at_ms, revoked
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    str(event["event_id"]),
                    str(event["session_id"]),
                    str(event["entity_id"]),
                    str(event["slot"]),
                    str(event["value"]) if policy is not None else "",
                    str(event["modality"]),
                    str(event["domain"]),
                    "correct" if bool(event.get("correction", False)) else "assert",
                    int(bool(event.get("temporary", False))),
                    int(event.get("expires_at_ms", 0))
                    or (
                        int(event["created_at_ms"]) + int(event.get("ttl_ms", 0))
                        if bool(event.get("temporary", False))
                        else 0
                    ),
                    int(event["created_at_ms"]),
                ),
            )

    def revoke_procedural_event(self, event_id: str) -> bool:
        """Withdraw the procedure and remove its value, preserving the event ID."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE procedural_events SET revoked=1, value='' "
                "WHERE event_id = ? AND revoked = 0",
                (event_id,),
            )
            self._conn.execute(
                "DELETE FROM event_policies WHERE event_id=? AND NOT EXISTS "
                "(SELECT 1 FROM events WHERE event_id=?)", (event_id, event_id)
            )
            return cur.rowcount > 0

    def append(
        self,
        *,
        session_id: str,
        trust_tier: TrustTier,
        scope: ScopeHeader,
        status: EpistemicStatus,
        content: str,
        impact_tags: Optional[List[str]] = None,
        policy: Optional[EffectiveScopePolicy] = None,
        parent_event_ids: Sequence[str] = (),
        projection: Optional[dict] = None,
        procedure_slot: Optional[str] = None,
    ) -> MemoryEvent:
        """Encrypt and append a new immutable event to the Cold Ledger."""
        tags = list(impact_tags or [])
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            # Writers on different connections share this clock. Read the indexed
            # maximum *after* taking the SQLite write lock; include tombstones.
            lamport = self._conn.execute(
                "SELECT COALESCE(MAX(lamport_ts), 0) + 1 FROM events"
            ).fetchone()[0]
            event_id = new_id("evt")
            created_at = int(time.time() * 1000)

            effective = policy or EffectiveScopePolicy()
            for parent in sorted(set(parent_event_ids)):
                row = self._conn.execute(
                    "SELECT p.policy FROM event_policies p JOIN events e USING(event_id) "
                    "WHERE event_id=? AND e.entity_id=? AND e.shredded=0",
                    (parent, scope.entity_id),
                ).fetchone()
                if row is None:
                    raise ValueError("Parent must be a live event of the same entity")
                effective = effective.intersect(EffectiveScopePolicy(**json.loads(row[0])))
                self._conn.execute("INSERT INTO event_lineage VALUES(?,?)", (parent, event_id))
            if effective.is_expired(created_at):
                raise ValueError("Expired source or policy")
            self._save_policy(event_id, effective, projection or {})
            key_id, key_material = self._vault.create_key(commit=False)
            nonce = secrets.token_bytes(16)
            plaintext = content.encode("utf-8")
            ciphertext = _xor_keystream(plaintext, key_material, nonce)
            mac = hmac.new(key_material, nonce + ciphertext, hashlib.sha256).digest()

            self._conn.execute(
                """
                INSERT INTO events (
                    event_id, lamport_ts, session_id, trust_tier,
                    entity_id, modality, domain, valid_from_ms, valid_until_ms,
                    status, impact_tags, encryption_key_id, nonce, ciphertext, mac,
                    shredded, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    event_id,
                    lamport,
                    session_id,
                    trust_tier.value,
                    scope.entity_id,
                    scope.modality.value,
                    scope.domain,
                    scope.valid_from_ms,
                    scope.valid_until_ms,
                    status.value,
                    json.dumps(tags, ensure_ascii=False),
                    key_id,
                    nonce,
                    ciphertext,
                    mac,
                    created_at,
                ),
            )
            if status == EpistemicStatus.CONFIRMED and not parent_event_ids and (projection or {}).get("kind") != "fact":
                versions.register(self._conn, event_id, scope, content, tags)
                # A confirmed edit invalidates the previous source in this same
                # commit, even if the later cascade is interrupted.
                if session_id.startswith("desk-") and "desk" in tags:
                    for tag in tags:
                        if tag.startswith("replaces:"):
                            self._retire_edit(tag[9:])
            if status == EpistemicStatus.CONFIRMED and procedure_slot and not session_id.startswith("desk-"):
                self._insert_procedure_projection(event_id, procedure_slot)

        return MemoryEvent(
            event_id=event_id,
            lamport_ts=lamport,
            session_id=session_id,
            trust_tier=trust_tier,
            scope=scope,
            status=status,
            content=content,
            impact_tags=tags,
            encryption_key_id=key_id,
            shredded=False,
            created_at_ms=created_at,
        )

    def _retire_edit(self, old: str) -> None:
        row = self._conn.execute("""
            SELECT entity_id,modality,domain FROM events
            WHERE event_id=? AND substr(session_id,1,5)='desk-' AND shredded=0
        """, (old,)).fetchone()
        if row is None:
            raise ValueError("Edit source no longer exists")
        self._conn.execute("""
            INSERT INTO memory_versions(event_id,entity,mode,domain,slot,temporary,retired)
            VALUES(?,?,?,?,'edit',0,1)
            ON CONFLICT(event_id) DO UPDATE SET retired=1
        """, (old, *row))

    def _row_to_event(self, row: tuple) -> MemoryEvent:
        (
            event_id,
            lamport_ts,
            session_id,
            trust_tier,
            entity_id,
            modality,
            domain,
            valid_from_ms,
            valid_until_ms,
            status,
            impact_tags_json,
            key_id,
            nonce,
            ciphertext,
            mac,
            shredded,
            created_at_ms,
            key_material,
        ) = row

        if shredded or key_material is None:
            content = "<CRYPTO-SHREDDED>"
            is_shredded = True
        else:
            expected_mac = hmac.new(
                key_material, nonce + ciphertext, hashlib.sha256
            ).digest()
            if not hmac.compare_digest(expected_mac, mac):
                raise ValueError(f"Integrity check failed for event {event_id}")
            content = _xor_keystream(ciphertext, key_material, nonce).decode("utf-8")
            is_shredded = False

        return MemoryEvent(
            event_id=event_id,
            lamport_ts=lamport_ts,
            session_id=session_id,
            trust_tier=TrustTier(trust_tier),
            scope=ScopeHeader(
                entity_id=entity_id,
                modality=Modality(modality),
                domain=domain,
                valid_from_ms=valid_from_ms,
                valid_until_ms=valid_until_ms,
            ),
            status=EpistemicStatus(status),
            content=content,
            impact_tags=json.loads(impact_tags_json),
            encryption_key_id=key_id,
            shredded=is_shredded,
            created_at_ms=created_at_ms,
        )

    def get(self, event_id: str) -> Optional[MemoryEvent]:
        with self._lock:
            row = self._conn.execute(
                "SELECT e.*, k.key_material FROM events e "
                "LEFT JOIN key_vault k ON k.key_id=e.encryption_key_id "
                "WHERE e.event_id = ?", (event_id,)
            ).fetchone()
            return self._row_to_event(row) if row else None

    def list_events(
        self, include_shredded: bool = False, *,
        session_prefix: str = "", event_ids: Optional[Sequence[str]] = None,
        current_only: bool = False, now_ms=None,
    ) -> List[MemoryEvent]:
        """Read only matching events and their keys from one SQLite snapshot."""
        filters = []
        params = []
        if current_only:
            filters.append("e.status='confirmed' AND e.event_id NOT IN "
                           "(SELECT event_id FROM inactive_versions WHERE until_ms=0 OR until_ms>?)")
            params.append(int(time.time()*1000) if now_ms is None else now_ms)
        if not include_shredded:
            filters.append("e.shredded = 0")
        if session_prefix:
            # Literal and case sensitive, like str.startswith, unlike LIKE.
            filters.append("substr(e.session_id, 1, length(?)) = ?")
            params.extend([session_prefix, session_prefix])
        if event_ids is not None:
            if not event_ids:
                return []
            filters.append("e.event_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(list(event_ids)))
        where = "WHERE " + " AND ".join(filters) if filters else ""
        with self._lock:
            rows = self._conn.execute(
                "SELECT e.*, k.key_material FROM events e "
                "LEFT JOIN key_vault k ON k.key_id=e.encryption_key_id "
                f"{where} ORDER BY e.lamport_ts, e.rowid", params,
            )
            return [self._row_to_event(r) for r in rows]

    def crypto_shred(self, event_id: str) -> bool:
        return bool(self.shred_tree([event_id])[0])

    def shred_tree(self, roots: Sequence[str]) -> tuple[List[str], List[str]]:
        """Serialize parent validation and cascade erasure with a single write lock."""
        if not roots:
            return [], []
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            ids = sorted(set(roots).union(self.descendants(roots)))
            params = (json.dumps(ids),)
            affected = "event_id IN (SELECT value FROM json_each(?))"
            events = [r[0] for r in self._conn.execute(
                f"SELECT event_id FROM events WHERE shredded=0 AND {affected}", params
            )]
            procedures = [r[0] for r in self._conn.execute(
                f"SELECT event_id FROM procedural_events WHERE revoked=0 AND {affected}", params
            )]
            self._conn.execute(
                f"DELETE FROM key_vault WHERE key_id IN (SELECT encryption_key_id FROM events WHERE {affected})",
                params,
            )
            self._conn.execute(
                f"UPDATE events SET shredded=1, status=? WHERE {affected}",
                (EpistemicStatus.RETRACTED.value, *params),
            )
            self._conn.execute(f"UPDATE procedural_events SET revoked=1, value='' WHERE {affected}", params)
            self._conn.execute(f"DELETE FROM event_policies WHERE {affected}", params)
            self._conn.execute(f"DELETE FROM memory_versions WHERE {affected}", params)
            return events, procedures

    def count(self, include_shredded: bool = False) -> int:
        with self._lock:
            if include_shredded:
                row = self._conn.execute("SELECT COUNT(*) FROM events").fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM events WHERE shredded = 0"
                ).fetchone()
            return int(row[0]) if row else 0

    def close(self) -> None:
        with self._lock:
            self._recall_cache = None
            self._conn.close()
