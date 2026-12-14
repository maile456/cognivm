"""Opt-in S3 grading rules, distinct from permission to save a memory.

Fingerprints are salted to avoid identical rows across personal databases.
The salt lives in the database too: this is NOT encryption or anonymisation.
"""

from __future__ import annotations

import hashlib
import math
import re
import secrets
import struct
import time
import unicodedata

from .ledger import ImmutableColdLedger

_LIMIT = 64
_THRESHOLD = 0.55
SEMANTIC_THRESHOLD = 0.61
RESIDUAL_THRESHOLD = 0.45


def _unit(values) -> tuple[float, ...]:
    try:
        if not 1 <= len(values) <= 4096:
            raise ValueError
        norm = math.hypot(*values)
        if not math.isfinite(norm) or norm == 0:
            raise ValueError
        return tuple(float(x) / norm for x in values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("本机编码器返回无效向量") from exc


def _personal_scope(text: str) -> bool:
    """Abstain on obvious third-party, generic and hypothetical prompts."""
    if not re.search(r"[a-zA-Z0-9\u4e00-\u9fff]", text):
        return False
    if re.search("假设|假如|虚构|例如|举例|小说中", text):
        return False
    if re.search("我|自己|本人", text):
        return True
    return not re.search(
        r"[?？]|如何|怎么|通常|一般|怎样|为什么|是否|别人|他|她|同事|朋友|家人|同学|邻居|室友",
        text,
    )


def _shared(text: str, salt: bytes, grams: bytes) -> str:
    """The part of the query covered by the rule's salted bigrams, in query order."""
    text = unicodedata.normalize("NFKC", text.strip()).casefold()
    words = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", text)
    known = {grams[i : i + 8] for i in range(0, len(grams), 8)}
    indices = set()
    for i in range(len(words) - 1):
        digest = hashlib.blake2s(
            words[i : i + 2].encode(), key=salt, digest_size=8
        ).digest()
        if digest in known:
            indices.update((i, i + 1))
    return "".join(words[i] for i in sorted(indices))


def _consistent(encoder, query, rule, shared, score) -> bool:
    """Do not transfer if only a repeated phrase explains the high cosine."""
    if not shared:
        return True
    axis = _unit(encoder.encode(shared))
    if len(axis) != len(query):
        raise ValueError("语义向量维度不一致")
    a = math.fsum(x * y for x, y in zip(query, axis))
    b = math.fsum(x * y for x, y in zip(rule, axis))
    # A fully covered phrase (e.g. reworded privacy boilerplate) has no
    # residual direction; absence of direction is not evidence of conflict.
    if max(a, b) > 1 - 1e-7:
        return True
    norm = math.sqrt(max(0.0, (1 - a * a) * (1 - b * b)))
    return score - a * b >= RESIDUAL_THRESHOLD * norm


def _foreign_subjects(text: str, salt: bytes) -> set[bytes]:
    """Compare a short subject substitution without storing subjects.

    Try replacing a span in a short phrase with a first-person pronoun.
    This is a conservative signal, not a person resolver: e.g. an adverb
    replacing a subject could yield the same match.
    """
    text = unicodedata.normalize("NFKC", text.strip()).casefold()
    if len(text) > 64 or re.search("我|本人|自己", text):
        return set()
    return {
        hashlib.blake2s(
            (text[:start] + subject + text[start + n :]).encode(),
            key=salt,
            digest_size=16,
        ).digest()
        for start in range(len(text))
        for n in range(1, min(6, len(text) - 3, len(text) - start) + 1)
        for subject in ("我", "本人", "自己")
    }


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

    def __init__(self, ledger: ImmutableColdLedger, *, encoder=None):
        self._db, self._lock = ledger._conn, ledger._lock
        self.encoder = encoder
        with self._lock:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS grading_boundaries (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, domain TEXT NOT NULL,
                    created_ms INTEGER NOT NULL, salt BLOB NOT NULL,
                    exact BLOB NOT NULL, grams BLOB NOT NULL, focus BLOB NOT NULL,
                    UNIQUE(owner, domain, exact)
                )"""
            )

            self._db.execute(
                """CREATE TABLE IF NOT EXISTS grading_vectors (
                    rule_id TEXT PRIMARY KEY, encoder TEXT NOT NULL, vector BLOB NOT NULL,
                    FOREIGN KEY(rule_id) REFERENCES grading_boundaries(id) ON DELETE CASCADE
                )"""
            )

    def _remember(self, text: str, *, user: str, domain: str, semantic=False) -> None:
        """Called only after the detector validates the S3 correction and consent."""
        if semantic is True:
            if self.encoder is None:
                raise ValueError("语义纠偏需要启用本机编码器")
            # Compute before taking any database locks. A failed transfer must
            # not silently save a weaker, lexical-only replacement.
            vec = _unit(self.encoder.encode(text))
            blob = struct.pack(f"<{len(vec)}f", *vec)
        with self._lock, self._db:
            # Serialize first-use salt choice, deduplication and the capacity check
            # across connections. A full store never evicts an older privacy rule.
            self._db.execute("BEGIN IMMEDIATE")
            rows = self._db.execute(
                "SELECT salt, exact, id FROM grading_boundaries WHERE owner=? AND domain=?",
                (user, domain),
            ).fetchall()
            salt = rows[0][0] if rows else secrets.token_bytes(16)
            exact, grams, focus = _signature(text, salt)
            key = next((key for _, digest, key in rows if digest == exact), None)
            if key is None:
                if len(rows) >= _LIMIT:
                    raise ValueError("该任务的长期纠偏已满，请先撤销不需要的规则")
                key = secrets.token_hex(8)
                self._db.execute(
                    """INSERT INTO grading_boundaries
                       (id,owner,domain,created_ms,salt,exact,grams,focus)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        key,
                        user,
                        domain,
                        time.time_ns() // 1_000_000,
                        salt,
                        exact,
                        b"".join(sorted(grams)),
                        b"".join(sorted(focus)),
                    ),
                )
            if semantic is True:
                self._db.execute(
                    """INSERT INTO grading_vectors(rule_id, encoder, vector)
                       VALUES (?,?,?) ON CONFLICT(rule_id) DO UPDATE SET
                       encoder=excluded.encoder, vector=excluded.vector""",
                    (key, self.encoder.identity, blob),
                )

    def match(
        self, text: str, *, user: str, domain: str, fallback=False
    ) -> tuple[float, str]:
        with self._lock:
            rows = self._db.execute(
                """SELECT salt,id,exact,grams,focus,v.encoder FROM grading_boundaries
                   LEFT JOIN grading_vectors v ON id=v.rule_id
                   WHERE owner=? AND domain=? ORDER BY created_ms DESC,id""",
                (user, domain),
            ).fetchall()
        if not rows:
            return 0.0, ""
        exact, grams, focus = _signature(text, rows[0][0])
        best, rule = 0.0, ""
        for _, key, saved, full, anchors, identity in rows:
            if exact == saved:
                return 1.0, key
            # Fuzzy matching for a semantic rule is decided jointly in semantic_match.
            if (
                not fallback
                and self.encoder is not None
                and identity == self.encoder.identity
            ):
                continue
            score = min(_similarity(grams, full), _similarity(focus, anchors))
            if score >= _THRESHOLD and score > best:
                best, rule = score, key
        return best, rule

    def semantic_match(self, text: str, *, user: str, domain: str) -> tuple[float, str]:
        if self.encoder is None or not _personal_scope(text):
            return 0.0, ""
        clause = """ FROM grading_vectors v JOIN grading_boundaries b ON v.rule_id=b.id
                     WHERE b.owner=? AND b.domain=? AND v.encoder=?"""
        params = (user, domain, self.encoder.identity)
        with self._lock:
            if not self._db.execute(
                "SELECT 1" + clause + " LIMIT 1", params
            ).fetchone():
                return 0.0, ""
        query = _unit(self.encoder.encode(text))
        # Re-read after inference: the owner may have revoked access meanwhile.
        with self._lock:
            rows = self._db.execute(
                "SELECT b.id,v.vector,b.salt,b.exact,b.grams,b.focus"
                + clause
                + " ORDER BY b.created_ms DESC,b.id",
                params,
            ).fetchall()
        if not rows:
            return 0.0, ""
        salt = rows[0][2]
        foreign = _foreign_subjects(text, salt)
        _, grams, focus = _signature(text, salt)
        candidates = []
        for key, blob, _, saved, full, anchors in rows:
            if saved in foreign:
                continue
            if not isinstance(blob, bytes) or len(blob) != len(query) * 4:
                raise ValueError("语义向量与当前模型不兼容")
            vector = _unit(struct.unpack(f"<{len(query)}f", blob))
            score = math.fsum(x * y for x, y in zip(query, vector))
            lexical = min(_similarity(grams, full), _similarity(focus, anchors))
            if score >= SEMANTIC_THRESHOLD or lexical >= _THRESHOLD:
                candidates.append((score, key, vector, full, blob))
        if not candidates:
            return 0.0, ""
        # Only inspect the best candidate; never run 64 extra inferences.
        score, key, vector, full, blob = max(candidates, key=lambda c: c[0])
        if not _consistent(
            self.encoder, query, vector, _shared(text, salt, full), score
        ):
            return 0.0, ""
        with self._lock:
            current = self._db.execute(
                "SELECT 1" + clause + " AND b.id=? AND v.vector=?", (*params, key, blob)
            ).fetchone()
        return (score, key) if current else (0.0, "")

    def list(self, *, user="local") -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                """SELECT id,domain,created_ms, v.rule_id FROM grading_boundaries
                   LEFT JOIN grading_vectors v ON id=v.rule_id
                   WHERE owner=? ORDER BY created_ms DESC,id""",
                (user,),
            ).fetchall()
        return [
            {
                "id": key,
                "domain": domain,
                "created": created,
                "level": "S3",
                **({"semantic": True} if vector else {}),
            }
            for key, domain, created, vector in rows
        ]

    def revoke(self, key: str, *, user="local") -> bool:
        if not isinstance(key, str) or not key:
            return False
        with self._lock, self._db:
            # SQLite foreign keys are not guaranteed to be enabled on every connection.
            self._db.execute(
                """DELETE FROM grading_vectors WHERE rule_id IN
                   (SELECT id FROM grading_boundaries WHERE owner=? AND id=?)""",
                (user, key),
            )
            return bool(
                self._db.execute(
                    "DELETE FROM grading_boundaries WHERE owner=? AND id=?", (user, key)
                ).rowcount
            )
