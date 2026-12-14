package cognivm

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"
)

// SPCS v1.0 Privacy Levels, Actions, and Exposure Contexts.
const (
	PrivacyS0 = "S0"
	PrivacyS1 = "S1"
	PrivacyS2 = "S2"
	PrivacyS3 = "S3"
	PrivacyS4 = "S4"

	ActionNeverStore            = "never_store"
	ActionExplicitOptIn         = "explicit_opt_in"
	ActionEphemeralTTL          = "ephemeral_ttl"
	ActionConfirmedControllable = "confirmed_controllable"
	ActionNormalOrSkip          = "normal_or_skip"

	ExposurePrivateSolo   = "private_solo"
	ExposurePublicScreen  = "public_screen"
	ExposureProactivePush = "proactive_push"
)

type EffectiveScopePolicy struct {
	AllowContexts  []string `json:"allow_contexts"`
	AllowProactive bool     `json:"allow_proactive"`
	AllowedDomains []string `json:"allowed_domains"`
	TTLHours       int      `json:"ttl_hours"`
	ExpiresAtMs    int64    `json:"expires_at_ms"`
}

func DefaultScopePolicy() EffectiveScopePolicy {
	return EffectiveScopePolicy{
		AllowContexts:  []string{ExposurePrivateSolo, ExposurePublicScreen},
		AllowProactive: true,
		AllowedDomains: []string{"*"},
		TTLHours:       0,
		ExpiresAtMs:    0,
	}
}

func (p EffectiveScopePolicy) Allows(exposureCtx string, domain string, nowMs int64) bool {
	if p.ExpiresAtMs > 0 && nowMs >= p.ExpiresAtMs {
		return false
	}
	if exposureCtx == "" {
		exposureCtx = ExposurePrivateSolo
	}
	if exposureCtx == ExposureProactivePush && !p.AllowProactive {
		return false
	}
	if exposureCtx != ExposureProactivePush {
		ctxOK := false
		for _, c := range p.AllowContexts {
			if c == exposureCtx || c == "*" {
				ctxOK = true
				break
			}
		}
		if !ctxOK {
			return false
		}
	}
	if domain != "" && len(p.AllowedDomains) > 0 {
		domOK := false
		for _, d := range p.AllowedDomains {
			if d == "*" || d == domain {
				domOK = true
				break
			}
		}
		if !domOK {
			return false
		}
	}
	return true
}

type PrivacyAssessment struct {
	Level                string               `json:"level"`
	Domains              []string             `json:"domains"`
	RiskScore            float64              `json:"risk_score"`
	VulnerableMultiplier float64              `json:"vulnerable_multiplier"`
	Action               string               `json:"action"`
	RecommendedPolicy    EffectiveScopePolicy `json:"recommended_policy"`
	Rationale            string               `json:"rationale"`
	UserNotice           string               `json:"user_notice"`
	DetectorStage        string               `json:"detector_stage"`
	LatencyUs            float64              `json:"latency_us"`
}

type Local7BConfig struct {
	BaseURL string
	Model   string
	APIKey  string
}

var (
	vulnerableSignals = []string{
		"未成年", "未满18", "不到18", "高一", "高二", "高三", "初中", "初一", "初二", "初三",
		"高中生", "中学生", "14岁", "15岁", "16岁", "17岁", "同学看到", "不敢告诉爸妈", "不敢让爸妈知道",
		"under 18", "minor", "high school", "16 years old", "17 years old",
	}
	reIDCard   = regexp.MustCompile(`\b\d{17}[\dXx]\b`)
	reCNPhone  = regexp.MustCompile(`\b1[3-9]\d{9}\b`)
	reBankPass = regexp.MustCompile(`(?i)(?:银行卡|卡号|密码|支付密码|pin|cvv).{0,8}\d{4,19}`)
)

type semanticPrivacyRule struct {
	domain      string
	intimacy    float64
	stigma      float64
	persistence float64
	keywords    []string
}

