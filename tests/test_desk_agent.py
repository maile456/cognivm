"""Only a separately reviewed recommendation may leave via the read-only tool."""

import json
from contextlib import closing

import pytest

from cognivm.desk import Desk, PUBLIC
from cognivm.mcp_server import CogniVMMCPServer


def test_public_is_not_permission_for_agent_and_revoke_is_live(tmp_path):
    db = str(tmp_path / "agent.db")
    with closing(Desk(db)) as d:
        check = d.dispatch({"op": "inspect", "text": "请保密，我需要少糖"})
        card = d.dispatch({"op": "consent", "nonce": check["nonce"]})["cards"][0]
        data = {"id": card["id"], "preview": card["hint"]}
        d.dispatch({"op": "grant", **data})
        with closing(CogniVMMCPServer(db_path=db, desk_reader=True)) as server:
            tools = server.handle_request({"id": 1, "method": "tools/list"})["result"][
                "tools"
            ]
            assert [t["name"] for t in tools] == ["memory_recall"]

            def ask(text="饮料怎么选", **extra):
                req = {
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "memory_recall",
                        "arguments": {
                            "query": text,
                            "domain_override": "food",
                            **extra,
                        },
                    },
                }
                result = server.handle_request(req)["result"]
                assert not result.get("isError")
                return json.loads(result["content"][0]["text"])

            assert ask() == {"suggestions": []}
            with pytest.raises(ValueError):
                d.dispatch({"op": "grant_agent", "id": card["id"], "preview": "未核对"})
            d.dispatch({"op": "grant_agent", **data})
            assert ask() == {"suggestions": [card["hint"]]}
            assert ask("餐馆支持发票吗？") == {"suggestions": []}
            d.dispatch({"op": "revoke", "id": card["id"]})
            assert ask() == {"suggestions": [card["hint"]]}
            d.dispatch({"op": "revoke_agent", "id": card["id"]})
            assert ask() == {"suggestions": []}
            denied = server.handle_request(
                {
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "memory_ingest",
                        "arguments": {"content": "不应写入"},
                    },
                }
            )
            assert "error" in denied or denied["result"].get("isError")
            assert len(d.cards()) == 1


def test_read_only_connection_and_fixed_tool_schema(tmp_path):
    import sqlite3

    db = tmp_path / "含 空格.db"
    with (
        closing(Desk(db)),
        closing(CogniVMMCPServer(db_path=db, desk_reader=True)) as reader,
    ):
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.reader._conn.execute("CREATE TABLE accidental_write(x)")
        for args in (
            None,
            {},
            {
                "query": "饮料",
                "domain_override": "food",
                "exposure_context": "private_solo",
            },
            {"query": "x" * 1025, "domain_override": "food"},
        ):
            response = reader.handle_request(
                {
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "memory_recall", "arguments": args},
                }
            )
            assert response["error"]["code"] == -32602


def test_browse_is_an_explicit_private_action_not_an_automatic_answer():
    with closing(Desk()) as desk:
        preview = desk.dispatch({"op": "inspect", "text": "请保密，饮料少糖"})
        card = desk.dispatch({"op": "consent", "nonce": preview["nonce"]})["cards"][0]
        desk.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
        assert desk.dispatch({"op": "browse"})["suggestions"] == [card["hint"]]
        desk.dispatch({"op": "switch", "context": PUBLIC})
        assert desk.recall("帮我查发票", "food") == []
        with pytest.raises(ValueError):
            desk.dispatch({"op": "browse"})


def test_prefer_new_explicit_hint_but_revoke_does_not_remove_raw_permission():
    with closing(Desk()) as desk:
        text = "我喜欢少糖饮料"
        p = desk.dispatch({"op": "inspect", "text": text})
        card = desk.dispatch({"op": "consent", "nonce": p["nonce"], "public": True})[
            "cards"
        ][0]
        desk.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
        desk.dispatch({"op": "switch", "context": PUBLIC})
        assert desk.recall("饮料", "food") == [card["hint"]]
        desk.dispatch({"op": "switch", "context": "private_solo"})
        desk.dispatch({"op": "revoke", "id": card["id"]})
        desk.dispatch({"op": "switch", "context": PUBLIC})
        assert desk.recall("饮料", "food") == [text]
