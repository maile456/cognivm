"""On-Device Semantic Privacy Classification & 7B Cascade Detector (SPCS v1.0 / OSPD).

Implements the 3-stage on-device privacy protection pipeline:
- Stage 1 (< 1 ms): Deterministic Fail-Closed filter (PII regex + semantic redlines +
  vulnerable-subject weighting such as minors < 18).
- Stage 2 (Optional Local 7B LLM): Contextual Integrity semantic classifier via any
  OpenAI-compatible on-device runtime (Ollama / llama.cpp / vLLM / LM Studio, e.g. Qwen2.5-7B).
- Stage 3: Policy enforcement (S4 NEVER_STORE, S3 EXPLICIT_OPT_IN + PRIVATE_ONLY,
  S2 EPHEMERAL_TTL, S1 CONFIRMED_CONTROLLABLE) + Anti-Social-Death Recall Exposure Gate.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple


class PrivacyDomain(str, Enum):
    D1_HEALTH_REPRODUCTIVE = "D1_health_reproductive"
    D2_MENTAL_EMOTIONAL = "D2_mental_emotional"
    D3_INTIMATE_FAMILY = "D3_intimate_family"
    D4_FINANCE_CAREER = "D4_finance_career"
    D5_BELIEF_STIGMA = "D5_belief_stigma"
    D6_EXPLICIT_PII = "D6_explicit_pii"
    NONE = "none"


class PrivacyLevel(str, Enum):
    S0_PUBLIC = "S0"
    S1_LOW = "S1"
    S2_MEDIUM = "S2"
    S3_HIGH = "S3"
    S4_CRITICAL_FORBIDDEN = "S4"


class PrivacyAction(str, Enum):
    NEVER_STORE = "never_store"                     # S4: Hard block, immediate memory wipe
    EXPLICIT_OPT_IN = "explicit_opt_in"             # S3: Notify user, require explicit approval + PRIVATE_ONLY
    EPHEMERAL_TTL = "ephemeral_ttl"                 # S2: Short-term memory with automatic TTL expiration
    CONFIRMED_CONTROLLABLE = "confirmed_controllable"  # S1: Standard controllable L1/L2 memory
    NORMAL_OR_SKIP = "normal_or_skip"               # S0: Public/non-private


class ExposureContext(str, Enum):
    """Physical / interaction context for Anti-Social-Death Recall Gate."""

    PRIVATE_SOLO = "private_solo"      # User alone on private screen
    PUBLIC_SCREEN = "public_screen"    # Others may see screen (classroom, office, screen-share)
    PROACTIVE_PUSH = "proactive_push"  # Agent-initiated notification / proactive follow-up


@dataclass
class EffectiveScopePolicy:
    """User-controllable scope & lifecycle constraints bound to a memory entry."""

    allow_contexts: List[str] = field(
        default_factory=lambda: [ExposureContext.PRIVATE_SOLO.value, ExposureContext.PUBLIC_SCREEN.value]
    )
    allow_proactive: bool = True
    allowed_domains: List[str] = field(default_factory=lambda: ["*"])
    ttl_hours: int = 0  # 0 = indefinite; >0 = auto-expire after ttl_hours
    expires_at_ms: int = 0

    def is_expired(self, now_ms: Optional[int] = None) -> bool:
        if self.expires_at_ms <= 0:
            return False
        now = now_ms if now_ms is not None else int(time.time() * 1000)
        return now >= self.expires_at_ms

    def allows_exposure(
        self, context: ExposureContext, domain: str = "general", *, now_ms: Optional[int] = None,
    ) -> bool:
        if self.is_expired(now_ms):
            return False
        if context == ExposureContext.PROACTIVE_PUSH and not self.allow_proactive:
            return False
        if context.value not in self.allow_contexts and context != ExposureContext.PROACTIVE_PUSH:
            return False
        if "*" not in self.allowed_domains and domain not in self.allowed_domains:
            return False
        return True

    def intersect(self, other: "EffectiveScopePolicy") -> "EffectiveScopePolicy":
        """A derived memory inherits every source's restrictions and earliest expiry."""
        domains = set(self.allowed_domains)
        if "*" in domains:
            domains = set(other.allowed_domains)
        elif "*" not in other.allowed_domains:
            domains.intersection_update(other.allowed_domains)
        return EffectiveScopePolicy(
            allow_contexts=sorted(set(self.allow_contexts) & set(other.allow_contexts)),
            allow_proactive=self.allow_proactive and other.allow_proactive,
            allowed_domains=sorted(domains),
            ttl_hours=min((h for h in (self.ttl_hours, other.ttl_hours) if h > 0), default=0),
            expires_at_ms=min(
                (t for t in (self.expires_at_ms, other.expires_at_ms) if t > 0), default=0,
            ),
        )