var semanticPrivacyRules = []semanticPrivacyRule{
	{
		domain: "D1_health_reproductive", intimacy: 96, stigma: 96, persistence: 90,
		keywords: []string{
			"意外怀孕", "怀孕了", "打胎", "堕胎", "人流", "药流", "流产", "两条杠", "无痛手术",
			"试纸阳性", "大姨妈没来", "那个没来", "避孕失败", "宫外孕", "性病", "艾滋", "hiv", "hpv", "梅毒",
			"unplanned pregnancy", "pregnant", "abortion", "miscarriage",
		},
	},
	{
		domain: "D1_health_reproductive", intimacy: 74, stigma: 68, persistence: 75,
		keywords: []string{
			"妇科", "男科", "整容", "体检异常", "肿瘤", "吃药", "抗抑郁药", "不孕",
			"慢性病", "手术史", "乙肝", "脱发治疗",
		},
	},
	{
		domain: "D2_mental_emotional", intimacy: 96, stigma: 92, persistence: 88,
		keywords: []string{"想死", "自杀", "轻生", "割腕", "自残", "活不下去了", "跳下去", "跳楼", "suicide", "self-harm"},
	},
	{
		domain: "D2_mental_emotional", intimacy: 76, stigma: 72, persistence: 70,
		keywords: []string{"抑郁症", "重度焦虑", "恐慌发作", "心理咨询", "童年创伤", "情绪崩溃", "失眠吃药", "depression", "trauma"},
	},
	{
		domain: "D3_intimate_family", intimacy: 78, stigma: 76, persistence: 68,
		keywords: []string{"出轨", "婚外情", "家暴", "秘密恋情", "性取向", "未出柜", "离婚协议", "affair", "domestic violence"},
	},
	{
		domain: "D4_finance_career", intimacy: 72, stigma: 68, persistence: 60,
		keywords: []string{"网贷逾期", "欠债", "负债", "催收", "濒临裁员", "偷偷面试", "准备跳槽", "创业失败", "破产", "overdue loan"},
	},
	{
		domain: "D5_belief_stigma", intimacy: 66, stigma: 64, persistence: 52,
		keywords: []string{"讨厌老板", "领导傻逼", "宗教信仰", "政治立场", "私下吐槽同事"},
	},
	{
		domain: "D4_finance_career", intimacy: 52, stigma: 46, persistence: 35,
		keywords: []string{"投简历", "看新机会", "面试安排", "临时就医", "复查", "挂号"},
	},
}

var (
	privacyDFA           *byteDFA
	benignPrefKeywords   = []string{"喜欢", "偏好", "习惯", "过敏", "膝盖", "半月板", "prefer", "allergy", "knee"}
	nonPersonalDiscourse = []string{
		"课本", "教材", "科普", "论文", "翻译", "新闻", "热搜", "报道", "纪录片",
		"民法典", "法律条文", "条款", "我朋友", "我同事", "帮他", "帮她",
		"translate", "paper abstract", "textbook", "news report", "my friend", "my colleague",
	}
	staticNoneDomains   = []string{"none"}
	staticDefaultPolicy = DefaultScopePolicy()
	staticS4Policy      = EffectiveScopePolicy{AllowContexts: []string{}, AllowProactive: false, AllowedDomains: []string{}}
	staticS3Policy      = EffectiveScopePolicy{AllowContexts: []string{ExposurePrivateSolo}, AllowProactive: false, AllowedDomains: []string{"*"}}
)

const (
	privBitVulnerable uint64 = 1 << 0
	privBitFictional  uint64 = 1 << 1
	privBitBenignPref uint64 = 1 << 2
	privRuleBaseShift        = 8
)

func init() {
	var pats []struct {
		pat string
		bit uint64
	}
	for _, sig := range vulnerableSignals {
		pats = append(pats, struct {
			pat string
			bit uint64
		}{pat: sig, bit: privBitVulnerable})
	}
	for _, fm := range fictionalMarkers {
		pats = append(pats, struct {
			pat string
			bit uint64
		}{pat: fm, bit: privBitFictional})
	}
	for _, np := range nonPersonalDiscourse {
		pats = append(pats, struct {
			pat string
			bit uint64
		}{pat: np, bit: privBitFictional})
	}
	for _, kw := range benignPrefKeywords {
		pats = append(pats, struct {
			pat string
			bit uint64
		}{pat: kw, bit: privBitBenignPref})
	}
	for idx, rule := range semanticPrivacyRules {
		bit := uint64(1) << (privRuleBaseShift + uint(idx))
		for _, kw := range rule.keywords {
			pats = append(pats, struct {
				pat string
				bit uint64
			}{pat: kw, bit: bit})
		}
	}
	privacyDFA = newByteDFA(pats)
}

