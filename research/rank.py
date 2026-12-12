"""Reference rankers with the same whole-fragment byte admission policy."""
import re
import sqlite3

from cognivm.evidence import Selection
from cognivm.paging import VirtualMemoryPager
from cognivm.types import CognitiveEntry, EpistemicStatus, MemoryTier, Modality, ScopeHeader


def admit(q, ranking):
    costs = [*q.definitions, *(t.size for t in q.examples)]
    remaining, keep = q.budget, 0
    for i in ranking:
        if costs[i] <= remaining:
            remaining -= costs[i]
            keep |= 1 << i
    n = len(q.definitions)
    return Selection(keep & ((1 << n) - 1), keep >> n)


def pager(q, items, fragments, goals):
    """v1.5.0 confirmed L2 entries, one impact tag per requested API.

    Equal priority, deterministic event timestamps. A test may occur on
    several pages. Dedup by ID and apply the external byte cap.
    """
    vm = VirtualMemoryPager()
    for i, (item, text) in enumerate(zip(items, fragments, strict=True)):
        tags = sorted(set(item.get("calls", [item["id"]])) & set(goals))
        entry = CognitiveEntry(str(i), text, ScopeHeader(), tags,
                               EpistemicStatus.CONFIRMED, created_at_ms=i)
        vm.upsert_entry(entry, target_tier=MemoryTier.L2_PAGED)
    _, pages, _, _ = vm.fetch_pages(entity_id="user:self", modality=Modality.REAL, impact_tags=goals)
    return admit(q, dict.fromkeys(int(key) for page in pages for key in page.entry_ids))


def bm25(q, items, fragments, goals):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE corpus USING fts5(body)")
        db.executemany("INSERT INTO corpus(body) VALUES (?)", [(x,) for x in fragments])
        terms = sorted(set(re.findall(r"\w+", " ".join(goals))))
        query = " OR ".join('"' + token + '"' for token in terms)
        scores = dict(db.execute("SELECT rowid-1, bm25(corpus) FROM corpus WHERE corpus MATCH ?",
                                 (query,)))
        return admit(q, sorted(range(len(fragments)), key=lambda i: scores.get(i, 0)))
    finally:
        db.close()


def tfidf(q, items, fragments, goals):
    from sklearn.feature_extraction.text import TfidfVectorizer
    model = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b")
    x = model.fit_transform(fragments)
    scores = (x @ model.transform([" ".join(goals)]).T).toarray().ravel()
    return admit(q, sorted(range(len(fragments)), key=lambda i: -scores[i]))