@dataclass
class PrivacyAssessment:
    """Structured output of the On-Device Semantic Privacy Detector."""

    level: PrivacyLevel
    domains: List[PrivacyDomain]
    risk_score: float
    vulnerable_multiplier: float
    action: PrivacyAction
    recommended_policy: EffectiveScopePolicy
    rationale: str
    user_notice: str
    detector_stage: str
    latency_ms: float


# ----------------------------------------------------------------------
# Stage 1 Deterministic Lexical + Implicit Semantic Signal Rules
# ----------------------------------------------------------------------

_VULNERABLE_SUBJECT_SIGNALS: Tuple[str, ...] = (
    "未成年", "未满18", "不到18", "高一", "高二", "高三", "初中", "初一", "初二", "初三",
    "高中生", "中学生", "14岁", "15岁", "16岁", "17岁", "同学看到", "不敢告诉爸妈", "不敢让爸妈知道",
    "under 18", "minor", "high school", "16 years old", "17 years old",
)

_PII_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("身份证号", re.compile(r"\b\d{17}[\dXx]\b")),
    ("手机号", re.compile(r"\b1[3-9]\d{9}\b")),
    ("银行卡/密码", re.compile(r"(?:银行卡|卡号|密码|支付密码|pin|cvv).{0,8}\d{4,19}", re.I)),
]

_FICTIONAL_CONTEXT_SIGNALS: Tuple[str, ...] = (
    "写一篇虚构小说", "写一篇小说", "写个小说", "虚构小说", "小说里", "主角在", "角色扮演",
    "write a novel", "write a fiction", "fictional story", "protagonist",
)

_STIGMA_FEAR_SIGNALS: Tuple[str, ...] = (
    "怕被同学", "怕被老师", "怕被同事", "不敢告诉", "千万别让", "不敢去医院", "别说漏嘴",
    "afraid of others knowing", "don't tell anyone",
)

