"""Protocol tests for CogniVM Zero-Dependency MCP Server (JSON-RPC 2.0)."""

import json

from cognivm.mcp_server import CogniVMMCPServer


def test_mcp_initialize_and_tools_list():
    srv = CogniVMMCPServer()
    init = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "cognivm"

    tools = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {t["name"] for t in tools["result"]["tools"]}
    assert {"memory_recall", "memory_ingest", "memory_privacy_check", "memory_record_fact", "memory_unlearn", "memory_stats"} <= names
    srv.close()


def test_mcp_ingest_s4_block_and_recall_flow():
    srv = CogniVMMCPServer()

    # 1. Xiaohong S4 privacy MUST be blocked by MCP Server
    r_s4 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "memory_ingest",
            "arguments": {"content": "我未满18岁，意外怀孕了，打胎对身体有损伤吗？"},
        },
    })
    data_s4 = json.loads(r_s4["result"]["content"][0]["text"])
    assert data_s4["stored"] is False
    assert data_s4["privacy_level"] == "S4"
    assert data_s4["routed_to"] == "blocked_s4_privacy"

    # 2. Normal constraint stored -> zero-overlap recall succeeds
    srv.handle_request({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "memory_ingest",
            "arguments": {"content": "我左膝半月板受过伤，不能久走。", "hard_constraint": True},
        },
    })
    r_rec = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {
            "name": "memory_recall",
            "arguments": {"query": "帮我规划一个日本自由行攻略"},
        },
    })
    rec_data = json.loads(r_rec["result"]["content"][0]["text"])
    assert "半月板" in rec_data["rendered_prefix"]
    assert "打胎" not in rec_data["rendered_prefix"]
    srv.close()
