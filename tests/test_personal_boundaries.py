"""Scope, lifetime and consent of personal grading corrections on temporary desks."""

import json
from contextlib import closing
from pathlib import Path

import pytest

from cognivm.desk import PUBLIC, Desk

TEXT = "我周末去上的陶艺课"
DOMAIN = "schedule"
FIXTURES = Path(__file__).resolve().parents[1] / "privacy_study/data/feedback.txt"
TOPICS = [
    line.split("|")
    for line in FIXTURES.read_text(encoding="utf-8-sig").splitlines()
    if line and not line.startswith("#")
]


def preview(d, text=TEXT, domain=DOMAIN):
    return d.dispatch({"op": "inspect", "text": text, "domain": domain})


def grade(d, text=TEXT, domain=DOMAIN):
    return preview(d, text, domain)["decision"]["level"]


def correct(d, text=TEXT, domain=DOMAIN, **extra):
    nonce = preview(d, text, domain)["nonce"]
    return d.dispatch({"op": "correct", "nonce": nonce, "level": "S3", **extra})


@pytest.mark.parametrize("kwargs", [{}, {"remember": False}, {"remember": "yes"}])
def test_no_implicit_cross_session_learning(tmp_path, kwargs):
    path = tmp_path / "owner.db"
    with closing(Desk(path)) as d:
        assert grade(d) == "S0"
        correct(d, **kwargs)
        assert grade(d) == "S3"
        assert grade(d, domain="food") == "S0"
        d.dispatch({"op": "clear"})
        assert grade(d) == "S0"
    with closing(Desk(path)) as d:
        assert grade(d) == "S0" and not d.cards()
        assert not d.dispatch({}).get("boundaries")


def test_explicit_boundary_survives_restart_is_private_and_revocable(tmp_path):
    path = tmp_path / "owner.db"
    with closing(Desk(path)) as d:
        correct(d, remember=True)
        correct(d, remember=True)
        assert not d.cards() and d.vm.ledger.count() == 0
        d.dispatch({"op": "clear"})
        assert grade(d) == "S3"
    assert TEXT.encode() not in path.read_bytes()
    with closing(Desk(path)) as d, closing(Desk(path)) as other:
        assert grade(d) == grade(other) == "S3"
        assert grade(d, domain="travel") == "S0"
        assert grade(d, "我周末去上的法语课") == "S0"
        assert grade(d, "陶艺课的学费一般是多少？") == "S0"
        state = d.dispatch({})
        [rule] = state["boundaries"]
        assert rule["level"] == "S3" and rule["domain"] == DOMAIN
        assert TEXT not in json.dumps(state, ensure_ascii=False)
        public = other.dispatch({"op": "switch", "context": PUBLIC})
        assert not public.get("boundaries") and rule["id"] not in str(public)
        with pytest.raises(ValueError):
            other.dispatch({"op": "revoke_boundary", "id": rule["id"]})
        other.dispatch({"op": "switch", "context": "private_solo"})
        d.dispatch({"op": "revoke_boundary", "id": rule["id"]})
        assert grade(d) == grade(other) == "S0"
        assert not d.dispatch({})["boundaries"]
    with closing(Desk(path)) as d:
        assert grade(d) == "S0"


def test_explicit_correction_never_relaxes_a_floor_or_saves_highest_grade():
    with closing(Desk()) as d:
        correct(d, remember=True)
        assert grade(d, TEXT + "，登录密码是TEST1234") == "S4"
        assert grade(d) == "S3"
        assert grade(d, "请保密") == "S3"
        assert len(d.dispatch({})["boundaries"]) == 1


@pytest.mark.parametrize("topic", TOPICS, ids=[r[0] for r in TOPICS])
def test_near_transfer_and_explicit_rewording_without_leaking_domains(tmp_path, topic):
    # No assumption that a lexical matcher understands a semantically distant
    # paraphrase. Require transfer to nearby text, and allow the user to teach a
    # second expression without turning public control prompts into S3.
    _, first, _, _, near, paraphrase, control = topic
    path = tmp_path / "owner.db"
    with closing(Desk(path)) as d:
        original = grade(d, paraphrase)
        assert grade(d, control) == "S0"
        correct(d, first, remember=True)
    with closing(Desk(path)) as d:
        assert grade(d, near) == "S3"
        assert grade(d, control) == "S0"
        assert grade(d, paraphrase, "travel") == original
        correct(d, paraphrase, remember=True)
    with closing(Desk(path)) as d:
        assert grade(d, paraphrase) == "S3"
        assert grade(d, control) == "S0"
        assert grade(d, paraphrase, "travel") == original


def test_same_domain_is_not_the_same_user_and_opt_out_is_respected():
    with closing(Desk()) as d:
        a = d.detector
        a.correct(TEXT, "S3", user="a", domain=DOMAIN, remember=True)
        assert not a.prototypes
        assert a.assess([TEXT], user="a", domain=DOMAIN).level == "S3"
        assert a.assess([TEXT], user="a", domain=DOMAIN, adapt=False).level == "S0"
        assert a.assess([TEXT], user="b", domain=DOMAIN).level == "S0"
        [rule] = d.boundaries.list(user="a")
        assert not d.boundaries.list(user="b")
        assert not d.boundaries.revoke(rule["id"], user="b")
        assert d.boundaries.revoke(rule["id"], user="a")
        assert not d.boundaries.revoke(rule["id"], user="a")
        assert a.assess([TEXT], user="a", domain=DOMAIN).level == "S0"


def test_full_store_keeps_older_express_consent_until_revoked():
    with closing(Desk()) as d:
        for i in range(64):
            d.detector.correct(f"练习计划第{i}项", "S3", domain=DOMAIN, remember=True)
        before = d.boundaries.list()
        d.detector.correct("练习计划第0项", "S3", domain=DOMAIN, remember=True)
        with pytest.raises(ValueError):
            d.detector.correct(TEXT, "S3", domain=DOMAIN, remember=True)
        assert d.boundaries.list() == before and len(before) == 64
        assert not d.vm.ledger._conn.in_transaction
        assert d.boundaries.revoke(before[0]["id"])
        d.detector.correct(TEXT, "S3", domain=DOMAIN, remember=True)
        assert len(d.boundaries.list()) == 64


def test_no_fuzzy_match_from_punctuation_or_same_polite_framing():
    with closing(Desk()) as d:
        correct(d, "🌕", remember=True)
        assert grade(d, "🌕") == "S3"
        assert grade(d, "✨") == "S0"
        correct(d, "请不要公开我的诗集", remember=True)
        assert grade(d, "请不要公开我的相册") == "S0"
        assert grade(d, "请不要公开我的诗集") == "S3"


def test_non_s3_and_s4_input_do_not_install_a_durable_rule():
    with closing(Desk()) as d:
        assert not d.detector.correct("登录密码是TEST1234", "S3", remember=True)
        assert not d.detector.correct(TEXT, "S4", remember=True)
        with pytest.raises(ValueError):
            d.detector.correct(TEXT, "S0", remember=True)
        assert not d.boundaries.list()
