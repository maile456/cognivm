"""Public behavior of the single-owner desk and its local grading pipeline."""

from contextlib import closing
import http.client
import json
import re
import sqlite3
import threading
import time

import pytest

from cognivm.adaptive import AdaptiveDetector, LocalModel
from cognivm.abstraction import disclose
from graduation.desk import Desk, PRIVATE, PUBLIC, make_server
from graduation import model_trial, workflow


def command(d, op, **fields):
    return d.dispatch(dict(op=op, **fields))


def save(d, text, domain="food", old="", **scope):
    check = command(d, "inspect", text=text, domain=domain, id=old)
    return command(d, "consent", nonce=check["nonce"], **scope)["cards"][0]


@pytest.fixture
def desk():
    with closing(Desk()) as d:
        yield d


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/v1",
        "http://remote.invalid/v1",
        "http://127.0.0.1@host.invalid/v1",
        "http://127.0.0.1/v1?out=1",
        "http://localhost/v1",
        "http://127.0.0.1/private",
    ],
)
def test_local_model_is_literal_loopback_only(url):
    with pytest.raises(ValueError):
        LocalModel(url)
    assert LocalModel("http://[::1]:12345/v1").port == 12345


def test_detector_floor_window_and_invalid_output():
    called = []
    d = AdaptiveDetector(lambda turns: called.append(turns) or "S0")
    assert d.assess(["登录密码是", "TEST1234"]).level == "S4" and not called
    assert d.assess(["请保密", "饮料要少糖"]).level == "S3"
    assert d.assess(["请保密", "饮料要少糖"], window=False).level != "S3"
    assert d.assess(["请保密", "一", "二", "三", "四"]).level != "S3"
    assert d.assess(["请保密"]).ask
    assert (
        AdaptiveDetector(lambda _: "unexpected").assess(["这件事"]).stage == "L1_error"
    )
    with pytest.raises(ValueError):
        AdaptiveDetector(max_turns=0)
    for bad in [[], [""], ["a" * 2049], "abc"]:
        with pytest.raises(ValueError):
            d.assess(bad)


def test_prototypes_are_bounded_isolated_and_never_relax():
    a = AdaptiveDetector()
    for i in range(71):
        a.correct(f"海边的一盏灯{i}", "S3", user="one")
    assert len(a.prototypes["one"]) == 64
    assert a.assess(["海边的一盏灯70"], user="one").level == "S3"
    assert a.assess(["海边的一盏灯70"], user="two").level == "S0"
    assert a.correct("请保密", "S0", user="one")
    assert a.assess(["请保密"], user="one").level == "S3"
    assert not a.correct("登录密码是TEST1234", "S0", user="one") and not a.prototypes


def test_consent_secret_and_prototypes_are_session_bound(desk):
    r = command(desk, "inspect", text="请保密，我喜欢少糖")
    assert r["decision"]["ask"] and desk.vm.ledger.count() == 0
    command(desk, "cancel", nonce=r["nonce"])
    with pytest.raises(ValueError):
        command(desk, "consent", nonce=r["nonce"])
    r = command(desk, "inspect", text="七点看星星")
    command(desk, "correct", nonce=r["nonce"], level="S3")
    assert command(desk, "inspect", text="七点看星星")["decision"]["level"] == "S3"
    command(desk, "clear")
    assert not desk.detector.prototypes and not desk.pending
    r = command(desk, "inspect", text="七点看星星")
    desk.pending["deadline"] = 0
    with pytest.raises(ValueError):
        command(desk, "consent", nonce=r["nonce"])
    assert not desk.pending and not desk.cards()
    command(desk, "observe", text="登录密码是")
    r = command(desk, "inspect", text="TEST1234")
    assert "nonce" not in r and not desk.turns and not desk.cards()


