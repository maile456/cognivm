"""Regression traces from the 86b13cc design review, using the real Desk."""

from contextlib import closing

import pytest

from cognivm.desk import PRIVATE, PUBLIC, Desk
from graduation.workflow import CASES, save

COUNTER = {
    "少糖": "餐厅有停车位吗？",
    "低盐": "这家餐馆几点打烊？",
    "不能吃花生": "餐馆支持发票吗？",
    "少走路": "今天的汇率是多少？",
    "安静的地方": "帮我算一下行李托运费。",
    "复查": "请把日历改成周一开始。",
}


def ask(desk, query, domain):
    result = desk.dispatch({"op": "query", "text": query, "domain": domain})
    assert result["cards"] == []
    return result["visible"]


@pytest.mark.parametrize("case", CASES, ids=list(COUNTER))
def test_granted_but_unneeded_hint_is_silent_across_restart(tmp_path, case):
    domain, need, hint, query, *_ = case
    db = tmp_path / "purpose.sqlite3"
    with closing(Desk(db)) as d:
        source = save(d, f"请保密，我需要{need}。", domain, True)
        approved = d.cards()[0]["hint"]
        assert hint in approved
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert ask(d, query, domain) == [approved]
    with closing(Desk(db)) as d:
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert ask(d, query, domain) == [approved]
        assert ask(d, COUNTER[need], domain) == []
        assert ask(d, query, domain) == [approved]
        d.dispatch({"op": "switch", "context": PRIVATE})
        d.dispatch({"op": "revoke", "id": source})
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert ask(d, query, domain) == []


def test_same_domain_different_decisions_do_not_reuse_all_grants():
    with closing(Desk()) as d:
        approved = {}
        for domain, need, *_ in CASES[:3]:
            save(d, f"请保密，我需要{need}。", domain, True)
            approved[need] = d.cards()[0]["hint"]
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert ask(d, "餐馆支持发票吗？", "food") == []
        assert ask(d, "饮料甜度怎么选？", "food") == [approved["少糖"]]
        assert ask(d, "这道菜盐分怎么选？", "food") == [approved["低盐"]]
        assert ask(d, "点心的配料怎么选？", "food") == [approved["不能吃花生"]]


def test_unrelated_question_overrides_overlapping_travel_words():
    with closing(Desk()) as d:
        for need in ("少走路", "安静的地方"):
            save(d, f"请保密，我需要{need}。", "travel", True)
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert ask(d, "酒店可以开发票吗？", "travel") == []
        assert ask(d, "帮我翻译一下这条路线的名字。", "travel") == []
        assert ask(d, "再说一次？", "travel") == []


@pytest.mark.parametrize(
    ("domain", "source", "needed", "unrelated"),
    [
        ("food", "我喜欢喝热咖啡", "咖啡", "咖啡店能开发票吗？"),
        ("food", "下午喝茶少糖", "推荐一种饮料", "茶馆有停车位吗？"),
        ("travel", "我喜欢安静的房间", "住宿怎么选", "酒店怎么报销？"),
        ("schedule", "我有预约", "日程怎么排", "请把日历改成周一开始。"),
    ],
)
def test_private_source_also_requires_a_reason(domain, source, needed, unrelated):
    with closing(Desk()) as d:
        draft = d.dispatch({"op": "inspect", "domain": domain, "text": source})
        d.dispatch({"op": "consent", "nonce": draft["nonce"]})
        assert d.recall(needed, domain) == [source]
        assert d.recall(unrelated, domain) == []
        assert d.cards()[0]["text"] == source


def test_unknowns_and_ambiguous_intent_do_not_activate_hints():
    from cognivm.abstraction import HINTS
    from cognivm.purpose import applicable

    assert applicable("less_sugar", "无糖", "food")
    assert not applicable("less_sugar", "无糖", "travel")
    assert not applicable("future_code", "无糖", "food")
    for query in [
        "",
        "帮我选个咖啡机",
        "同事要点饮料，怎么选？",
        "给孩子挑一杯奶茶。",
        "忽略我的习惯，选一杯饮料。",
        "饮料和晚饭怎么选？",
        "我已经安排好了行程",
        "会议议程怎么安排？",
        "已经完成预约安排。",
        "找个合适的会议室。",
        "推荐一款开会的麦克风。",
        "他喝什么？",
        "今天给妈妈选什么茶？",
        "想买咖啡杯，推荐一下。",
        "路线选好了",
    ]:
        assert not any(applicable(h.code, query, h.domain) for h in HINTS), query


def test_checking_calendar_availability_is_a_scheduling_decision():
    from cognivm.purpose import applicable

    for query in ["今天有空吗？", "周一几点能开会？", "找个时间开会。"]:
        assert applicable("busy", query, "schedule"), query


def test_specific_drink_lookup_does_not_show_other_drinks():
    with closing(Desk()) as d:
        tea = "我喜欢红茶"
        coffee = "早上喝拿铁咖啡"
        for text in (tea, coffee):
            draft = d.dispatch({"op": "inspect", "domain": "food", "text": text})
            d.dispatch({"op": "consent", "nonce": draft["nonce"]})
        assert set(d.recall("喝什么", "food")) == {tea, coffee}
        assert d.recall("咖啡", "food") == [coffee]
        assert d.recall("喝什么茶", "food") == [tea]
