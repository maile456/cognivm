"""L3 Immutable Cold Ledger with per-event Crypto-Shredding.

The Cold Ledger is the sole immutable Source of Truth in CogniVM.
Every event is encrypted with an independent per-event data key; when a user
requests permanent erasure, destroying the data key renders the historical
ciphertext mathematically unrecoverable (GDPR-compliant Crypto-Shredding).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from typing import Dict, List, Mapping, Optional

from .types import EpistemicStatus, MemoryEvent, Modality, ScopeHeader, TrustTier, new_id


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

    def create_key(self) -> tuple[str, bytes]:
        key_id = new_id("key")
        material = secrets.token_bytes(32)
        with self._lock:
            self._conn.execute(
                "INSERT INTO key_vault (key_id, key_material, created_at_ms) VALUES (?, ?, ?)",
                (key_id, material, int(time.time() * 1000)),
            )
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
        self._db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        if db_path != ":memory:":
            # The ledger and procedural register share this connection. WAL
            # keeps readers available during a writer transaction, while the
            # busy timeout makes short concurrent writes retry inside SQLite.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        self._vault = KeyVault(self._conn, self._lock)
        self._lamport_ts = 0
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
            row = self._conn.execute("SELECT MAX(lamport_ts) FROM events").fetchone()
            self._lamport_ts = int(row[0]) if row and row[0] is not None else 0
            self._conn.commit()

    def list_procedural_events(self, *, include_revoked: bool = False) -> List[dict]:
        """Read the structured procedure stream from the main SQLite database."""
        with self._lock:
            clause = "" if include_revoked else " WHERE revoked = 0"
            rows = self._conn.execute(
                "SELECT event_id, session_id, entity_id, slot, value, modality, "
                "domain, kind, temporary, expires_at_ms, created_at_ms, revoked "
                f"FROM procedural_events{clause} ORDER BY rowid ASC"
            ).fetchall()
        return [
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

    def save_procedural_event(self, event: Mapping[str, object]) -> None:
        """Commit one procedure event in the shared WAL-backed SQLite file."""
        with self._lock:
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
                    str(event["value"]),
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
            self._conn.commit()

    def revoke_procedural_event(self, event_id: str) -> bool:
        """Mark a procedure source revoked without rewriting the event stream."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE procedural_events SET revoked = 1 "
                "WHERE event_id = ? AND revoked = 0",
                (event_id,),
            )
            self._conn.commit()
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
    ) -> MemoryEvent:
        """Encrypt and append a new immutable event to the Cold Ledger."""
        tags = list(impact_tags or [])
        with self._lock:
            self._lamport_ts += 1
            lamport = self._lamport_ts
            event_id = new_id("evt")
            created_at = int(time.time() * 1000)

            key_id, key_material = self._vault.create_key()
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
            self._conn.commit()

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
        ) = row

        key_material = self._vault.get_key(key_id)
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
                "SELECT * FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
            return self._row_to_event(row) if row else None

    def list_events(self, include_shredded: bool = False) -> List[MemoryEvent]:
        with self._lock:
            if include_shredded:
                rows = self._conn.execute(
                    "SELECT * FROM events ORDER BY lamport_ts ASC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM events WHERE shredded = 0 ORDER BY lamport_ts ASC"
                ).fetchall()
            return [self._row_to_event(r) for r in rows]

    def crypto_shred(self, event_id: str) -> bool:
        """Irreversibly shred an event by destroying its per-event encryption key."""
        with self._lock:
            row = self._conn.execute(
                "SELECT encryption_key_id FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if not row:
                return False
            key_id = row[0]
            self._vault.shred_key(key_id)
            self._conn.execute(
                "UPDATE events SET shredded = 1, status = ? WHERE event_id = ?",
                (EpistemicStatus.RETRACTED.value, event_id),
            )
            self._conn.commit()
            return True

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
            self._conn.close()
