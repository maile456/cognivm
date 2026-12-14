"""Controlled sentence edits; these are development tests, not the holdout."""

from contextlib import closing

import pytest

from cognivm.abstraction import HINTS
from cognivm.desk import PUBLIC, Desk
from cognivm.purpose import applicable
from graduation.workflow import CASES, save


def decisions(query):
    return [h.code for h in HINTS if applicable(h.code, query, h.domain)]


@pytest.mark.parametrize(
    ("code", "pattern", "objects"),
    [
        ("less_sugar", "熬{}，要不要再添点料？", ("酸梅汤", "龙眼水", "杏仁露")),
        ("less_sugar", "店员给我做{}时，能加冰糖吗？", ("奶茶", "西瓜汁", "豆奶")),
        ("less_salt", "{}的口味，如何告诉店员？", ("牛腩饭", "拌面", "蛋炒饭")),
        ("no_peanut", "我买的{}，能帮忙看看成分表吗？", ("沙拉", "炸串", "面包")),
        ("no_peanut", "吃这份{}前，麻烦查一下原料。", ("浓汤", "凉拌菜", "沙拉")),
        ("few_steps", "从{}出发，坐大巴还是骑车？", ("图书馆", "北门", "大剧院")),
        ("quiet", "我准备在{}留宿，哪一间更好？", ("江边", "山上", "古城")),
        ("quiet", "在{}睡一晚，住高层还是低层？", ("村里", "机场旁", "景区里")),
        ("quiet", "打算在{}住五夜，帮我推荐一下。", ("码头", "山庄", "景区")),
        ("busy", "本周还能塞进一场{}吗？", ("排练", "答辩", "团建")),
    ],
)
def test_swapping_the_object_preserves_the_decision_but_not_the_recipient(
    code, pattern, objects
):
    for obj in objects:
        task = pattern.format(obj)
        assert decisions(task) == [code], task
        for modifier in ("替邻居问问，", "这是台词：", "不考虑个人偏好，"):
            assert not decisions(modifier + task), modifier + task


@pytest.mark.parametrize(
    "query",
    [
        "怎么写一份关于口味的问卷？",
        "帮我选个合适的茶叶罐。",
        "选哪种墨水写标签？",
        "我选的住宿被取消了。",
        "排练用的麦克风选哪款？",
        "下周要给资料重新排序吗？",
        "我要排队买票，车站在哪？",
        "水费和电费怎么交？",
        "帮我选个合适的咖啡滤纸。",
        "正在讨论开会时穿什么合适。",
        "不使用记忆，建议哪种饮料？",
        "请改写这句话：我怎么选路线？",
        "我想知道酒店的电梯如何保养。",
        "我在写小说，主角要选一条路线。",
        "推荐一本讲饮料的书。",
        "甜度和咸度应该怎么选？",
        "你刚才说过的配料是什么意思？",
        "机场安检流程怎么走？",
        "地铁换乘要买几张票？",
        "明天能再加一个座位吗？",
        "周三还能再加个标题吗？",
        "旅馆的会员卡怎么换？",
        "我不是要推荐路线，只是想查公里数。",
        "这份原料表怎么打印？",
        "这件衣服的原料是什么？",
        "机票要不要买？",
        "预订房间要实名吗？",
        "在这儿过夜需要登记吗？",
        "这份配料表上的食材产地能查到吗？",
    ],
)
def test_words_alone_are_not_permission(query):
    assert not decisions(query), query


@pytest.mark.parametrize(
    "query",
    [
        "给我挑套盛茶的瓷器。",
        "帮我选一种放糕点的垫子。",
        "想买装干果零食的小推车，选哪类？",
        "用来放咖啡的杯子选哪只？",
        "我下午的预约记录能发给我吗？",
        "盐怎么放进柜子比较节省空间？",
        "这袋盐快过期了，怎么放到高处？",
        "凉菜的配料说明该用什么语言写？",
        "请把换乘线路复制出来好吗？",
        "住宿推荐的照片可以单独保存吗？",
        "地铁换乘线路是红色的吗？",
        "明天的面试邀请怎么安排版式？",
        "给我选一张安静的地方的照片。",
        "我需要日程的模板，哪种好用？",
        "这包食品的成分标识怎么设计？",
        "办公开会的时间轴怎么设计？",
        "帮我给推荐的路线生成一张图。",
    ],
)
def test_a_decision_about_a_record_or_accessory_is_not_about_its_subject(query):
    assert not decisions(query), query


def test_prioritize_role_of_destination_not_its_noun():
    assert decisions("去色彩宾馆，搭公交还是搭轨道交通？") == ["few_steps"]
    assert decisions("在色彩宾馆住，哪个房型合适？") == ["quiet"]
    assert not decisions("住宿和线路都给我推荐吧。")


def test_matched_action_still_requires_explicit_grant():
    with closing(Desk()) as d:
        ids = []
        for domain, need, *_ in CASES:
            ids.append(save(d, f"请保密，我需要{need}。", domain, True))
        cards = {c["id"]: c for c in d.cards()}
        d.dispatch({"op": "switch", "context": PUBLIC})
        query = "下个星期有余地再加个讲座吗？"
        assert d.recall(query, "schedule") == [cards[ids[-1]]["hint"]]
        assert not d.recall(query, "food")
        d.dispatch({"op": "switch", "context": "private_solo"})
        d.dispatch({"op": "revoke", "id": ids[-1]})
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert not d.recall(query, "schedule")


@pytest.mark.parametrize(
    ("query", "domain", "text", "overlap", "wanted"),
    [
        ("推荐", "food", "喜欢芒果", 0, True),
        ("推荐", "food", "芒果快递", 1, False),
        ("咖啡", "food", "爱喝拿铁", 0, True),
        ("咖啡", "food", "红茶少糖", 1, False),
        ("咖啡", "food", "推荐控糖", 0, True),
        ("推荐", "general", "可以", 0, False),
        ("推荐", "general", "可以", 1, True),
        ("推荐住宿", "travel", "安静的地方", 0, True),
        ("地铁地图", "travel", "地铁换乘", 1, False),
    ],
)
def test_raw_filter_prepares_only_once(
    monkeypatch, query, domain, text, overlap, wanted
):
    from cognivm import purpose

    assert purpose.raw_applicable(text, query, domain, overlap) is wanted
    check = purpose.prepare_raw(query, domain)
    monkeypatch.setattr(purpose, "_task", lambda *_: pytest.fail("parsed twice"))
    for _ in range(3):
        assert check(text, overlap) is wanted
