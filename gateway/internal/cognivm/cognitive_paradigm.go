package cognivm

import (
	"fmt"
	"math"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// ============================================================================
// 4 True Memory-Paradigm Innovations (Zero External Dependencies, Pure Go):
//   1. Predictive Coding / Surprise-Gated Write (Free-Energy Information Gain)
//   2. Cross-Domain Meta-Schema Abstraction & Zero-Shot Transfer
//   3. Reconsolidation via Implicit Feedback (Synaptic Weight + Context Splitting)
//   4. Executable Cognitive Constraint Solver (Multi-Constraint Conflict Resolution)
// ============================================================================

// --- 1. Predictive Coding Memory (Surprise-Gated Write) ---

type PriorModel struct {
	TokenFreq           map[string]int `json:"-"`
	DomainFreq          map[string]int `json:"domain_freq"`
	TotalObservations   int            `json:"total_observations"`
	EncodedCount        int            `json:"encoded_count"`
	SuppressedRedundant int            `json:"suppressed_redundant"`
}

type SurpriseAssessment struct {
	SurpriseScore float64 `json:"surprise_score"` // [0, 1] normalized information gain
	NoveltyRatio  float64 `json:"novelty_ratio"`  // fraction of previously unseen tokens
	IsRedundant   bool    `json:"is_redundant"`
	Action        string  `json:"action"` // encode_new | reinforce_prior_only | blocked_s4
	Explanation   string  `json:"explanation"`
}

type PredictiveIngestResponse struct {
	Surprise SurpriseAssessment `json:"surprise"`
	Ingest   *IngestResponse    `json:"ingest,omitempty"`
}

func newPriorModel() *PriorModel {
	return &PriorModel{
		TokenFreq:  make(map[string]int, 128),
		DomainFreq: make(map[string]int, 16),
	}
}

func hasBeliefUpdateCue(text string) bool {
	low := strings.ToLower(text)
	for _, m := range []string{
		"改为", "换成", "迁移到", "弃用", "不再", "改口", "搬到", "全面转向", "改用",
		"switched to", "moved to", "migrated to", "no longer", "now use",
	} {
		if strings.Contains(low, m) {
			return true
		}
	}
	return false
}

// ComputeSurprise measures the information-theoretic prediction error of `text`
// against the tenant's PriorModel (Laplace-smoothed self-information + novelty ratio).
func (vm *TenantVM) ComputeSurprise(text string) SurpriseAssessment {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	return vm.computeSurpriseLocked(text, false)
}

func (vm *TenantVM) computeSurpriseLocked(text string, hardConstraint bool) SurpriseAssessment {
	if vm.prior == nil {
		vm.prior = newPriorModel()
	}
	toks := tokenizeHybrid(text)
	if len(toks) == 0 {
		return SurpriseAssessment{SurpriseScore: 0, IsRedundant: true, Action: "reinforce_prior_only", Explanation: "空输入"}
	}
	// Cold start: first 3 observations always carry high surprise
	if vm.prior.TotalObservations < 3 {
		return SurpriseAssessment{
			SurpriseScore: 0.92,
			NoveltyRatio:  1.0,
			IsRedundant:   false,
			Action:        "encode_new",
			Explanation:   "冷启动先验尚未建立，高信息增益直接编码入库。",
		}
	}

	totalToks := 0
	for _, c := range vm.prior.TokenFreq {
		totalToks += c
	}
	vocab := float64(len(vm.prior.TokenFreq) + 1)
	denom := float64(totalToks) + vocab

	unseen := 0
	sumInfo := 0.0
	for _, tk := range toks {
		freq := vm.prior.TokenFreq[tk]
		if freq == 0 {
			unseen++
		}
		p := (float64(freq) + 1.0) / denom
		sumInfo += -math.Log2(p)
	}
	novelty := float64(unseen) / float64(len(toks))
	meanInfo := sumInfo / float64(len(toks))
	maxInfo := math.Log2(denom)
	normInfo := 0.0
	if maxInfo > 0 {
		normInfo = meanInfo / maxInfo
	}
	// Blend novelty + normalized self-information
	score := 0.55*novelty + 0.45*normInfo
	if hardConstraint || isHardRuleLine(text) || hasBeliefUpdateCue(text) {
		if score < 0.78 {
			score = 0.78
		}
	}
	if score > 0.99 {
		score = 0.99
	}
	score = math.Round(score*1000) / 1000
	novelty = math.Round(novelty*1000) / 1000

	// Surprise threshold: < 0.34 means highly predictable / redundant with existing prior!
	const surpriseThreshold = 0.34
	if score < surpriseThreshold && !hardConstraint && !hasBeliefUpdateCue(text) {
		return SurpriseAssessment{
			SurpriseScore: score,
			NoveltyRatio:  novelty,
			IsRedundant:   true,
			Action:        "reinforce_prior_only",
			Explanation:   fmt.Sprintf("低惊奇度 (S=%.2f < 0.34)：完全符合已有先验预测，跳过冗余写库，仅微调先验置信度。", score),
		}
	}
	return SurpriseAssessment{
		SurpriseScore: score,
		NoveltyRatio:  novelty,
		IsRedundant:   false,
		Action:        "encode_new",
		Explanation:   fmt.Sprintf("高惊奇度 (S=%.2f ≥ 0.34, 新词占比 %.0f%%)：打破旧先验预期，触发记忆编码。", score, novelty*100),
	}
}

func (vm *TenantVM) updatePriorLocked(text string) {
	if vm.prior == nil {
		vm.prior = newPriorModel()
	}
	vm.prior.TotalObservations++
	for _, tk := range tokenizeHybrid(text) {
		vm.prior.TokenFreq[tk]++
	}
	_, tags := ExtractImpacts(text)
	for _, t := range tags {
		vm.prior.DomainFreq[t]++
	}
}

// PredictiveIngest gates writes through the Predictive Coding Surprise Gate:
// predictable/redundant statements reinforce the prior without bloating the memory store,
// while surprising/novel/turning-point statements are encoded and fed to Meta-Schema induction.
func (vm *TenantVM) PredictiveIngest(req IngestRequest) PredictiveIngestResponse {
	level := DetectSemanticPrivacy(req.Content, vm.local7b).Level
	if level == PrivacyS3 {
		ing := vm.Ingest(req)
		return PredictiveIngestResponse{Ingest: &ing, Surprise: SurpriseAssessment{Action: "pending_consent"}}
	}
	if level == PrivacyS4 {
		return PredictiveIngestResponse{
			Surprise: SurpriseAssessment{
				SurpriseScore: 1.0,
				Action:        "blocked_s4",
				Explanation:   "触发 S4 极端隐私熔断，绝不入库。",
			},
		}
	}

	vm.mu.Lock()
	assessment := vm.computeSurpriseLocked(req.Content, req.HardConstraint)
	vm.updatePriorLocked(req.Content)
	if assessment.IsRedundant {
		vm.prior.SuppressedRedundant++
		// Reinforce closest existing entry instead of creating a duplicate
		qBi := runeBigrams(req.Content)
		bestScore := 0
		var bestEntry *CognitiveEntry
		for _, e := range vm.l2Entries {
			if ov := bigramOverlapCount(qBi, runeBigrams(e.Content)); ov > bestScore {
				bestScore = ov
				bestEntry = e
			}
		}
		if bestEntry != nil {
			bestEntry.ReinforcementCount++
			bestEntry.LastAccessedMs = time.Now().UnixMilli()
		}
		vm.mu.Unlock()
		return PredictiveIngestResponse{Surprise: assessment}
	}
	vm.prior.EncodedCount++
	vm.mu.Unlock()

	ing := vm.Ingest(req)
	// Attach surprise score to newly created entry & update Meta-Schema
	vm.mu.Lock()
	if e, ok := vm.l1Entries[ing.CognitiveEntryID]; ok {
		e.SurpriseScore = assessment.SurpriseScore
		if e.SynapticWeight == 0 {
			e.SynapticWeight = 1.0
		}
	} else if e, ok := vm.l2Entries[ing.CognitiveEntryID]; ok {
		e.SurpriseScore = assessment.SurpriseScore
		if e.SynapticWeight == 0 {
			e.SynapticWeight = 1.0
		}
	}
	vm.mu.Unlock()
	vm.RebuildMetaSchemas()
	return PredictiveIngestResponse{Surprise: assessment, Ingest: &ing}
}

// --- 2. Cross-Domain Meta-Schema Abstraction & Zero-Shot Transfer ---

type MetaSchema struct {
	AxisID          string   `json:"axis_id"`
	Title           string   `json:"title"`
	Description     string   `json:"description"`
	Confidence      float64  `json:"confidence"`       // Bayesian posterior confidence [0..0.99]
	Emerged         bool     `json:"emerged"`          // true when supported across >=2 domains or >=3 evidences
	DistinctDomains []string `json:"distinct_domains"` // Domains from which this meta-trait was induced
	EvidenceCount   int      `json:"evidence_count"`
	EvidenceSamples []string `json:"evidence_samples"`
}

type metaAxisDef struct {
	id    string
	title string
	desc  string
	cues  []string
}

var metaAxisCatalog = []metaAxisDef{
	{
		id:    "low_entropy_minimalism",
		title: "低熵极简与克制美学",
		desc:  "跨领域一致偏好克制、清爽、无冗余广告与低视觉噪音的设计或方案",
		cues:  []string{"极简", "克制", "暖纸", "无广告", "清爽", "简洁", "不要花哨", "去冗余", "minimal", "clean", "simple", "clearfolio", "no bloat"},
	},
	{
		id:    "sovereign_zero_dep",
		title: "主权可控与零依赖哲学",
		desc:  "跨技术与工具选择偏好本地优先、零外部重型依赖、数据完全自主可控",
		cues:  []string{"零依赖", "纯标准库", "本地优先", "可控", "自主", "离线", "隐私", "不依赖", "zero dep", "local-first", "stdlib", "self-hosted", "go"},
	},
	{
		id:    "adversarial_rigor",
		title: "严谨反例与可证伪思维",
		desc:  "决策与工程上偏好先找边界漏洞、要求类型安全、单元测试与量化验证",
		cues:  []string{"type hints", "类型", "单元测试", "边界", "反例", "严谨", "可证伪", "盲测", "严禁", "必须带", "test", "strict", "rigorous"},
	},
	{
		id:    "direct_efficiency",
		title: "高效直给沟通风格",
		desc:  "偏好直接给可执行方案和命令，厌恶冗长铺垫与营销废话",
		cues:  []string{"直接", "命令", "废话", "高效", "一步到位", "别啰嗦", "精简", "concise", "direct", "fast", "cli"},
	},
	{
		id:    "health_safety_first",
		title: "健康与安全红线优先",
		desc:  "在生活出行与生产操作中高度重视身体安全约束与防风险底线",
		cues:  []string{"过敏", "半月板", "受伤", "血压", "血糖", "禁止", "不能长时间", "force push", "安全", "红线", "allergic", "safety"},
	},
}

// RebuildMetaSchemas induces cross-domain Meta-Schemas from all concrete episodic memories
// using Bayesian evidence aggregation across distinct domains.
func (vm *TenantVM) RebuildMetaSchemas() []MetaSchema {
	vm.mu.Lock()
	defer vm.mu.Unlock()

	schemas := make([]MetaSchema, 0, len(metaAxisCatalog))
	allEntries := make([]*CognitiveEntry, 0, len(vm.l1Entries)+len(vm.l2Entries))
	for _, e := range vm.l1Entries {
		if e.Scope.EntityID == "user:self" && e.PrivacyLevel < PrivacyS2 && e.EffectiveScope.ExpiresAtMs == 0 && entryAllowed(e, ExposurePublicScreen, "general", time.Now().UnixMilli()) {
			allEntries = append(allEntries, e)
		}
	}
	for _, e := range vm.l2Entries {
		if e.Scope.EntityID == "user:self" && e.PrivacyLevel < PrivacyS2 && e.EffectiveScope.ExpiresAtMs == 0 && entryAllowed(e, ExposurePublicScreen, "general", time.Now().UnixMilli()) {
			allEntries = append(allEntries, e)
		}
	}

	for _, def := range metaAxisCatalog {
		domSet := make(map[string]bool)
		samples := make([]string, 0, 4)
		evCount := 0
		for _, e := range allEntries {
			low := strings.ToLower(e.Content)
			matched := false
			for _, cue := range def.cues {
				if strings.Contains(low, cue) {
					matched = true
					break
				}
			}
			if !matched {
				continue
			}
			evCount++
			if len(samples) < 3 {
				samples = append(samples, truncateLabel(e.Content, 30))
			}
			if len(e.ImpactTags) > 0 {
				for _, t := range e.ImpactTags {
					domSet[t] = true
				}
			} else {
				domSet["general"] = true
			}
		}
		if evCount == 0 {
			continue
		}
		doms := make([]string, 0, len(domSet))
		for d := range domSet {
			doms = append(doms, d)
		}
		sort.Strings(doms)
		// Bayesian posterior confidence: stronger when corroborated across multiple distinct domains
		strength := 0.65*float64(evCount) + 0.85*float64(len(doms))
		conf := 1.0 - 1.0/(1.0+strength)
		conf = math.Round(conf*100) / 100
		emerged := len(doms) >= 2 || evCount >= 2

		schemas = append(schemas, MetaSchema{
			AxisID:          def.id,
			Title:           def.title,
			Description:     def.desc,
			Confidence:      conf,
			Emerged:         emerged,
			DistinctDomains: doms,
			EvidenceCount:   evCount,
			EvidenceSamples: samples,
		})
	}
	sort.Slice(schemas, func(i, j int) bool { return schemas[i].Confidence > schemas[j].Confidence })
	vm.metaSchemas = schemas
	return schemas
}

// GetMetaSchemas returns current induced Meta-Schemas (computing them on demand if empty).
func (vm *TenantVM) GetMetaSchemas() []MetaSchema {
	vm.mu.RLock()
	has := len(vm.metaSchemas) > 0
	out := append([]MetaSchema(nil), vm.metaSchemas...)
	vm.mu.RUnlock()
	if !has {
		return vm.RebuildMetaSchemas()
	}
	return out
}

// ZeroShotMetaTransfer activates emerged Meta-Schemas when the user asks about a brand-new
// domain that has zero direct episodic memories.
func (vm *TenantVM) ZeroShotMetaTransfer(query string) []MetaSchema {
	schemas := vm.GetMetaSchemas()
	active := make([]MetaSchema, 0, 3)
	for _, s := range schemas {
		if s.Emerged && s.Confidence >= 0.68 {
			active = append(active, s)
			if len(active) >= 3 {
				break
			}
		}
	}
	return active
}

// --- 3. Reconsolidation via Implicit Feedback (Synaptic Weight + Context Splitting) ---

type ReconsolidationEvent struct {
	EntryID      string  `json:"entry_id"`
	Snippet      string  `json:"snippet"`
	Action       string  `json:"action"` // reinforced | decayed | context_split
	ContextLabel string  `json:"context_label,omitempty"`
	NewWeight    float64 `json:"new_weight"`
	Explanation  string  `json:"explanation"`
}

type ReconsolidationReport struct {
	SignalType string                 `json:"signal_type"` // positive_adoption | implicit_exception | soft_friction | neutral
	Events     []ReconsolidationEvent `json:"events"`
}

func detectImplicitContextLabel(msg string) (string, bool) {
	low := strings.ToLower(msg)
	ctxMap := []struct {
		label string
		cues  []string
	}{
		{"商务应酬", []string{"陪客户", "商务", "应酬", "请客", "client", "business dinner"}},
		{"临时脚本", []string{"临时", "一次性", "随便写", "quick script", "one-off", "temporarily"}},
		{"周末放松", []string{"周末", "度假", "放纵一次", "weekend", "vacation"}},
		{"特殊例外", []string{"算了这次", "这一次", "破例", "偶尔", "just this once", "exception"}},
	}
	for _, item := range ctxMap {
		for _, c := range item.cues {
			if strings.Contains(low, c) {
				return item.label, true
			}
		}
	}
	return "", false
}

// ProcessImplicitFeedback updates SynapticWeight or performs automatic Context Splitting
// on the memories that were recalled in the previous turn based on the user's implicit reply.
func (vm *TenantVM) ProcessImplicitFeedback(userMsg string, targetIDs []string) ReconsolidationReport {
	low := strings.ToLower(strings.TrimSpace(userMsg))
	rep := ReconsolidationReport{SignalType: "neutral", Events: make([]ReconsolidationEvent, 0)}
	if low == "" {
		return rep
	}

	vm.mu.Lock()
	defer vm.mu.Unlock()

	if len(targetIDs) == 0 {
		targetIDs = vm.lastRecalledIDs
	}
	if len(targetIDs) == 0 {
		return rep
	}

	findEntry := func(id string) *CognitiveEntry {
		if e, ok := vm.l1Entries[id]; ok {
			return e
		}
		if e, ok := vm.l2Entries[id]; ok {
			return e
		}
		return nil
	}

	// 1. Implicit Exception / Context Splitting (e.g. "算了今天陪客户还是点个海鲜吧")
	if ctxLabel, isExc := detectImplicitContextLabel(userMsg); isExc {
		rep.SignalType = "implicit_exception"
		for _, id := range targetIDs {
			e := findEntry(id)
			if e == nil {
				continue
			}
			if e.SynapticWeight == 0 {
				e.SynapticWeight = 1.0
			}
			if e.ContextWeights == nil {
				e.ContextWeights = map[string]float64{"default": 0.95}
			}
			e.ContextWeights[ctxLabel] = 0.35
			rep.Events = append(rep.Events, ReconsolidationEvent{
				EntryID:      e.EntryID,
				Snippet:      truncateLabel(e.Content, 28),
				Action:       "context_split",
				ContextLabel: ctxLabel,
				NewWeight:    0.35,
				Explanation:  fmt.Sprintf("检测到隐式例外语境「%s」，记忆自动分裂为概率边界：default=0.95 | %s=0.35", ctxLabel, ctxLabel),
			})
		}
		vm.invalidateViewCacheLocked()
		return rep
	}

	// 2. Implicit Positive Adoption
	for _, pos := range []string{"好的", "就按这个", "不错", "很棒", "继续", "可以", "采纳", "太懂我", "sounds good", "great", "perfect", "proceed"} {
		if strings.Contains(low, pos) {
			rep.SignalType = "positive_adoption"
			for _, id := range targetIDs {
				e := findEntry(id)
				if e == nil {
					continue
				}
				if e.SynapticWeight == 0 {
					e.SynapticWeight = 1.0
				}
				e.SynapticWeight = math.Min(2.0, math.Round((e.SynapticWeight+0.12)*100)/100)
				e.ReinforcementCount++
				rep.Events = append(rep.Events, ReconsolidationEvent{
					EntryID:     e.EntryID,
					Snippet:     truncateLabel(e.Content, 28),
					Action:      "reinforced",
					NewWeight:   e.SynapticWeight,
					Explanation: fmt.Sprintf("隐式采纳正强化：突触权重提升至 %.2f", e.SynapticWeight),
				})
			}
			return rep
		}
	}

	// 3. Soft Friction / Implicit Ignore
	for _, neg := range []string{"换一个", "不太合适", "不太行", "再想想", "不是我想要的", "try another", "not quite"} {
		if strings.Contains(low, neg) {
			rep.SignalType = "soft_friction"
			for _, id := range targetIDs {
				e := findEntry(id)
				if e == nil {
					continue
				}
				if e.SynapticWeight == 0 {
					e.SynapticWeight = 1.0
				}
				e.SynapticWeight = math.Max(0.25, math.Round((e.SynapticWeight-0.15)*100)/100)
				rep.Events = append(rep.Events, ReconsolidationEvent{
					EntryID:     e.EntryID,
					Snippet:     truncateLabel(e.Content, 28),
					Action:      "decayed",
					NewWeight:   e.SynapticWeight,
					Explanation: fmt.Sprintf("检测到隐式否决摩擦：突触权重平滑衰减至 %.2f", e.SynapticWeight),
				})
			}
			return rep
		}
	}
	return rep
}

// --- 4. Executable Cognitive Constraint Solver (Memory-as-Constraint-Solver) ---

type ConstraintNode struct {
	EntryID      string  `json:"entry_id"`
	EntityID     string  `json:"entity_id"`
	Domain       string  `json:"domain"`
	Hardness     string  `json:"hardness"` // HARD_VETO | SOFT_PREF
	Polarity     string  `json:"polarity"` // FORBID | PREFER | BOUND
	Weight       float64 `json:"weight"`
	NumericBound int     `json:"numeric_bound,omitempty"`
	Content      string  `json:"content"`
}

type ConstraintConflict struct {
	ConstraintA      ConstraintNode `json:"constraint_a"`
	ConstraintB      ConstraintNode `json:"constraint_b"`
	TensionDomain    string         `json:"tension_domain"`
	FeasibleSolution string         `json:"feasible_solution"`
}

type DecisionContract struct {
	Query            string               `json:"query"`
	HardVetoes       []ConstraintNode     `json:"hard_vetoes"`
	SoftObjectives   []ConstraintNode     `json:"soft_objectives"`
	Conflicts        []ConstraintConflict `json:"conflicts"`
	RenderedContract string               `json:"rendered_contract"`
}

var reBudgetBound = regexp.MustCompile(`(?:预算|不超过|上限|budget|under|max)[^\d]{0,6}(\d{3,6})`)

func compileEntryToConstraint(e CognitiveEntry, isL1 bool) ConstraintNode {
	low := strings.ToLower(e.Content)
	hardness := "SOFT_PREF"
	if isL1 || isHardRuleLine(e.Content) {
		hardness = "HARD_VETO"
	}
	polarity := "PREFER"
	for _, f := range []string{"过敏", "不能", "禁止", "严禁", "讨厌", "不要", "绝不", "避开", "never", "forbid", "allergic", "avoid"} {
		if strings.Contains(low, f) {
			polarity = "FORBID"
			break
		}
	}
	bound := 0
	if m := reBudgetBound.FindStringSubmatch(e.Content); len(m) == 2 {
		if v, err := strconv.Atoi(m[1]); err == nil {
			bound = v
			polarity = "BOUND"
		}
	}
	dom := "general"
	if len(e.ImpactTags) > 0 {
		dom = e.ImpactTags[0]
	}
	w := e.Priority
	if e.SynapticWeight > 0 {
		w *= e.SynapticWeight
	}
	return ConstraintNode{
		EntryID:      e.EntryID,
		EntityID:     e.Scope.EntityID,
		Domain:       dom,
		Hardness:     hardness,
		Polarity:     polarity,
		Weight:       math.Round(w*100) / 100,
		NumericBound: bound,
		Content:      e.Content,
	}
}

// SolveConstraints compiles relevant memories (across user:self and related entities on joint tasks)
// into executable ConstraintNodes, detects inter-constraint conflicts, and synthesizes a feasible
// Decision Contract BEFORE calling the LLM.
func (vm *TenantVM) SolveConstraints(query, exposureCtx string) DecisionContract {
	if exposureCtx == "" {
		exposureCtx = ExposurePrivateSolo
	}
	contract := DecisionContract{
		Query:          query,
		HardVetoes:     make([]ConstraintNode, 0),
		SoftObjectives: make([]ConstraintNode, 0),
		Conflicts:      make([]ConstraintConflict, 0),
	}

	snap := vm.Snapshot()
	_, qTags := ExtractImpacts(query)
	qTagSet := make(map[string]bool, len(qTags))
	for _, t := range qTags {
		if t != "general" {
			qTagSet[t] = true
		}
	}
	joint := isJointActivityQuery(query)

	nodes := make([]ConstraintNode, 0, 12)
	allowedPub := func(e CognitiveEntry) bool {
		if e.PrivacyLevel == PrivacyS4 {
			return false
		}
		if exposureCtx == ExposurePublicScreen && len(e.EffectiveScope.AllowContexts) > 0 {
			for _, c := range e.EffectiveScope.AllowContexts {
				if c == ExposurePublicScreen {
					return true
				}
			}
			return false
		}
		return true
	}

	for _, e := range snap.L1Entries {
		if !allowedPub(e) {
			continue
		}
		nodes = append(nodes, compileEntryToConstraint(e, true))
	}
	for _, e := range snap.L2Entries {
		if !allowedPub(e) {
			continue
		}
		if !joint && e.Scope.EntityID != "user:self" {
			continue
		}
		// Include if domain overlaps query tags, or joint activity, or budget bound
		matched := joint || len(qTagSet) == 0
		for _, t := range e.ImpactTags {
			if qTagSet[t] {
				matched = true
				break
			}
		}
		if matched {
			nodes = append(nodes, compileEntryToConstraint(e, false))
		}
	}

	for _, n := range nodes {
		if n.Hardness == "HARD_VETO" {
			contract.HardVetoes = append(contract.HardVetoes, n)
		} else {
			contract.SoftObjectives = append(contract.SoftObjectives, n)
		}
	}

	// Pairwise conflict detection: FORBID vs PREFER in the same domain (or cross-entity tension)
	for i := 0; i < len(nodes); i++ {
		for j := i + 1; j < len(nodes); j++ {
			a, b := nodes[i], nodes[j]
			if a.Domain != b.Domain || a.Domain == "general" {
				continue
			}
			if (a.Polarity == "FORBID" && b.Polarity == "PREFER") || (a.Polarity == "PREFER" && b.Polarity == "FORBID") {
				forbidNode, preferNode := a, b
				if a.Polarity == "PREFER" {
					forbidNode, preferNode = b, a
				}
				solution := fmt.Sprintf(
					"优先满足硬底线 [%s: %s]，同时在安全子集内满足 [%s: %s]（剔除冲突项，保留兼容折中解）。",
					forbidNode.EntityID, truncateLabel(forbidNode.Content, 20),
					preferNode.EntityID, truncateLabel(preferNode.Content, 20),
				)
				contract.Conflicts = append(contract.Conflicts, ConstraintConflict{
					ConstraintA:      forbidNode,
					ConstraintB:      preferNode,
					TensionDomain:    a.Domain,
					FeasibleSolution: solution,
				})
			}
		}
	}

	var sb strings.Builder
	sb.WriteString("[EXECUTABLE DECISION CONTRACT — SOLVED IN LOCAL KERNEL]")
	if len(contract.HardVetoes) > 0 {
		sb.WriteString("\n• HARD VETOES (MUST SATISFY):")
		for _, v := range contract.HardVetoes {
			sb.WriteString(fmt.Sprintf("\n  - [%s | #%s] %s", v.EntityID, v.Domain, v.Content))
		}
	}
	if len(contract.SoftObjectives) > 0 {
		sb.WriteString("\n• WEIGHTED PREFERENCES:")
		for _, o := range contract.SoftObjectives {
			sb.WriteString(fmt.Sprintf("\n  - (w=%.2f | %s | #%s) %s", o.Weight, o.EntityID, o.Domain, o.Content))
		}
	}
	if len(contract.Conflicts) > 0 {
		sb.WriteString("\n• RESOLVED CONFLICTS & FEASIBLE SPACE:")
		for _, c := range contract.Conflicts {
			sb.WriteString(fmt.Sprintf("\n  ⚡ [#%s 张力] %s", c.TensionDomain, c.FeasibleSolution))
		}
	}
	contract.RenderedContract = sb.String()
	return contract
}

// CognitiveBrainSnapshot aggregates all 4 paradigm states for the Inspector UI.
type CognitiveBrainSnapshot struct {
	Prior        PriorModel   `json:"prior"`
	MetaSchemas  []MetaSchema `json:"meta_schemas"`
	RecentActive int          `json:"recent_active_count"`
}

func (vm *TenantVM) CognitiveBrainStatus() CognitiveBrainSnapshot {
	schemas := vm.GetMetaSchemas()
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	p := PriorModel{DomainFreq: map[string]int{}}
	if vm.prior != nil {
		p = *vm.prior
	}
	return CognitiveBrainSnapshot{
		Prior:        p,
		MetaSchemas:  schemas,
		RecentActive: len(vm.lastRecalledIDs),
	}
}
