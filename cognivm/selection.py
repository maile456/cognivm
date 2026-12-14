"""Consent-aware projection shared by the desk and trusted application SDK."""

import math
import time

from .abstraction import disclose
from .adaptive import _features
from .privacy import ExposureContext
from .purpose import applicable, prepare_raw

PUBLIC = ExposureContext.PUBLIC_SCREEN.value


def grants_by_source(ledger, events, *, indexed=False):
    views = [e for e in events.values() if "view" in e.impact_tags]
    parents = {} if indexed else ledger.parents_by_child([e.event_id for e in views])
    grants = {}
    for e in views:
        for parent in e.parents if indexed else parents.get(e.event_id, ()):
            grants[(parent, e.scope.domain, "agent" in e.impact_tags)] = e
    return grants


def select_memories(
    ledger,
    query,
    domain,
    context,
    *,
    abstract=True,
    clock=None,
    agent=False,
    public_task=None,
):
    if public_task is not None and (context != PUBLIC or agent or not abstract):
        raise ValueError("Task choice requires shared-screen suggestions")
    # No raw entry, identifier, match score or metadata crosses the response boundary.
    now = int(time.time() * 1000) if clock is None else clock
    events = ledger._recall_index(session_prefix="desk-", domain=domain, now_ms=now)
    grants = (
        grants_by_source(ledger, events, indexed=True)
        if agent or (context == PUBLIC and abstract)
        else {}
    )
    context = ExposureContext(context)
    selected = []
    for key, source in events.items():
        if "view" in source.impact_tags or source.policy.is_expired(now):
            continue
        grant = grants.get((key, domain, agent))
        # Legacy public grants did not supersede separately approved raw text.
        # New explicit public views opt into the smaller representation.
        raw_allowed = not agent and source.policy.allows_exposure(
            context, domain, now_ms=now
        )
        if public_task is not None:
            # The explicit task narrows the representation to an existing
            # public grant. It never requests or decodes the original.
            if grant and not grant.policy.is_expired(now):
                selected.append((source, grant.event_id))
        elif (
            grant
            and not grant.policy.is_expired(now)
            and (not raw_allowed or "prefer_view" in grant.impact_tags)
        ):
            selected.append((source, grant.event_id))
        elif raw_allowed:
            selected.append((source, key))

    # The final read skips records revoked since selection. A restricted
    # source contributes only its timestamp to ranking an authorized view.
    ids = list(dict.fromkeys(key for _, key in selected))
    contents = {
        event.event_id: event.content
        for event in ledger.list_events(event_ids=ids, current_only=True, now_ms=now)
        if not event.shredded
    }
    if public_task is not None:
        approved = public_task in contents.values()
        hint = disclose(public_task, context, domain, approved)
        return [hint] if hint else []

    # For equal text and representation, overlap is identical and freshness
    # is monotone. A dominated copy can never change the top distinct texts.
    latest = {}
    for source, key in selected:
        if key in contents:
            group = (key != source.event_id, contents[key])
            latest[group] = max(
                latest.get(group, source.created_at_ms), source.created_at_ms
            )

    a = _features(query)
    candidates = []
    raw_filter = None
    for (from_grant, text), created in latest.items():
        if from_grant:
            if not applicable(text, query, domain):
                continue
            text = disclose(text, context, domain, True)
        if not text:
            continue
        b = _features(text)
        overlap = len(a & b) / math.sqrt(len(a) * len(b))
        if not from_grant:
            if raw_filter is None:
                raw_filter = prepare_raw(query, domain)
            if not raw_filter(text, overlap):
                continue
        freshness = 2 ** (-max(0, now - created) / (30 * 86400_000))
        candidates.append((overlap + 0.2 * freshness, text))
    return list(dict.fromkeys(v for _, v in sorted(candidates, reverse=True)))[:3]
