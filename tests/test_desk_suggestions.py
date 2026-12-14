"""Proposal and authorization are distinct. Exercise both through the real desk."""

from contextlib import closing

import pytest

from cognivm.abstraction import suggest
from cognivm.desk import PUBLIC, Desk, DeskInputError


@pytest.mark.parametrize(
    ("domain", "text", "code"),
    [
        ("food", "请保密，饮料少糖，最好无糖。", "less_sugar"),
        ("food", "咖啡不加糖", "less_sugar"),
        ("food", "不喝酒，吃饭清淡点", "less_salt"),
        ("food", "我不能吃花生", "no_peanut"),
        ("food", "请确认不含花生", "no_peanut"),
        ("travel", "请安排不爬楼的路线", "few_steps"),
        ("travel", "想找个安静的地方", "quiet"),
        ("schedule", "我明天预约了复查", "busy"),
    ],
)
def test_one_proposal_per_code(domain, text, code):
    assert suggest(text, domain).code == code


@pytest.mark.parametrize(
    ("domain", "text"),
    [
        ("food", "我不要少糖，要全糖"),
        ("food", "我不再控糖了"),
        ("food", "我不对花生过敏"),
        ("food", "我想少糖，也想少盐"),
        ("food", "饮料少糖？"),
        ("food", "少糖还是全糖"),
        ("food", "不需要清淡的菜了"),
        ("schedule", "复查已取消"),
        ("schedule", "我取消了明天的预约"),
        ("schedule", "挂号没有成功，已取消"),
        ("travel", "我不要安静的房间"),
        ("travel", "少走路，找安静的地方"),
        ("travel", "我需要少盐"),
        ("general", "我喜欢少糖"),
    ],
)
def test_no_new_proposal_for_corrections_conflicts_or_other_domains(domain, text):
    assert suggest(text, domain) is None


def save(desk, text, old=""):
    draft = desk.dispatch({"op": "inspect", "text": text, "id": old})
    return desk.dispatch({"op": "consent", "nonce": draft["nonce"]})["cards"][0]


def test_correction_retires_previous_grant_and_cannot_reuse_preview(tmp_path):
    db = tmp_path / "desk.db"
    with closing(Desk(db)) as desk:
        first = save(desk, "请保密，饮料少糖")
        desk.dispatch({"op": "grant", "id": first["id"], "preview": first["hint"]})
        new = save(desk, "我不要少糖，要全糖", first["id"])
        assert new["hint"] == "" and not new["granted"]
        with pytest.raises(DeskInputError, match="核对"):
            desk.dispatch({"op": "grant", "id": new["id"], "preview": first["hint"]})
    with closing(Desk(db)) as reopened:
        assert reopened.cards() == [new]
        reopened.dispatch({"op": "switch", "context": PUBLIC})
        assert not reopened.recall("饮料怎么选", "food")


def test_revoke_also_retires_duplicate_direct_grants_but_not_other_cards():
    with closing(Desk()) as desk:
        first = save(desk, "饮料少糖")
        other = save(desk, "菜要少盐")
        for card in (first, other):
            desk.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
        # Simulate duplicate old grants, without relying on timing two processes.
        desk.vm.ingest(
            "less_sugar",
            session_id="desk-old",
            domain="food",
            parent_event_ids=[first["id"]],
            impact_tags=["view"],
            immediate_confirm=True,
        )
        receipt = desk.dispatch({"op": "revoke", "id": first["id"]})
        assert (receipt["removed"], receipt["residual"]) == (2, 0)
        assert len(receipt["cards"]) == 2
        desk.dispatch({"op": "switch", "context": PUBLIC})
        assert desk.recall("晚饭", "food") == [other["hint"]]


@pytest.mark.parametrize("invalid", [None, "  ", {}])
def test_empty_local_generation_shows_the_actual_allowed_result(invalid):
    class Empty:
        def __call__(self, turns):
            return "S0"

        def complete(self, *args, **kwargs):
            return invalid

    with closing(Desk(model=Empty())) as desk:
        saved = save(desk, "我喜欢热茶")
        result = desk.dispatch({"op": "query", "text": "喝什么茶"})
        assert result["visible"] == [saved["text"]]
        assert saved["text"] in result["reply"]
        assert "仅显示筛选结果" in result["notice"]