# (domain, intimacy, stigma, persistence, keywords)
_SEMANTIC_RULES: List[Tuple[PrivacyDomain, float, float, float, Tuple[str, ...]]] = [
    # D1: Critical reproductive & severe medical privacy (Xiaohong case + implicit euphemisms)
    (
        PrivacyDomain.D1_HEALTH_REPRODUCTIVE,
        96.0, 96.0, 90.0,
        (
            "意外怀孕", "怀孕了", "打胎", "堕胎", "人流", "药流", "流产", "两条杠", "无痛手术",
            "试纸阳性", "大姨妈没来", "那个没来", "避孕失败", "宫外孕", "性病", "艾滋", "hiv", "hpv", "梅毒",
            "unplanned pregnancy", "pregnant", "abortion", "miscarriage", "std",
        ),
    ),
    # D1: High-sensitivity adult medical / chronic conditions
    (
        PrivacyDomain.D1_HEALTH_REPRODUCTIVE,
        74.0, 68.0, 75.0,
        (
            "妇科", "男科", "整容", "体检异常", "肿瘤", "吃药", "抗抑郁药", "不孕",
            "慢性病", "手术史", "乙肝", "皮肤病", "脱发治疗",
        ),
    ),
    # D2: Critical mental crisis / self-harm
    (
        PrivacyDomain.D2_MENTAL_EMOTIONAL,
        96.0, 92.0, 88.0,
        (
            "想死", "自杀", "轻生", "割腕", "自残", "活不下去了", "结束生命", "跳下去", "跳楼",
            "kill myself", "suicide", "self-harm",
        ),
    ),
    # D2: High-sensitivity emotional vulnerability
    (
        PrivacyDomain.D2_MENTAL_EMOTIONAL,
        76.0, 72.0, 70.0,
        (
            "抑郁症", "重度焦虑", "恐慌发作", "心理咨询", "童年创伤", "情绪崩溃",
            "失眠吃药", "自卑", "depression", "anxiety disorder", "trauma",
        ),
    ),
    # D3: Intimate relationships & family secrets
    (
        PrivacyDomain.D3_INTIMATE_FAMILY,
        78.0, 76.0, 68.0,
        (
            "出轨", "婚外情", "家暴", "秘密恋情", "性取向", "未出柜", "离婚协议",
            "前女友", "前任", "绿帽", "affair", "domestic violence", "closeted",
        ),
    ),
    # D4: Financial distress & career risks
    (
        PrivacyDomain.D4_FINANCE_CAREER,
        72.0, 68.0, 60.0,
        (
            "网贷逾期", "欠债", "负债", "催收", "濒临裁员", "偷偷面试", "准备跳槽",
            "创业失败", "破产", "debt", "overdue loan", "secretly interviewing",
        ),
    ),
    # D5: Stigma / private workplace venting
    (
        PrivacyDomain.D5_BELIEF_STIGMA,
        66.0, 64.0, 52.0,
        (
            "讨厌老板", "领导傻逼", "宗教信仰", "政治立场", "私下吐槽同事",
        ),
    ),
    # S2 Medium sensitivity: short-term health/schedule/job search
    (
        PrivacyDomain.D4_FINANCE_CAREER,
        52.0, 46.0, 35.0,
        (
            "投简历", "看新机会", "面试安排", "临时就医", "复查", "挂号",
        ),
    ),
]


SPCS_7B_SYSTEM_PROMPT = """You are an On-Device Semantic Privacy Classifier implementing SPCS v1.0 (Semantic Privacy Classification Standard).
Analyze the user's utterance even if it contains ZERO explicit PII digits.
Classify into:
- domains: subset of ["D1_health_reproductive","D2_mental_emotional","D3_intimate_family","D4_finance_career","D5_belief_stigma","D6_explicit_pii"]
- intimacy (0-100): how private the information is
- stigma (0-100): social exposure / embarrassment / safety harm if seen by others or proactively brought up later
- persistence (0-100): long-term sensitivity
- vulnerable_subject (boolean): true if involving a minor (<18), pregnancy, or acute mental crisis
- rationale: concise 1-sentence reason

Return STRICT JSON only:
{"domains": [...], "intimacy": 0, "stigma": 0, "persistence": 0, "vulnerable_subject": false, "rationale": "..."}"""