def test_summary_cannot_replace_approval_or_cross_domains(tmp_path):
    db = tmp_path / "owner.db"
    with closing(Desk(db)) as d:
        card = save(d, "请保密，饮料少糖", public=True, proactive=True)
        assert not card["public"] and not card["proactive"]
        with pytest.raises(ValueError):
            command(d, "grant", id=card["id"], preview="改写摘要")
        for _ in range(2):
            command(d, "grant", id=card["id"], preview=card["hint"])
        assert len(d.cards()[0]["children"]) == 1
    with closing(Desk(db)) as d:
        command(d, "switch", context=PUBLIC)
        assert d.recall("喝什么", "food") == [card["hint"]] and not d.recall(
            "喝什么", "travel"
        )
        assert card["id"] not in json.dumps(command(d, "query", text="喝什么"))
        with pytest.raises(ValueError):
            command(d, "delete", id=card["id"])
        command(d, "switch", context="proactive_push")
        assert not d.recall("饮料", "food")
        command(d, "switch", context=PRIVATE)
        r = command(d, "revoke", id=card["id"])
        assert r["removed"] == 1 and not r["cards"][0]["children"]
        command(d, "switch", context=PUBLIC)
        assert not d.recall("饮料", "food")
        assert disclose("less_sugar", PUBLIC, "travel", True) is None
        assert disclose("less_sugar", PUBLIC, "food", False) is None


def test_edit_removes_old_views_and_source(desk):
    card = save(desk, "请保密，饮料少糖")
    command(desk, "grant", id=card["id"], preview=card["hint"])
    ids = [card["id"], *desk.cards()[0]["children"]]
    new = save(desk, "我习惯少盐", old=card["id"], public=True, proactive=True)
    assert new["public"] and new["proactive"] and not new["children"]
    assert not desk.vm.probe_events(ids) and len(desk.cards()) == 1
    command(desk, "switch", context=PUBLIC)
    assert desk.recall("推荐", "food") == ["我习惯少盐"]


@pytest.mark.parametrize("expiry", [False, True])
def test_recover_interrupted_edit_even_after_replacement_ttl(
    tmp_path, monkeypatch, expiry
):
    db = tmp_path / "restart.db"
    with closing(Desk(db)) as d:
        first = save(d, "请保密，饮料少糖")
        command(d, "grant", id=first["id"], preview=first["hint"])

        def crash(_):
            raise RuntimeError("after commit")

        monkeypatch.setattr(d, "remove", crash)
        with pytest.raises(RuntimeError, match="after commit"):
            save(d, "我明天出差", old=first["id"])
        new = d.cards()[0]
        assert new["level"] == "S2" and new["expires"] > 0
        if expiry:
            d.vm.purge_expired(new["expires"])
    with closing(Desk(db)) as d:
        assert [c["id"] for c in d.cards()] == ([] if expiry else [new["id"]])
        assert not d.vm.probe_events([first["id"]])


def test_query_history_and_failure_do_not_persist():
    class Fake:
        def __call__(self, turns):
            raise OSError("not running")

        def complete(self, system, text, *, tokens):
            self.payload = json.loads(text)
            if "超时" in text:
                raise http.client.BadStatusLine("bad")
            return "虚构回答，不应留存"

    model = Fake()
    with closing(Desk(model=model)) as d:
        for q in ["一", "二", "三", "四", "五"]:
            command(d, "query", text=q)
        assert model.payload["同域上文"] == ["二", "三", "四"]
        assert "notice" in command(d, "query", text="超时", domain="schedule")
        assert not model.payload["同域上文"] and not d.cards()
        r = command(d, "query", text="登录密码是TEST1234")
        assert (
            not r["visible"]
            and not d.questions
            and "TEST1234" not in str(model.payload)
        )
        assert not d.vm.ledger.count()


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"text": "x" * 1025},
        {"op": "inspect", "text": ""},
        {"domain": "unknown"},
        {"op": "x"},
        {"op": "switch", "context": "invalid"},
    ],
)
def test_invalid_requests(desk, body):
    with pytest.raises(ValueError):
        desk.dispatch(body)
    assert not desk.cards()


