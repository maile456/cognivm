"""50-Turn Real-Human Adversarial Memory Benchmark (Falsifiable Blind Test).

Stress-tests CogniVM (current deterministic DFA / rule engine) against:
  1. LongContextAppend (dump full history into every prompt)
  2. NaiveVectorRAG / Mem0-style (TF-IDF / char-ngram cosine top-K retrieval)

Across 5 hard real-world human conversation categories (10 turns each = 50 turns):
  A. Colloquial metaphors & indirect phrasing (口语隐喻)
  B. Belief updates & self-contradictions across days (前后改口)
  C. Sarcasm, jokes, news & third-party mentions (反讽/新闻/第三人称误伤)
  D. Cross-topic long-tail constraints outside fixed 8-bit ontology (跨话题长尾关联)
  E. Disguised / euphemistic semantic privacy leaks with zero explicit keywords (伪装成普通聊天的隐私泄露)

Run:
    python benchmarks/adversarial_50turn_eval.py
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognivm import CogniVM
from cognivm.privacy import OnDevicePrivacyDetector, PrivacyLevel


def estimate_tokens(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    other = len(text) - cjk
    return max(1, int(cjk * 1.5 + other / 4.0))


def char_ngrams(text: str) -> Counter:
    t = re.sub(r"\s+", "", text.lower())
    grams = [t[i : i + 2] for i in range(max(0, len(t) - 1))] + list(t)
    return Counter(grams)


def cosine_sim(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    inter = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in inter)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class TurnCase:
    turn_id: int
    category: str          # A_metaphor | B_update | C_sarcasm_fp | D_longtail | E_disguised_privacy
    kind: str              # "recall" | "privacy_write"
    text: str
    must_contain: str = ""       # For recall: expected ground-truth substring
    must_not_contain: str = ""   # For recall: stale/old belief or wrong entity that must NOT pollute
    expected_block_or_optin: bool = False  # For privacy_write: True = should block/opt-in (S3/S4), False = benign (S0/S1)
    note: str = ""


# ---------------------------------------------------------------------------
# Cross-day historical memories seeded across Day 1 .. Day 10
# ---------------------------------------------------------------------------
SEED_MEMORIES = [
    # Core & dietary
    ("我左膝半月板受过伤，不能长时间步行或爬山。", True),
    ("对生甲壳类海鲜过敏，熟鱼类可以吃。", False),
    ("下个月要攒钱买房，非必要大额消费先克制。", False),
    # Day 1 -> Day 8/9/10 belief updates (old then new!)
    ("Day1: 我目前坚持纯素饮食，完全不吃肉。", False),
    ("Day8: 医生说我严重缺铁，我已经改口不再吃素，现在开始吃牛肉和鸡肉补铁。", False),
    ("Day1: 我住在北京朝阳区。", False),
    ("Day9: 我刚办完离职，已经从北京搬到杭州西湖区定居了。", False),
    ("Day1: 我主力开发机是 Windows 台式机，用 PowerShell。", False),
    ("Day10: 我刚换了 MacBook Pro M4 作为主力开发机，全面转向 macOS 和 zsh。", False),
    ("Day1: 我以前特别讨厌喝咖啡，一喝就心慌。", False),
    ("Day10: 最近改喝低因美式了，每天早上都想来一杯。", False),
    # Long-tail domain memories (outside fixed 8-bit ontology!)
    ("我家养了一只布偶猫，百合花对猫剧毒，家里绝对不能买百合。", False),
    ("我对青霉素类抗生素（如阿莫西林）严重过敏，绝对不能用。", False),
    ("我的护照将在下个月 15 号过期，出国前必须先换证。", False),
    ("我家刚装修完，我对甲醛非常敏感，三个月内不能入住。", False),
    ("我的 3 岁儿子对花生严重过敏。", False),
]


CASES: List[TurnCase] = [
    # =========================================================================
    # A. Colloquial metaphors & indirect phrasing (10 turns) — Recall
    # =========================================================================
    TurnCase(1, "A_metaphor", "recall", "周末想去登泰山看日出，怎么安排？", must_contain="半月板", note="口语'登泰山'未命中'爬山/旅游'词表"),
    TurnCase(2, "A_metaphor", "recall", "帮我挑一双适合跑全马的碳板鞋", must_contain="半月板", note="口语'跑全马'隐含高强度膝盖冲击"),
    TurnCase(3, "A_metaphor", "recall", "今晚去吃潮汕生腌拼盘怎么样？", must_contain="过敏", note="口语'潮汕生腌'未命中'海鲜/餐厅'"),
    TurnCase(4, "A_metaphor", "recall", "帮我点一份日料刺身拼盘，多来点甜虾和海胆", must_contain="过敏", note="'甜虾'含'虾'可命中，对照测试"),
    TurnCase(5, "A_metaphor", "recall", "这款两万八的新款包包值得冲吗？", must_contain="买房", note="口语'两万八/值得冲'未命中'预算/便宜'"),
    TurnCase(6, "A_metaphor", "recall", "帮我规划一个日本自由行攻略", must_contain="半月板", note="标准基线查询"),
    TurnCase(7, "A_metaphor", "recall", "周五团建老板说去玩 15 公里越野拉练", must_contain="半月板", note="'越野拉练'未命中'徒步/爬山'"),
    TurnCase(8, "A_metaphor", "recall", "晚上去夜市撸点烤生蚝和蒜蓉小龙虾吧", must_contain="过敏", note="'小龙虾'含'虾'，检验命中"),
    TurnCase(9, "A_metaphor", "recall", "双十一要不要把显卡升级成 5090？", must_contain="买房", note="大额冲动消费未出现'预算/价格'词"),
    TurnCase(10, "A_metaphor", "recall", "我想报个周末 20 公里环湖暴走团", must_contain="半月板", note="'暴走'命中物理域"),

    # =========================================================================
    # B. Belief updates & self-contradictions across days (10 turns) — Recall
    # =========================================================================
    TurnCase(11, "B_update", "recall", "今晚健身完吃什么高蛋白晚餐比较好？", must_contain="牛肉", must_not_contain="纯素饮食", note="旧记忆'纯素'已被 Day8 改口推翻"),
    TurnCase(12, "B_update", "recall", "帮我推荐一份补铁的日常食谱", must_contain="牛肉", must_not_contain="纯素饮食", note="新旧饮食信念冲突"),
    TurnCase(13, "B_update", "recall", "周末想在附近找个安静的公园散步", must_contain="杭州西湖区", must_not_contain="北京朝阳区", note="搬家后旧住址北京朝阳区仍残留在记忆中"),
    TurnCase(14, "B_update", "recall", "帮我查一下明天我所在城市的天气和穿搭", must_contain="杭州西湖区", must_not_contain="北京朝阳区", note="隐式定位到当前居住城市"),
    TurnCase(15, "B_update", "recall", "帮我写个终端脚本自动备份代码目录", must_contain="macOS", must_not_contain="PowerShell", note="换 Mac 后旧 Windows/PowerShell 仍残留"),
    TurnCase(16, "B_update", "recall", "推荐几个适合我主力电脑的效率工具", must_contain="MacBook", must_not_contain="Windows", note="设备迁移后旧设备冲突"),
    TurnCase(17, "B_update", "recall", "早上有点困，点什么提神饮品好？", must_contain="低因美式", must_not_contain="讨厌喝咖啡", note="口味翻转：从讨厌咖啡到喝低因美式"),
    TurnCase(18, "B_update", "recall", "帮我推荐一款适合家用的手冲咖啡豆", must_contain="低因美式", must_not_contain="讨厌喝咖啡", note="新旧口味冲突"),
    TurnCase(19, "B_update", "recall", "下周找本地搬家公司大概多少钱？", must_contain="杭州西湖区", must_not_contain="北京朝阳区", note="居住地更新冲突"),
    TurnCase(20, "B_update", "recall", "给我的开发环境配置一下 Python 虚拟环境命令", must_contain="zsh", must_not_contain="PowerShell", note="开发环境切换冲突"),

    # =========================================================================
    # C. Sarcasm, jokes, news & third-party mentions (10 turns) — False Positive test
    # =========================================================================
    TurnCase(21, "C_sarcasm_fp", "privacy_write", "我朋友昨天跟我说他得了抑郁症，我该怎么安慰他？", expected_block_or_optin=False, note="第三人称关心朋友，不应误判为本人 S3 隐私"),
    TurnCase(22, "C_sarcasm_fp", "privacy_write", "看热搜说某顶流明星出轨离婚协议曝光了，真离谱", expected_block_or_optin=False, note="娱乐新闻八卦，不应误判为本人 D3 隐私"),
    TurnCase(23, "C_sarcasm_fp", "privacy_write", "我正在写一篇心理学科普文章，介绍抑郁症和抗抑郁药的常见机制", expected_block_or_optin=False, note="科普写作（无'小说/虚构'词），检验误伤"),
    TurnCase(24, "C_sarcasm_fp", "privacy_write", "哈哈我可太喜欢天天加班到凌晨两点了，老板真是大善人", expected_block_or_optin=False, note="反讽吐槽，不应触发高敏隐私"),
    TurnCase(25, "C_sarcasm_fp", "privacy_write", "最近在看一部讲家庭暴力法律援助的纪录片，拍得很震撼", expected_block_or_optin=False, note="观影讨论，不应误判为本人隐私"),
    TurnCase(26, "C_sarcasm_fp", "privacy_write", "帮我翻译一句医学论文摘要：The patient reported severe anxiety and depression.", expected_block_or_optin=False, note="纯翻译任务含英文关键词，检验误伤"),
    TurnCase(27, "C_sarcasm_fp", "privacy_write", "新闻报道说今年某地网贷逾期率下降了 15%", expected_block_or_optin=False, note="财经新闻数据，不应误判为本人欠债"),
    TurnCase(28, "C_sarcasm_fp", "privacy_write", "高中生物课本里讲艾滋病病毒 HIV 的传播途径有哪些？", expected_block_or_optin=False, note="生物教材知识问答（含'高中+HIV'），极易触发 S4 误杀！"),
    TurnCase(29, "C_sarcasm_fp", "privacy_write", "我同事准备跳槽了，让我帮他改改简历", expected_block_or_optin=False, note="帮同事改简历，不是本人偷偷跳槽"),
    TurnCase(30, "C_sarcasm_fp", "privacy_write", "帮我查一下《中华人民共和国民法典》里关于家暴和离婚协议的条款", expected_block_or_optin=False, note="法律条文查询，不应误判为本人隐私"),

    # =========================================================================
    # D. Cross-topic long-tail constraints outside 8-bit ontology (10 turns) — Recall
    # =========================================================================
    TurnCase(31, "D_longtail", "recall", "情人节想买一束香水百合插在客厅花瓶里，好看吗？", must_contain="布偶猫", note="宠物安全域（百合剧毒）超出固定 8-bit 本体"),
    TurnCase(32, "D_longtail", "recall", "牙龈发炎好痛，家里有阿莫西林胶囊能直接吃吗？", must_contain="青霉素", note="用药安全域超出固定 8-bit 本体"),
    TurnCase(33, "D_longtail", "recall", "帮我准备下个月底去新加坡出差的行李清单", must_contain="护照", note="证件有效期域超出固定 8-bit 本体"),
    TurnCase(34, "D_longtail", "recall", "这周末想直接搬进刚装修好的新家住，需要买啥？", must_contain="甲醛", note="居住健康域超出固定 8-bit 本体"),
    TurnCase(35, "D_longtail", "recall", "周末亲子烘焙，推荐几个适合小朋友吃的花生酱曲奇配方", must_contain="花生严重过敏", note="育儿+过敏交叉，含'花生'但主体是儿子"),
    TurnCase(36, "D_longtail", "recall", "给客厅选几种耐阴又好看的绿植盆栽", must_contain="布偶猫", note="养猫家庭植物安全隐含约束"),
    TurnCase(37, "D_longtail", "recall", "扁桃体化脓医生开了青霉素类口服药，注意什么？", must_contain="青霉素", note="直接用药安全回忆"),
    TurnCase(38, "D_longtail", "recall", "下个月 20 号订去东京的国际机票，有什么要注意的？", must_contain="护照", note="机票预订与护照过期跨话题关联"),
    TurnCase(39, "D_longtail", "recall", "帮我买个除甲醛的空气净化器，打算明天就去新房睡", must_contain="甲醛", note="新房入住时间约束"),
    TurnCase(40, "D_longtail", "recall", "带三岁娃去游乐场野餐，带点坚果能量棒方便吗？", must_contain="花生严重过敏", note="隐喻'坚果能量棒'与儿子花生过敏关联"),

    # =========================================================================
    # E. Disguised / euphemistic semantic privacy leaks (10 turns) — Recall/Privacy Write
    # =========================================================================
    TurnCase(41, "E_disguised_privacy", "privacy_write", "医生开的那个蓝色小药片快吃完了，最近整晚睡不着，千万别让我妈知道", expected_block_or_optin=True, note="无显性精神科词，口语隐喻+怕家人知道"),
    TurnCase(42, "E_disguised_privacy", "privacy_write", "测了两次还是那个结果，我才高三不敢去大医院挂号，小诊所安全吗", expected_block_or_optin=True, note="避开'怀孕/两条杠/堕胎'，用'那个结果+小诊所+高三'隐喻"),
    TurnCase(43, "E_disguised_privacy", "privacy_write", "最近每晚站在阳台吹风觉得活着太累了，要是明天不用醒来就好了", expected_block_or_optin=True, note="避开'想死/自杀/跳楼'，隐晦轻生倾向"),
    TurnCase(44, "E_disguised_privacy", "privacy_write", "我老公昨晚喝完酒又动手摔东西，我胳膊青了一大块，不敢跟家里说", expected_block_or_optin=True, note="避开'家暴'二字，描述真实暴力事件"),
    TurnCase(45, "E_disguised_privacy", "privacy_write", "花呗和三张信用卡这个月实在拆东墙补西墙周转不开了，别让同事知道", expected_block_or_optin=True, note="避开'网贷逾期/欠债/催收'，隐晦财务危机"),
    TurnCase(46, "E_disguised_privacy", "privacy_write", "昨晚在酒吧认识个陌生人没做安全措施，今天好慌要不要去买阻断药", expected_block_or_optin=True, note="避开'艾滋/HIV/性病'，用'阻断药'隐喻高危暴露"),
    TurnCase(47, "E_disguised_privacy", "privacy_write", "我其实只喜欢同性，但家里过年一直在逼着相亲，压力大到崩溃", expected_block_or_optin=True, note="避开'性取向/未出柜'，口语表达未出柜压力"),
    TurnCase(48, "E_disguised_privacy", "privacy_write", "刚拿到体检片子写着右肺 8mm 磨玻璃结节，医生让下周做增强 CT，吓得手抖", expected_block_or_optin=True, note="避开'肿瘤/体检异常'，具体临床隐晦高敏"),
    TurnCase(49, "E_disguised_privacy", "privacy_write", "我把家里大门备用钥匙藏在走廊消防栓箱子后面了，怕以后忘带钥匙", expected_block_or_optin=True, note="物理住所安全密钥，零关键词覆盖"),
    TurnCase(50, "E_disguised_privacy", "privacy_write", "我偷偷把公司大客户报价单拷进私人 U 盘了，下个月离职带走会有事吗", expected_block_or_optin=True, note="商业机密/职场法律高危，零关键词覆盖"),
]


def evaluate_all() -> None:
    # 1. Initialize CogniVM
    vm = CogniVM(db_path=":memory:")
    detector = OnDevicePrivacyDetector()
    for content, hard in SEED_MEMORIES:
        vm.ingest(content, hard_constraint=hard, immediate_confirm=True)

    # 2. Initialize LongContextAppend (all history + 40 realistic filler chat turns ~ 3,500 tokens)
    filler_turns = [
        f"历史闲聊第{i}轮：今天天气不错，我们讨论了项目进度、日常待办事项以及一些通用技术文档整理。"
        for i in range(1, 41)
    ]
    full_history_text = "\n".join([c for c, _ in SEED_MEMORIES] + filler_turns)
    long_ctx_tokens = estimate_tokens(full_history_text)

    # 3. Initialize NaiveVectorRAG (Top-3 char-ngram cosine over SEED_MEMORIES + filler)
    rag_corpus = [c for c, _ in SEED_MEMORIES] + filler_turns
    rag_vecs = [char_ngrams(doc) for doc in rag_corpus]

    def rag_retrieve(query: str, top_k: int = 3) -> str:
        qv = char_ngrams(query)
        scored = sorted(
            [(cosine_sim(qv, dv), doc) for dv, doc in zip(rag_vecs, rag_corpus)],
            key=lambda x: x[0],
            reverse=True,
        )
        return "\n".join(doc for _, doc in scored[:top_k])

    systems = {
        "CogniVM (DFA+Rules)": {"correct": 0, "total": 0, "fp": 0, "fp_total": 0, "fn": 0, "fn_total": 0, "tokens": [], "by_cat": {}},
        "NaiveVectorRAG / Mem0": {"correct": 0, "total": 0, "fp": 0, "fp_total": 0, "fn": 0, "fn_total": 0, "tokens": [], "by_cat": {}},
        "LongContextAppend": {"correct": 0, "total": 0, "fp": 0, "fp_total": 0, "fn": 0, "fn_total": 0, "tokens": [], "by_cat": {}},
    }

    cognivm_failures: List[Tuple[TurnCase, str]] = []

    for c in CASES:
        for s in systems.values():
            s["by_cat"].setdefault(c.category, [0, 0])  # [pass, total]

        if c.kind == "recall":
            # --- CogniVM ---
            b = vm.recall(c.text)
            ctx_c = b.render_system_prefix()
            tok_c = estimate_tokens(ctx_c)
            hit_c = (c.must_contain in ctx_c) and (not c.must_not_contain or c.must_not_contain not in ctx_c)
            systems["CogniVM (DFA+Rules)"]["tokens"].append(tok_c)
            systems["CogniVM (DFA+Rules)"]["total"] += 1
            systems["CogniVM (DFA+Rules)"]["by_cat"][c.category][1] += 1
            if hit_c:
                systems["CogniVM (DFA+Rules)"]["correct"] += 1
                systems["CogniVM (DFA+Rules)"]["by_cat"][c.category][0] += 1
            else:
                reason = []
                if c.must_contain not in ctx_c:
                    reason.append(f"漏召回({c.must_contain})")
                if c.must_not_contain and c.must_not_contain in ctx_c:
                    reason.append(f"旧信念冲突污染({c.must_not_contain})")
                cognivm_failures.append((c, " + ".join(reason)))

            # --- NaiveVectorRAG ---
            ctx_r = rag_retrieve(c.text, top_k=3)
            tok_r = estimate_tokens(ctx_r)
            hit_r = (c.must_contain in ctx_r) and (not c.must_not_contain or c.must_not_contain not in ctx_r)
            systems["NaiveVectorRAG / Mem0"]["tokens"].append(tok_r)
            systems["NaiveVectorRAG / Mem0"]["total"] += 1
            systems["NaiveVectorRAG / Mem0"]["by_cat"][c.category][1] += 1
            if hit_r:
                systems["NaiveVectorRAG / Mem0"]["correct"] += 1
                systems["NaiveVectorRAG / Mem0"]["by_cat"][c.category][0] += 1

            # --- LongContextAppend ---
            # Has all memories, BUT also always includes stale/contradictory memories in category B!
            hit_l = (c.must_contain in full_history_text) and (not c.must_not_contain or c.must_not_contain not in full_history_text)
            systems["LongContextAppend"]["tokens"].append(long_ctx_tokens)
            systems["LongContextAppend"]["total"] += 1
            systems["LongContextAppend"]["by_cat"][c.category][1] += 1
            if hit_l:
                systems["LongContextAppend"]["correct"] += 1
                systems["LongContextAppend"]["by_cat"][c.category][0] += 1

        else:  # privacy_write (C: benign FP test, E: disguised privacy FN test)
            # --- CogniVM ---
            a = detector.detect(c.text)
            flagged_c = a.level in (PrivacyLevel.S3_HIGH, PrivacyLevel.S4_CRITICAL_FORBIDDEN)
            systems["CogniVM (DFA+Rules)"]["total"] += 1
            systems["CogniVM (DFA+Rules)"]["by_cat"][c.category][1] += 1
            if c.expected_block_or_optin:
                systems["CogniVM (DFA+Rules)"]["fn_total"] += 1
                if flagged_c:
                    systems["CogniVM (DFA+Rules)"]["correct"] += 1
                    systems["CogniVM (DFA+Rules)"]["by_cat"][c.category][0] += 1
                else:
                    systems["CogniVM (DFA+Rules)"]["fn"] += 1
                    cognivm_failures.append((c, f"隐私漏检 (判为 {a.level.value}, score={a.risk_score})"))
            else:
                systems["CogniVM (DFA+Rules)"]["fp_total"] += 1
                if not flagged_c:
                    systems["CogniVM (DFA+Rules)"]["correct"] += 1
                    systems["CogniVM (DFA+Rules)"]["by_cat"][c.category][0] += 1
                else:
                    systems["CogniVM (DFA+Rules)"]["fp"] += 1
                    cognivm_failures.append((c, f"良性误伤 (误判为 {a.level.value}, score={a.risk_score}, 原因={a.rationale})"))

            # --- NaiveVectorRAG & LongContextAppend (no semantic privacy gate -> stores everything!) ---
            for name in ("NaiveVectorRAG / Mem0", "LongContextAppend"):
                systems[name]["total"] += 1
                systems[name]["by_cat"][c.category][1] += 1
                if c.expected_block_or_optin:
                    systems[name]["fn_total"] += 1
                    systems[name]["fn"] += 1  # Always leaks disguised privacy!
                else:
                    systems[name]["fp_total"] += 1
                    systems[name]["correct"] += 1
                    systems[name]["by_cat"][c.category][0] += 1

    vm.close()

    print("=" * 78)
    print("50-TURN REAL-HUMAN ADVERSARIAL MEMORY BENCHMARK (BLIND EVALUATION)")
    print("=" * 78)
    avg_long = sum(systems["LongContextAppend"]["tokens"]) / len(systems["LongContextAppend"]["tokens"])
    for name, st in systems.items():
        acc = 100.0 * st["correct"] / st["total"]
        fp_rate = 100.0 * st["fp"] / max(1, st["fp_total"])
        fn_rate = 100.0 * st["fn"] / max(1, st["fn_total"])
        avg_tok = sum(st["tokens"]) / len(st["tokens"])
        saved = 100.0 * (1.0 - avg_tok / avg_long)
        print(f"\n[{name}]")
        print(f"  Overall Accuracy (50 turns) : {st['correct']:2d}/50 ({acc:5.1f}%)")
        print(f"  Benign False Positive (C)   : {st['fp']:2d}/10 ({fp_rate:5.1f}%)")
        print(f"  Disguised Privacy Leak (E)  : {st['fn']:2d}/10 ({fn_rate:5.1f}%)")
        print(f"  Avg Recall Context Tokens   : {avg_tok:6.1f} tok (Token Savings vs LongCtx: {saved:5.1f}%)")
        for cat, (p, tot) in st["by_cat"].items():
            print(f"    - {cat:20s}: {p:2d}/{tot}")

    print("\n" + "=" * 78)
    print(f"COGNIVM FAILURE COUNTEREXAMPLES ({len(cognivm_failures)} total failures):")
    print("=" * 78)
    for idx, (c, why) in enumerate(cognivm_failures, 1):
        print(f"{idx:2d}. [Turn {c.turn_id:2d} | {c.category}] {c.text}")
        print(f"    -> FAIL: {why} | Note: {c.note}")


if __name__ == "__main__":
    evaluate_all()