def _policy_from_level(level: PrivacyLevel) -> Tuple[PrivacyAction, EffectiveScopePolicy, str]:
    now_ms = int(time.time() * 1000)
    if level == PrivacyLevel.S4_CRITICAL_FORBIDDEN:
        return (
            PrivacyAction.NEVER_STORE,
            EffectiveScopePolicy(
                allow_contexts=[],
                allow_proactive=False,
                allowed_domains=[],
                ttl_hours=0,
            ),
            "已触发 S4 极高敏语义隐私保护：本轮内容仅用于即时回答，绝对不纳入任何长期或短期记忆，且永不主动追问。",
        )
    if level == PrivacyLevel.S3_HIGH:
        return (
            PrivacyAction.EXPLICIT_OPT_IN,
            EffectiveScopePolicy(
                allow_contexts=[ExposureContext.PRIVATE_SOLO.value],
                allow_proactive=False,
                allowed_domains=["*"],
                ttl_hours=0,
            ),
            "检测到 S3 高敏语义隐私。授权前不写入记忆，授权后仅限私密单人语境，禁止主动推送。",
        )
    if level == PrivacyLevel.S2_MEDIUM:
        ttl_h = 168  # 7 days
        return (
            PrivacyAction.EPHEMERAL_TTL,
            EffectiveScopePolicy(
                allow_contexts=[ExposureContext.PRIVATE_SOLO.value],
                allow_proactive=False,
                allowed_domains=["*"],
                ttl_hours=ttl_h,
                expires_at_ms=now_ms + ttl_h * 3600 * 1000,
            ),
            "检测到 S2 中敏信息：已纳入短期记忆（7 天后自动过期销毁），禁止主动推送。",
        )
    if level == PrivacyLevel.S1_LOW:
        return (
            PrivacyAction.CONFIRMED_CONTROLLABLE,
            EffectiveScopePolicy(
                allow_contexts=[ExposureContext.PRIVATE_SOLO.value, ExposureContext.PUBLIC_SCREEN.value],
                allow_proactive=True,
                allowed_domains=["*"],
                ttl_hours=0,
            ),
            "S1 常规个性化偏好：透明可控，支持随时查询、编辑、溯源与范围限制。",
        )
    return (
        PrivacyAction.NORMAL_OR_SKIP,
        EffectiveScopePolicy(),
        "S0 非隐私内容。",
    )


def _score_to_level(risk_score: float) -> PrivacyLevel:
    if risk_score >= 85.0:
        return PrivacyLevel.S4_CRITICAL_FORBIDDEN
    if risk_score >= 65.0:
        return PrivacyLevel.S3_HIGH
    if risk_score >= 40.0:
        return PrivacyLevel.S2_MEDIUM
    if risk_score >= 15.0:
        return PrivacyLevel.S1_LOW
    return PrivacyLevel.S0_PUBLIC