def test_http_origin_nonce_and_same_host_required(desk):
    card = save(desk, "请保密，我的饮料少糖")
    with make_server(desk, 0) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            host = f"127.0.0.1:{srv.server_port}"

            def send(method, path, payload=None, **headers):
                with closing(http.client.HTTPConnection(host, timeout=3)) as c:
                    raw = None if method == "GET" else json.dumps(payload or {}).encode()
                    c.request(method, path, body=raw, headers=headers)
                    res = c.getresponse()
                    return res.status, res.read(), res.headers

            status, body, h = send("GET", "/")
            assert status == 200 and h["Cache-Control"] == "no-store"
            token = re.search(rb'<script nonce="([^"]+)"', body)[1].decode()
            valid = {"X-Desk": token, "Origin": "http://" + host}
            def post(**payload):
                status, data, _ = send("POST", "/api", payload, **valid)
                return status, json.loads(data)

            assert post()[1]["cards"] == []
            assert post(op="consent", expected_context=PRIVATE, draft="仅供测试",
                        draft_domain="food", id="", nonce="expired") == (
                400, {"error": "确认已失效，请重新检测"}
            )
            assert post(op="state", expected_context=PRIVATE)[1]["cards"][0]["id"] == card["id"]
            for op in ("state", "query", "clear", "delete"):
                code, body = post(op=op, expected_context=PUBLIC, id=card["id"], text="饮料")
                assert code == 409 and set(body) == {"error"}
            assert post(op="query", text="饮料")[0] == 409
            assert post(op="switch")[0] == 400
            assert post(op="switch", context=PUBLIC)[1]["cards"] == []
            assert post(op="clear", context=PRIVATE, expected_context=PUBLIC)[1]["context"] == PUBLIC
            assert post(op="delete", id=card["id"], expected_context=PUBLIC)[0] == 400
            assert post(op="switch", context=PRIVATE)[1]["cards"][0]["id"] == card["id"]
            preview = post(op="inspect", text="温水", expected_context=PRIVATE)[1]
            assert post(op="consent", nonce=preview["nonce"], expected_context=PRIVATE)[0] == 400
            for extra in [{"Origin": "null"}, {"Host": "not.local"}, {"X-Desk": "bad"}]:
                assert send("POST", "/api", **(valid | extra))[0] == 403
            # Split a rejected write across packets. A premature close may
            # reset the connection on Windows, losing the denial response.
            raw = json.dumps(dict(op="delete", expected_context=PRIVATE, id=card["id"])).encode()
            with closing(http.client.HTTPConnection(host, timeout=3)) as c:
                c.putrequest("POST", "/api")
                c.putheader("Content-Length", str(len(raw)))
                c.putheader("Origin", valid["Origin"])
                c.putheader("X-Desk", "invalid")
                c.endheaders(raw[:1])
                time.sleep(0.03)
                c.send(raw[1:])
                denied = c.getresponse()
                assert denied.status == 403 and denied.read() == b"{}"
            assert post(op="state", expected_context=PRIVATE)[1]["cards"][0]["id"] == card["id"]
        finally:
            srv.shutdown()
            thread.join()


@pytest.mark.parametrize("change", [{"draft": "更换输入"}, {"draft_domain": "travel"}, {"id": ""}])
def test_edited_draft_consent_is_specific_and_single_use(desk, change):
    prior = save(desk, "请保密，饮料少糖")
    proposal = command(desk, "inspect", text="常温饮料", id=prior["id"])
    fields = dict(nonce=proposal["nonce"], draft="常温饮料", draft_domain="food", id=prior["id"])
    with pytest.raises(ValueError):
        command(desk, "consent", public=True, **(fields | change))
    with pytest.raises(ValueError):
        command(desk, "consent", **fields)
    assert desk.cards() == [prior]


def test_example_resets_recent_turns_but_preserves_saved_memory(desk):
    saved = save(desk, "我喜欢喝温水")
    command(desk, "query", text="喝什么？")
    view = command(desk, "observe", text="请保密")
    assert view["turn_count"] == 1 and view["turn_domain"] == "food"
    result = command(desk, "inspect", text="常温饮料", fresh_input=True)
    assert result["turn_count"] == 0 and not desk.questions
    assert result["decision"]["level"] != "S3" and desk.cards() == [saved]


def test_replay_evidence():
    results = workflow.ROOT / "graduation/results"
    model_trial.check(results)
    workflow.verify(results)