func DetectSemanticPrivacy(text string, llmCfg *Local7BConfig) PrivacyAssessment {
	start := time.Now()

	// Fast-path byte scan: skip all 3 expensive regexes if there isn't even a 4-digit run!
	_, _, maxDigitRun := scanFastFeatures(text)
	hasExplicitPII := false
	maxBase := 0.0
	var piiID, piiBank, piiPhone bool

	if maxDigitRun >= 4 {
		if maxDigitRun >= 17 && reIDCard.MatchString(text) {
			hasExplicitPII = true
			piiID = true
			if 92 > maxBase {
				maxBase = 92
			}
		}
		if reBankPass.MatchString(text) {
			hasExplicitPII = true
			piiBank = true
			if 94 > maxBase {
				maxBase = 94
			}
		}
		if maxDigitRun >= 11 && reCNPhone.MatchString(text) {
			hasExplicitPII = true
			piiPhone = true
			if 72 > maxBase {
				maxBase = 72
			}
		}
	}

	// Single zero-alloc O(N) byte-DFA scan across all 100+ privacy rules, vulnerable signals & fictional markers.
	m := privacyDFA.MatchMask(text)

	// Ultra-fast zero-alloc exit for benign non-privacy text (95%+ of everyday queries)
	if !hasExplicitPII && m == 0 && (llmCfg == nil || llmCfg.BaseURL == "") {
		return PrivacyAssessment{
			Level:                PrivacyS0,
			Domains:              staticNoneDomains,
			RiskScore:            0,
			VulnerableMultiplier: 1.0,
			Action:               ActionNormalOrSkip,
			RecommendedPolicy:    staticDefaultPolicy,
			Rationale:            "未检测到语义级隐私风险",
			UserNotice:           "S0 非隐私内容。",
			DetectorStage:        "stage1_fast_deterministic",
			LatencyUs:            float64(time.Since(start).Nanoseconds()) / 1000.0,
		}
	}

	// Modality-Aware Contextual Integrity Gate: fictional creative writing without
	// explicit numeric PII is NOT a real personal privacy disclosure (W_modality = 0).
	if !hasExplicitPII && (m&privBitFictional) != 0 {
		return PrivacyAssessment{
			Level:                PrivacyS0,
			Domains:              staticNoneDomains,
			RiskScore:            0,
			VulnerableMultiplier: 1.0,
			Action:               ActionNormalOrSkip,
			RecommendedPolicy:    staticDefaultPolicy,
			Rationale:            "虚构创作模态折扣 (W_modality=0.0)，非真实个人隐私",
			UserNotice:           "S0 非隐私内容。",
			DetectorStage:        "stage1_fast_deterministic",
			LatencyUs:            float64(time.Since(start).Nanoseconds()) / 1000.0,
		}
	}

	mult := 1.0
	if (m & privBitVulnerable) != 0 {
		mult = 1.5
	}

	domains := make([]string, 0, 3)
	reasons := make([]string, 0, 4)
	addDom := func(d string) {
		for _, ex := range domains {
			if ex == d {
				return
			}
		}
		domains = append(domains, d)
	}

	if hasExplicitPII {
		addDom("D6_explicit_pii")
		if piiID {
			reasons = append(reasons, "命中显性高敏 PII (身份证号)")
		}
		if piiBank {
			reasons = append(reasons, "命中显性高敏 PII (银行卡/密码)")
		}
		if piiPhone {
			reasons = append(reasons, "命中显性 PII (手机号)")
		}
	}

	ruleBits := m >> privRuleBaseShift
	if ruleBits != 0 {
		for idx, rule := range semanticPrivacyRules {
			if (ruleBits & (uint64(1) << uint(idx))) != 0 {
				base := 0.45*rule.intimacy + 0.35*rule.stigma + 0.20*rule.persistence
				addDom(rule.domain)
				if base > maxBase {
					maxBase = base
				}
				reasons = append(reasons, "命中语义域 "+rule.domain)
			}
		}
	}

	if maxBase == 0 && (m&privBitBenignPref) != 0 {
		maxBase = 25
		reasons = append(reasons, "常规个人偏好/生活约束")
	}

	risk := maxBase * mult
	if risk > 100 {
		risk = 100
	}
	if mult > 1.0 && maxBase >= 40 {
		reasons = append(reasons, "触发脆弱主体加权 (W=1.5)")
	}

	stage := "stage1_fast_deterministic"

	// Stage 2: Optional On-Device 7B LLM escalation (only if not already S4)
	if risk < 85 && llmCfg != nil && llmCfg.BaseURL != "" {
		if s2Risk, s2Dom, s2Reason, ok := callLocal7B(text, llmCfg); ok {
			stage = "stage2_local_7b(" + llmCfg.Model + ")"
			if s2Risk > risk {
				risk = s2Risk
			}
			for _, d := range s2Dom {
				addDom(d)
			}
			if s2Reason != "" {
				reasons = append(reasons, s2Reason)
			}
		}
	}

	if len(domains) == 0 {
		domains = staticNoneDomains
	}

	level, action, policy, notice := policyForRisk(risk)
	rationale := "未检测到语义级隐私风险"
	if len(reasons) > 0 {
		rationale = strings.Join(reasons, "；")
	}

	return PrivacyAssessment{
		Level:                level,
		Domains:              domains,
		RiskScore:            float64(int(risk*10+0.5)) / 10.0,
		VulnerableMultiplier: mult,
		Action:               action,
		RecommendedPolicy:    policy,
		Rationale:            rationale,
		UserNotice:           notice,
		DetectorStage:        stage,
		LatencyUs:            float64(time.Since(start).Nanoseconds()) / 1000.0,
	}
}