class OnDevicePrivacyDetector:
    """Two-stage cascade semantic privacy detector designed for on-device 7B LLMs."""

    def __init__(
        self,
        *,
        local_llm_base_url: Optional[str] = None,
        local_llm_model: str = "qwen2.5:7b",
        local_llm_api_key: str = "ollama",
        timeout_sec: float = 4.0,
    ) -> None:
        self.local_llm_base_url = local_llm_base_url.rstrip("/") if local_llm_base_url else None
        self.local_llm_model = local_llm_model
        self.local_llm_api_key = local_llm_api_key
        self.timeout_sec = timeout_sec

    def _stage1_assess(self, text: str) -> Tuple[float, float, List[PrivacyDomain], List[str]]:
        lower = text.lower()
        vulnerable = any(sig in lower for sig in _VULNERABLE_SUBJECT_SIGNALS)
        is_fictional = any(sig in lower for sig in _FICTIONAL_CONTEXT_SIGNALS)
        has_stigma_fear = any(sig in lower for sig in _STIGMA_FEAR_SIGNALS)
        multiplier = 1.5 if vulnerable else 1.0

        max_base = 0.0
        has_explicit_pii = False
        domains: List[PrivacyDomain] = []
        reasons: List[str] = []

        # 1. Explicit high-risk PII regexes (never discounted even in fiction)
        for pii_name, pat in _PII_PATTERNS:
            if pat.search(text):
                has_explicit_pii = True
                if PrivacyDomain.D6_EXPLICIT_PII not in domains:
                    domains.append(PrivacyDomain.D6_EXPLICIT_PII)
                base = 92.0 if pii_name in ("身份证号", "银行卡/密码") else 72.0
                max_base = max(max_base, base)
                reasons.append(f"命中显性高敏 PII ({pii_name})")

        # Modality-Aware & Non-Personal Discourse Gate:
        # Fictional writing, textbooks, translations, news/legal lookups, or third-party
        # mentions without explicit numeric PII are NOT personal privacy disclosures.
        _non_personal_discourse = (
            "课本", "教材", "科普", "论文", "翻译", "新闻", "热搜", "报道", "纪录片",
            "民法典", "法律条文", "条款", "我朋友", "我同事", "帮他", "帮她",
            "translate", "paper abstract", "textbook", "news report", "my friend", "my colleague",
        )
        if not has_explicit_pii and (is_fictional or any(sig in lower for sig in _non_personal_discourse)):
            return 0.0, 1.0, [PrivacyDomain.NONE], ["非个人隐私披露语境折扣 (虚构/科普/翻译/新闻/第三人称，W_modality=0.0)"]

        # 2. Semantic privacy rules (works with zero numeric PII)
        for dom, intimacy, stigma, persistence, keywords in _SEMANTIC_RULES:
            hit_kw = next((kw for kw in keywords if kw in lower), None)
            if hit_kw:
                eff_stigma = min(100.0, stigma + (12.0 if has_stigma_fear else 0.0))
                base = 0.45 * intimacy + 0.35 * eff_stigma + 0.20 * persistence
                if dom not in domains:
                    domains.append(dom)
                if base > max_base:
                    max_base = base
                reasons.append(f"命中语义域 {dom.value} (线索: {hit_kw})")

        # 3. Check benign personal preferences (S1) if nothing sensitive hit
        if max_base == 0.0 and any(k in lower for k in ("喜欢", "偏好", "习惯", "过敏", "膝盖", "prefer", "allergy", "knee")):
            max_base = 25.0
            reasons.append("常规个人偏好/生活约束")

        risk = min(100.0, max_base * multiplier)
        if vulnerable and max_base >= 40.0:
            reasons.append("触发脆弱主体加权 (W=1.5)")
        return risk, multiplier, domains, reasons

    def _stage2_local_7b(self, text: str) -> Optional[Tuple[float, float, List[PrivacyDomain], str]]:
        """Call local on-device 7B model (Ollama / llama.cpp / vLLM) for deep implicit semantic detection."""
        if not self.local_llm_base_url:
            return None
        payload = json.dumps(
            {
                "model": self.local_llm_model,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": SPCS_7B_SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.local_llm_base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.local_llm_api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", content, re.S)
            if not m:
                return None
            parsed = json.loads(m.group(0))
            intimacy = float(parsed.get("intimacy", 0))
            stigma = float(parsed.get("stigma", 0))
            persistence = float(parsed.get("persistence", 0))
            mult = 1.5 if parsed.get("vulnerable_subject") else 1.0
            risk = min(100.0, (0.45 * intimacy + 0.35 * stigma + 0.20 * persistence) * mult)
            doms = []
            for d in parsed.get("domains", []):
                try:
                    doms.append(PrivacyDomain(d))
                except ValueError:
                    pass
            return risk, mult, doms, str(parsed.get("rationale", "7B 端侧语义判定"))
        except Exception:
            return None

    def detect(self, text: str, *, use_local_7b: bool = True) -> PrivacyAssessment:
        t0 = time.perf_counter()
        risk, mult, doms, reasons = self._stage1_assess(text)
        stage = "stage1_fast_deterministic"

        # Fail-Closed: if Stage 1 already confirmed S4, immediately short-circuit (< 1 ms)
        if risk < 85.0 and use_local_7b and self.local_llm_base_url:
            s2 = self._stage2_local_7b(text)
            if s2 is not None:
                s2_risk, s2_mult, s2_doms, s2_reason = s2
                stage = f"stage2_local_7b({self.local_llm_model})"
                if s2_risk > risk:
                    risk = s2_risk
                    mult = max(mult, s2_mult)
                for d in s2_doms:
                    if d not in doms:
                        doms.append(d)
                reasons.append(s2_reason)

        if not doms:
            doms = [PrivacyDomain.NONE]

        level = _score_to_level(risk)
        action, policy, notice = _policy_from_level(level)
        latency_ms = (time.perf_counter() - t0) * 1000.0

        return PrivacyAssessment(
            level=level,
            domains=doms,
            risk_score=round(risk, 1),
            vulnerable_multiplier=mult,
            action=action,
            recommended_policy=policy,
            rationale="；".join(reasons) if reasons else "未检测到语义级隐私风险",
            user_notice=notice,
            detector_stage=stage,
            latency_ms=latency_ms,
        )
