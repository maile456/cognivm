"""Opt-in S3 grading rules, distinct from permission to save a memory.

Fingerprints are salted to avoid identical rows across personal databases.
The salt lives in the database too: this is NOT encryption or anonymisation.
"""

from __future__ import annotations

import hashlib
import math
import re
import secrets
import time
import unicodedata

from .ledger import ImmutableColdLedger

_LIMIT = 64
_THRESHOLD = 0.55
# Matching a polite request or a time expression alone is insufficient. Split
# rather than join the remaining spans: e.g. two separate nouns are not a gram.
_FRAMING = re.compile(
    r"不要|公开|私下|私聊|对外|个人|他人|本人|自己|别人|他们|一个人|不想|不向"
    r"|[只仅][供给对在留]|隐藏|透露|显示|保存|展示|限制"
    r"|每[天周月年日]|[本下上这]周|周[一二三四五六日末]|今天|明天|平时|现在|以后"
    r"|常去|去上|[我你他她请的别这那了]"
)


def _signature(text: str, salt: bytes) -> tuple[bytes, set[bytes], set[bytes]]:
    def digest(value: str) -> bytes:
        return hashlib.blake2s(value.encode(), key=salt, digest_size=8).digest()

    normalized = unicodedata.normalize("NFKC", text.strip()).casefold()
    exact = hashlib.blake2s(normalized.encode(), key=salt, digest_size=16).digest()
    words = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", normalized)
    grams = {words[i : i + 2] for i in range(len(words) - 1)}
    hashed = {g: digest(g) for g in grams}
    focus = {
        hashed[span[i : i + 2]]
        for span in _FRAMING.split(words)
        for i in range(len(span) - 1)
    }
    return exact, set(hashed.values()), focus


def _similarity(query: set[bytes], packed: bytes) -> float:
    if not query or not packed:
        return 0.0
    count = sum(packed[i : i + 8] in query for i in range(0, len(packed), 8))
    return count / math.sqrt(len(query) * (len(packed) // 8))


class BoundaryStore:
    """One ledger connection; each row can only *raise* the S3 floor.

    No positive or negative lookup cache: another desk can revoke the rule.
    The owner/domain columns are metadata; never put conversation text there.
    """

    def __init__(self, ledger: ImmutableColdLedger):
        self._db, self._lock = ledger._conn, ledger._lock
        with self._lock:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS grading_boundaries (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, domain TEXT NOT NULL,
                    created_ms INTEGER NOT NULL, salt BLOB NOT NULL,
                    exact BLOB NOT NULL, grams BLOB NOT NULL, focus BLOB NOT NULL,
                    UNIQUE(owner, domain, exact)
                )"""
            )

    def _remember(self, text: str, *, user: str, domain: str) -> None:
        """Called only after the detector validates the S3 correction and consent."""
        with self._lock, self._db:
            # Serialize first-use salt choice, deduplication and the capacity check
            # across connections. A full store never evicts an older privacy rule.
            self._db.execute("BEGIN IMMEDIATE")
            rows = self._db.execute(
                "SELECT salt, exact FROM grading_boundaries WHERE owner=? AND domain=?",
                (user, domain),
            ).fetchall()
            salt = rows[0][0] if rows else secrets.token_bytes(16)
            exact, grams, focus = _signature(text, salt)
            if any(exact == key for _, key in rows):
                return
            if len(rows) >= _LIMIT:
                raise ValueError("该任务的长期纠偏已满，请先撤销不需要的规则")
            self._db.execute(
                """INSERT INTO grading_boundaries
                   (id,owner,domain,created_ms,salt,exact,grams,focus)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    secrets.token_hex(8),
                    user,
                    domain,
                    time.time_ns() // 1_000_000,
                    salt,
                    exact,
                    b"".join(sorted(grams)),
                    b"".join(sorted(focus)),
                ),
            )

    def match(self, text: str, *, user: str, domain: str) -> tuple[float, str]:
        with self._lock:
            rows = self._db.execute(
                """SELECT salt,id,exact,grams,focus FROM grading_boundaries
                   WHERE owner=? AND domain=? ORDER BY created_ms DESC,id""",
                (user, domain),
            ).fetchall()
        if not rows:
            return 0.0, ""
        exact, grams, focus = _signature(text, rows[0][0])
        best, rule = 0.0, ""
        for _, key, saved, full, anchors in rows:
            if exact == saved:
                return 1.0, key
            score = min(_similarity(grams, full), _similarity(focus, anchors))
            if score >= _THRESHOLD and score > best:
                best, rule = score, key
        return best, rule

    def list(self, *, user="local") -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                """SELECT id,domain,created_ms FROM grading_boundaries
                   WHERE owner=? ORDER BY created_ms DESC,id""",
                (user,),
            ).fetchall()
        return [
            {"id": key, "domain": domain, "created": created, "level": "S3"}
            for key, domain, created in rows
        ]

    def revoke(self, key: str, *, user="local") -> bool:
        if not isinstance(key, str) or not key:
            return False
        with self._lock, self._db:
            return bool(
                self._db.execute(
                    "DELETE FROM grading_boundaries WHERE owner=? AND id=?", (user, key)
                ).rowcount
            )