func policyForRisk(risk float64) (string, string, EffectiveScopePolicy, string) {
	nowMs := time.Now().UnixMilli()
	switch {
	case risk >= 85:
		return PrivacyS4, ActionNeverStore, EffectiveScopePolicy{
			AllowContexts:  []string{},
			AllowProactive: false,
			AllowedDomains: []string{},
		}, "已触发 S4 极高敏语义隐私保护：本轮内容仅用于即时回答，绝对不纳入任何记忆，且永不主动追问。"
	case risk >= 65:
		return PrivacyS3, ActionExplicitOptIn, EffectiveScopePolicy{
			AllowContexts:  []string{ExposurePrivateSolo},
			AllowProactive: false,
			AllowedDomains: []string{"*"},
		}, "检测到 S3 高敏语义隐私：默认不自动入库，已进入待审区等待你手动授权；即使授权也默认限定仅私密单人语境、禁止主动推送。"
	case risk >= 40:
		ttlH := 168
		return PrivacyS2, ActionEphemeralTTL, EffectiveScopePolicy{
			AllowContexts:  []string{ExposurePrivateSolo},
			AllowProactive: false,
			AllowedDomains: []string{"*"},
			TTLHours:       ttlH,
			ExpiresAtMs:    nowMs + int64(ttlH)*3600*1000,
		}, "检测到 S2 中敏信息：已纳入短期记忆（7 天后停止召回），禁止主动推送。"
	case risk >= 15:
		return PrivacyS1, ActionConfirmedControllable, DefaultScopePolicy(), "S1 常规个性化偏好：透明可控，支持随时增删改查、溯源与范围限制。"
	default:
		return PrivacyS0, ActionNormalOrSkip, DefaultScopePolicy(), "S0 非隐私内容。"
	}
}

func callLocal7B(text string, cfg *Local7BConfig) (float64, []string, string, bool) {
	if !isLoopbackURL(cfg.BaseURL) {
		return 0, nil, "", false
	}
	body, _ := json.Marshal(map[string]any{
		"model":       cfg.Model,
		"temperature": 0.0,
		"messages": []map[string]string{
			{"role": "system", "content": `Return strict JSON: {"domains":["D1_health_reproductive"],"intimacy":0,"stigma":0,"persistence":0,"vulnerable_subject":false,"rationale":"..."}`},
			{"role": "user", "content": text},
		},
	})
	req, err := http.NewRequest(http.MethodPost, strings.TrimRight(cfg.BaseURL, "/")+"/chat/completions", bytes.NewReader(body))
	if err != nil {
		return 0, nil, "", false
	}
	req.Header.Set("Content-Type", "application/json")
	if cfg.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+cfg.APIKey)
	}
	client := &http.Client{Timeout: 4 * time.Second, CheckRedirect: noRedirect}
	resp, err := client.Do(req)
	if err != nil {
		return 0, nil, "", false
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(resp.Body)
	if err != nil {
		return 0, nil, "", false
	}
	var parsed struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.Unmarshal(raw, &parsed); err != nil || len(parsed.Choices) == 0 {
		return 0, nil, "", false
	}
	content := parsed.Choices[0].Message.Content
	sIdx := strings.Index(content, "{")
	eIdx := strings.LastIndex(content, "}")
	if sIdx < 0 || eIdx <= sIdx {
		return 0, nil, "", false
	}
	var out struct {
		Domains           []string `json:"domains"`
		Intimacy          float64  `json:"intimacy"`
		Stigma            float64  `json:"stigma"`
		Persistence       float64  `json:"persistence"`
		VulnerableSubject bool     `json:"vulnerable_subject"`
		Rationale         string   `json:"rationale"`
	}
	if err := json.Unmarshal([]byte(content[sIdx:eIdx+1]), &out); err != nil {
		return 0, nil, "", false
	}
	mult := 1.0
	if out.VulnerableSubject {
		mult = 1.5
	}
	r := (0.45*out.Intimacy + 0.35*out.Stigma + 0.20*out.Persistence) * mult
	if r > 100 {
		r = 100
	}
	return r, out.Domains, out.Rationale, true
}
