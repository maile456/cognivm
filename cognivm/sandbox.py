"""Soft-Taint Workspace Scratchpad.

Prevents indirect Prompt Injection from untrusted web pages or third-party
documents from silently corrupting long-term cognitive pages, WITHOUT causing
over-tainting paralysis or annoying confirmation popups.

External content lives in a session-scoped scratchpad. It only crosses the
Declassification Gate into long-term memory when the user explicitly or
implicitly adopts/endorses it in subsequent turns.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from .types import ScratchpadEntry, new_id


class WorkspaceScratchpad:
    """Session-isolated buffer for UNTRUSTED_WEB and external document inputs."""

    def __init__(self, max_entries_per_session: int = 64) -> None:
        self._max_entries = max_entries_per_session
        self._sessions: Dict[str, List[ScratchpadEntry]] = {}

    def stage(
        self,
        *,
        session_id: str,
        source: str,
        content: str,
        impact_tags: Optional[List[str]] = None,
    ) -> ScratchpadEntry:
        """Place untrusted external content into the isolated scratchpad."""
        entry = ScratchpadEntry(
            entry_id=new_id("scr"),
            session_id=session_id,
            source_url_or_tool=source,
            content=content,
            impact_tags=list(impact_tags or []),
        )
        bucket = self._sessions.setdefault(session_id, [])
        bucket.append(entry)
        if len(bucket) > self._max_entries:
            bucket.pop(0)
        return entry

    def get_session_items(self, session_id: str) -> List[ScratchpadEntry]:
        return list(self._sessions.get(session_id, []))

    def endorse(self, session_id: str, entry_id: str) -> Optional[ScratchpadEntry]:
        """Declassify a scratchpad entry after user adoption/endorsement."""
        for entry in self._sessions.get(session_id, []):
            if entry.entry_id == entry_id:
                entry.endorsed = True
                return entry
        return None

    def clear_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
