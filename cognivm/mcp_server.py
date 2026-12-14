"""Zero-Dependency Standard MCP Server (JSON-RPC 2.0 over stdio) for CogniVM.

Plug directly into Cursor, Claude Desktop, Claude Code, Gemini CLI, Windsurf,
VS Code Copilot, Cline, or Antigravity with zero external dependencies:

    python -m cognivm.mcp_server --db ~/.cognivm/memory.db
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

from .engine import CogniVM
from .ledger import ImmutableColdLedger
from .selection import PUBLIC, select_memories
from .privacy import OnDevicePrivacyDetector, PrivacyLevel
from .types import TrustTier

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "cognivm", "version": "0.5.0"}

TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "name": "memory_recall",
        "description": (
            "Recall privacy-governed user memory (L1 Core hard constraints, L2 Action-Impact "
            "pages, and lossless Exact Symbolic Facts) with hard Entity/Modality isolation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "User query or current task description."},
                "entity_override": {"type": "string", "description": "Optional explicit entity ID."},
                "domain_override": {"type": "string", "description": "Current task domain."},
                "exposure_context": {
                    "type": "string",
                    "enum": ["private_solo", "public_screen", "proactive_push"],
                    "default": "private_solo",
                    "description": "Anti-Social-Death exposure context gate.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_ingest",
        "description": (
            "Store a user preference or constraint after passing the SPCS v1.0 On-Device "
            "Semantic Privacy Gate. S4 critical privacy (e.g. minor reproductive health, "
            "self-harm, passwords) is automatically hard-blocked (NEVER_STORE)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Memory content to evaluate and store."},
                "entity_id": {"type": "string", "default": "user:self"},
                "hard_constraint": {"type": "boolean", "default": False},
                "immediate_confirm": {"type": "boolean", "default": True},
            },
            "required": ["content"],
        },
    },
    {
        "name": "memory_privacy_check",
        "description": "Evaluate text against the SPCS v1.0 Semantic Privacy Standard (S0-S4) without storing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Utterance to classify."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "memory_record_fact",
        "description": "Record a 100% lossless high-entropy exact symbolic fact (IP, port, plate, date, amount).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "value": {"type": "string"},
                "category": {"type": "string", "default": "general"},
                "entity_id": {"type": "string", "default": "user:self"},
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "memory_unlearn",
        "description": "Erase matching sources and registered descendants, then check live projections.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Primary topic/person to forget."},
                "related_terms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional indirect ripple keywords to prune together.",
                },
                "dry_run": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, preview affected candidates without shredding.",
                },
            },
            "required": ["topic"],
        },
    },
    {
        "name": "memory_stats",
        "description": "Inspect live CogniVM virtual memory tiers, L1 token budget, and ledger counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


READER_DOMAINS = ("food", "travel", "schedule")
READER_TOOL = {
    "name": "memory_recall",
    "description": "Return only explicitly approved, relevant fixed suggestions. Never writes.",
    "inputSchema": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 1024},
            "domain_override": {"type": "string", "enum": list(READER_DOMAINS)},
        },
        "required": ["query", "domain_override"],
    },
}


class CogniVMMCPServer:
    """Pure-stdlib JSON-RPC 2.0 MCP Server wrapping CogniVM + SPCS v1.0."""

    def __init__(
        self,
        *,
        db_path: str = ":memory:",
        desk_reader: bool = False,
        local_7b_url: Optional[str] = None,
        local_7b_model: str = "qwen2.5:7b",
    ) -> None:
        self.reader = None
        if desk_reader:
            self.reader = ImmutableColdLedger.open_reader(db_path)
            return
        if db_path != ":memory:":
            expanded = os.path.expanduser(db_path)
            parent = os.path.dirname(expanded)
            if parent:
                os.makedirs(parent, exist_ok=True)
            db_path = expanded
        self.vm = CogniVM(db_path=db_path)
        self.detector = OnDevicePrivacyDetector(
            local_llm_base_url=local_7b_url,
            local_llm_model=local_7b_model,
        )

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not isinstance(req, dict) or not isinstance(req.get("method"), str):
            return self._err(None, -32600, "Invalid request")
        method = req.get("method", "")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications have no id and expect no response
        if not isinstance(params, dict):
            return self._err(req_id, -32602, "Invalid params")
        if req_id is None and method.startswith("notifications/"):
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "ping":
            return self._ok(req_id, {})
        if method == "tools/list":
            return self._ok(req_id, {"tools": [READER_TOOL] if self.reader else TOOLS_SCHEMA})
        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        return self._err(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name", "")
        args = params.get("arguments") or {}

        if self.reader:
            if (name != "memory_recall" or not isinstance(args, dict)
                    or set(args) != {"query", "domain_override"}
                    or not isinstance(args["query"], str) or not args["query"].strip()
                    or len(args["query"]) > 1024 or args["domain_override"] not in READER_DOMAINS):
                return self._err(req_id, -32602, "Expected memory_recall(query, domain_override)")
            try:
                hints = select_memories(
                    self.reader, args["query"], args["domain_override"], PUBLIC, agent=True
                )
            except Exception:
                return self._err(req_id, -32603, "Read unavailable")
            text = json.dumps({"suggestions": hints}, ensure_ascii=False)
            return self._ok(req_id, {"content": [{"type": "text", "text": text}]})

        try:
            if name == "memory_recall":
                b = self.vm.recall(
                    str(args["query"]), include_desk=False,
                    entity_override=args.get("entity_override"),
                    domain_override=args.get("domain_override"),
                    exposure_context=args.get("exposure_context", "private_solo"),
                )
                payload = {
                    "detected_entity": b.detected_entity,
                    "detected_modality": b.detected_modality.value,
                    "detected_impact_tags": b.detected_impact_tags,
                    "hot_path_latency_ms": round(b.hot_path_latency_ms, 3),
                    "rendered_prefix": b.render_system_prefix(),
                }
            elif name == "memory_privacy_check":
                a = self.detector.detect(str(args["text"]))
                payload = {
                    "level": a.level.value,
                    "domains": [d.value for d in a.domains],
                    "risk_score": a.risk_score,
                    "vulnerable_multiplier": a.vulnerable_multiplier,
                    "action": a.action.value,
                    "rationale": a.rationale,
                    "user_notice": a.user_notice,
                }
            elif name == "memory_ingest":
                content = str(args["content"])
                a = self.detector.detect(content)
                # Model-supplied flags are not evidence of a human's approval.
                res = self.vm.ingest(
                    content,
                    entity_id=str(args.get("entity_id", "user:self")),
                    hard_constraint=bool(args.get("hard_constraint", False)) and a.level in (PrivacyLevel.S0_PUBLIC, PrivacyLevel.S1_LOW),
                    immediate_confirm=bool(args.get("immediate_confirm", True)),
                    assessment=a, explicit_opt_in=False,
                )
                payload = {
                    "routed_to": res["routed_to"],
                    "stored": res["stored"],
                    "privacy_level": a.level.value,
                    "risk_score": a.risk_score,
                    "user_notice": a.user_notice,
                }
            elif name == "memory_record_fact":
                key_str = str(args["key"])
                val_str = str(args["value"])
                a = self.detector.detect(f"{key_str}: {val_str}")
                if a.level in (PrivacyLevel.S3_HIGH, PrivacyLevel.S4_CRITICAL_FORBIDDEN):
                    payload = {
                        "stored": False,
                        "routed_to": "blocked_s4_privacy" if a.level == PrivacyLevel.S4_CRITICAL_FORBIDDEN
                                     else "requires_explicit_opt_in",
                        "privacy_level": a.level.value,
                        "user_notice": a.user_notice,
                    }
                else:
                    fact = self.vm.record_exact_fact(
                        key_str,
                        val_str,
                        entity_id=str(args.get("entity_id", "user:self")),
                        category=str(args.get("category", "general")),
                        assessment=a,
                    )
                    payload = {"stored": True, "fact_id": fact.fact_id, "key": fact.key, "value": fact.value}
            elif name == "memory_unlearn":
                topic = str(args["topic"])
                related = args.get("related_terms") or []
                cands = self.vm.propose_unlearning(topic, related_terms=related)
                if bool(args.get("dry_run", False)):
                    payload = {
                        "dry_run": True,
                        "candidate_count": len(cands),
                        "candidates": [
                            {"item_type": c.item_type, "item_id": c.item_id, "relation": c.relation}
                            for c in cands
                        ],
                    }
                else:
                    rep = self.vm.execute_unlearning(topic, cands)
                    payload = {
                        "dry_run": False,
                        "shredded_events": len(rep.shredded_event_ids),
                        "removed_entries": len(rep.removed_entry_ids),
                        "recompiled_pages": len(rep.recompiled_page_ids),
                        "revoked_procedures": len(rep.revoked_procedure_ids),
                        "residual_event_ids": rep.residual_event_ids,
                        "elapsed_ms": round(rep.elapsed_ms, 3),
                    }
            elif name == "memory_stats":
                payload = self.vm.stats()
            else:
                return self._err(req_id, -32602, f"Unknown tool: {name}")

            return self._ok(
                req_id,
                {
                    "content": [
                        {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                    ]
                },
            )
        except Exception as exc:
            return self._ok(
                req_id,
                {"isError": True, "content": [{"type": "text", "text": f"Error: {exc}"}]},
            )

    @staticmethod
    def _ok(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def serve_stdio(self) -> None:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()

    def close(self) -> None:
        (self.reader or self.vm).close()


def main() -> None:
    parser = argparse.ArgumentParser(description="CogniVM Zero-Dependency MCP Server (stdio)")
    parser.add_argument("--db", default=":memory:", help="SQLite Cold Ledger path (default: in-memory)")
    parser.add_argument("--local-7b-url", default=None, help="Optional local 7B OpenAI-compatible base URL")
    parser.add_argument("--local-7b-model", default="qwen2.5:7b", help="Local 7B model name")
    parser.add_argument("--desk-reader", action="store_true",
                        help="Read approved Desk suggestions only (requires an existing --db)")
    args = parser.parse_args()
    if args.desk_reader and args.db == ":memory:":
        parser.error("--desk-reader requires an existing --db")

    srv = CogniVMMCPServer(
        db_path=args.db,
        desk_reader=args.desk_reader,
        local_7b_url=args.local_7b_url,
        local_7b_model=args.local_7b_model,
    )
    try:
        srv.serve_stdio()
    finally:
        srv.close()


if __name__ == "__main__":
    main()
