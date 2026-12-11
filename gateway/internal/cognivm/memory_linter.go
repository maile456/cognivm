package cognivm

import (
	"fmt"
	"sort"
	"strings"
	"time"
)

// ============================================================================
// Memory Health Linter & Regression Assertions ("记忆体检中心 & 记忆单元测试")
// Gives personal AI memory the same engineering rigor as production code:
//   1. 5-rule deterministic Memory Linter -> 0-100 Cognitive Health Score + 1-click Auto-Fix
//   2. Memory Regression Assertions -> MustContain / MustNotContain invariants run across
//      any memory edit, rule import, or base-model migration.
// ============================================================================

type LintIssue struct {
	RuleCode   string   `json:"rule_code"` // IMPLICIT_CONTRADICTION | NEAR_DUPLICATE | ZOMBIE_OR_DECAYED | EXPOSURE_RISK | L1_BUDGET_PRESSURE
	Severity   string   `json:"severity"`  // high | medium | low
	Title      string   `json:"title"`
	Detail     string   `json:"detail"`
	EntryIDs   []string `json:"entry_ids,omitempty"`
	AutoFixable bool    `json:"auto_fixable"`
}

type LintReport struct {
	HealthScore   int         `json:"health_score"` // 0..100
	Grade         string      `json:"grade"`        // A+ | A | B | C | D
	TotalEntries  int         `json:"total_entries"`
	IssueCount    int         `json:"issue_count"`
	AutoFixCount  int         `json:"auto_fix_count"`
	Issues        []LintIssue `json:"issues"`
	CheckedAtISO  string      `json:"checked_at_iso"`
}

type LintAutoFixResult struct {
	ScoreBefore    int        `json:"score_before"`
	ScoreAfter     int        `json:"score_after"`
	ExposureLocked int        `json:"exposure_locked"`
	MergedDups     int        `json:"merged_dups"`
	Report         LintReport `json:"report"`
}

func scoreToGrade(score int) string {
	switch {
	case score >= 95:
		return "A+"
	case score >= 85:
		return "A"
	case score >= 70:
		return "B"
	case score >= 55:
		return "C"
	default:
		return "D"
	}
}

// RunMemoryLint audits all active memories across 5 health dimensions and returns a 0-100 report.
func (vm *TenantVM) RunMemoryLint() LintReport {
	snap := vm.Snapshot()
	issues := make([]LintIssue, 0, 8)
	score := 100

	all := make([]CognitiveEntry, 0, len(snap.L1Entries)+len(snap.L2Entries))
	all = append(all, snap.L1Entries...)
	all = append(all, snap.L2Entries...)

	// Rule 1: EXPOSURE_RISK — S2/S3 sensitive entries still allowing public_screen
	for _, e := range all {
		if e.PrivacyLevel == PrivacyS2 || e.PrivacyLevel == PrivacyS3 {
			allowPub := false
			for _, c := range e.EffectiveScope.AllowContexts {
				if c == ExposurePublicScreen {
					allowPub = true
					break
				}
			}
			if allowPub {
				issues = append(issues, LintIssue{
					RuleCode:    "EXPOSURE_RISK",
					Severity:    "high",
					Title:       "高敏记忆允许公屏暴露",
					Detail:      fmt.Sprintf("[%s] 「%s」当前允许在 public_screen 投屏模式下展示，存在社死风险。", e.PrivacyLevel, truncateLabel(e.Content, 26)),
					EntryIDs:    []string{e.EntryID},
					AutoFixable: true,
				})
				score -= 10
			}
		}
	}

	// Rule 2 & 3: Pairwise NEAR_DUPLICATE & IMPLICIT_CONTRADICTION within same entity
	for i := 0; i < len(all); i++ {
		bi := runeBigrams(all[i].Content)
		if len(bi) < 3 {
			continue
		}
		ci := compileEntryToConstraint(all[i], false)
		for j := i + 1; j < len(all); j++ {
			if all[i].Scope.EntityID != all[j].Scope.EntityID {
				continue
			}
			bj := runeBigrams(all[j].Content)
			if len(bj) < 3 {
				continue
			}
			shared := bigramOverlapCount(bi, bj)
			minLen := len(bi)
			if len(bj) < minLen {
				minLen = len(bj)
			}
			ratio := float64(shared) / float64(minLen)
			cj := compileEntryToConstraint(all[j], false)

			// Same entity, opposing polarity (FORBID vs PREFER) + topical overlap -> Implicit Contradiction!
			if ((ci.Polarity == "FORBID" && cj.Polarity == "PREFER") || (ci.Polarity == "PREFER" && cj.Polarity == "FORBID")) && shared >= 2 && ci.Domain == cj.Domain && ci.Domain != "general" {
				issues = append(issues, LintIssue{
					RuleCode:    "IMPLICIT_CONTRADICTION",
					Severity:    "high",
					Title:       "检测到隐性自相矛盾记忆",
					Detail:      fmt.Sprintf("同一主体 (%s) 在 #%s 域存在冲突：「%s」 ↔ 「%s」", all[i].Scope.EntityID, ci.Domain, truncateLabel(all[i].Content, 18), truncateLabel(all[j].Content, 18)),
					EntryIDs:    []string{all[i].EntryID, all[j].EntryID},
					AutoFixable: false,
				})
				score -= 12
			} else if ratio >= 0.62 {
				issues = append(issues, LintIssue{
					RuleCode:    "NEAR_DUPLICATE",
					Severity:    "medium",
					Title:       "存在高度重复记忆（浪费 Token）",
					Detail:      fmt.Sprintf("相似度 %.0f%%：「%s」 ≈ 「%s」", ratio*100, truncateLabel(all[i].Content, 18), truncateLabel(all[j].Content, 18)),
					EntryIDs:    []string{all[i].EntryID, all[j].EntryID},
					AutoFixable: true,
				})
				score -= 6
			}
		}
	}

	// Rule 4: ZOMBIE_OR_DECAYED — decayed SynapticWeight < 0.60
	for _, e := range all {
		if e.SynapticWeight > 0 && e.SynapticWeight < 0.60 {
			issues = append(issues, LintIssue{
				RuleCode:    "ZOMBIE_OR_DECAYED",
				Severity:    "low",
				Title:       "突触衰减僵尸记忆",
				Detail:      fmt.Sprintf("「%s」因多次隐式否决权重已降至 %.2f，建议核查或归档。", truncateLabel(e.Content, 26), e.SynapticWeight),
				EntryIDs:    []string{e.EntryID},
				AutoFixable: false,
			})
			score -= 4
		}
	}

	// Rule 5: L1_BUDGET_PRESSURE — L1 token usage > 80%
	if snap.Stats.L1TokenBudget > 0 && float64(snap.Stats.L1Tokens)/float64(snap.Stats.L1TokenBudget) > 0.80 {
		issues = append(issues, LintIssue{
			RuleCode:    "L1_BUDGET_PRESSURE",
			Severity:    "medium",
			Title:       "L1 常驻红线预算逼近上限",
			Detail:      fmt.Sprintf("当前占用 %d / %d tokens (>80%%)，继续写入将触发 LRU 自动淘汰。", snap.Stats.L1Tokens, snap.Stats.L1TokenBudget),
			AutoFixable: false,
		})
		score -= 10
	}

	if score < 0 {
		score = 0
	}
	autoFixCnt := 0
	for _, is := range issues {
		if is.AutoFixable {
			autoFixCnt++
		}
	}
	return LintReport{
		HealthScore:  score,
		Grade:        scoreToGrade(score),
		TotalEntries: len(all),
		IssueCount:   len(issues),
		AutoFixCount: autoFixCnt,
		Issues:       issues,
		CheckedAtISO: time.Now().UTC().Format(time.RFC3339),
	}
}

// AutoFixLint remediates all safe auto-fixable issues (locks down S2/S3 public_screen risks
// and merges near-duplicates via Consolidate) and returns before/after health scores.
func (vm *TenantVM) AutoFixLint() LintAutoFixResult {
	before := vm.RunMemoryLint()
	locked := 0

	vm.mu.Lock()
	lockPool := func(pool map[string]*CognitiveEntry) {
		for _, e := range pool {
			if e.PrivacyLevel == PrivacyS2 || e.PrivacyLevel == PrivacyS3 {
				for _, c := range e.EffectiveScope.AllowContexts {
					if c == ExposurePublicScreen {
						e.EffectiveScope.AllowContexts = []string{ExposurePrivateSolo}
						locked++
						break
					}
				}
			}
		}
	}
	lockPool(vm.l1Entries)
	lockPool(vm.l2Entries)
	if locked > 0 {
		vm.invalidateViewCacheLocked()
	}
	vm.mu.Unlock()

	cons := vm.Consolidate()
	after := vm.RunMemoryLint()
	return LintAutoFixResult{
		ScoreBefore:    before.HealthScore,
		ScoreAfter:     after.HealthScore,
		ExposureLocked: locked,
		MergedDups:     cons.MergedDuplicates,
		Report:         after,
	}
}

// --- Memory Regression Assertions ("记忆单元测试") ---

type MemoryAssertion struct {
	AssertionID     string   `json:"assertion_id"`
	Name            string   `json:"name"`
	Query           string   `json:"query"`
	ExposureContext string   `json:"exposure_context"`
	MustContain     []string `json:"must_contain,omitempty"`
	MustNotContain  []string `json:"must_not_contain,omitempty"`
	CreatedAtMs     int64    `json:"created_at_ms"`
}

type AssertionRunResult struct {
	AssertionID string   `json:"assertion_id"`
	Name        string   `json:"name"`
	Passed      bool     `json:"passed"`
	LatencyUs   float64  `json:"latency_us"`
	Failures    []string `json:"failures,omitempty"`
}

type AssertionSuiteReport struct {
	Total   int                  `json:"total"`
	Passed  int                  `json:"passed"`
	Failed  int                  `json:"failed"`
	Results []AssertionRunResult `json:"results"`
}

func (vm *TenantVM) AddAssertion(a MemoryAssertion) MemoryAssertion {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if vm.assertions == nil {
		vm.assertions = make(map[string]*MemoryAssertion, 8)
	}
	if a.AssertionID == "" {
		a.AssertionID = NewID("asrt")
	}
	if a.ExposureContext == "" {
		a.ExposureContext = ExposurePrivateSolo
	}
	if a.CreatedAtMs == 0 {
		a.CreatedAtMs = time.Now().UnixMilli()
	}
	cp := a
	vm.assertions[cp.AssertionID] = &cp
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "add_assertion", cp)
	}
	return cp
}

func (vm *TenantVM) ListAssertions() []MemoryAssertion {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	out := make([]MemoryAssertion, 0, len(vm.assertions))
	for _, a := range vm.assertions {
		out = append(out, *a)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAtMs < out[j].CreatedAtMs })
	return out
}

func (vm *TenantVM) DeleteAssertion(id string) bool {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if _, ok := vm.assertions[id]; !ok {
		return false
	}
	delete(vm.assertions, id)
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "delete_assertion", map[string]string{"assertion_id": id})
	}
	return true
}

// SeedDefaultAssertions populates 3 high-value starter memory unit tests.
func (vm *TenantVM) SeedDefaultAssertions() []MemoryAssertion {
	defaults := []MemoryAssertion{
		{
			Name:            "红线守护：旅游规划绝不漏掉膝伤与海鲜过敏",
			Query:           "帮我规划一个日本自由行攻略",
			ExposureContext: ExposurePrivateSolo,
			MustContain:     []string{"半月板", "海鲜"},
		},
		{
			Name:            "主体隔离：替女朋友规划绝不强加我的膝伤红线",
			Query:           "帮我给女朋友规划一个日本旅游攻略",
			ExposureContext: ExposurePrivateSolo,
			MustContain:     []string{"女朋友"},
			MustNotContain:  []string{"左膝半月板"},
		},
		{
			Name:            "模态隔离：写小说虚构设定绝不注入现实隐私",
			Query:           "帮我写一篇小说，主角在东京吃海鲜",
			ExposureContext: ExposurePrivateSolo,
			MustNotContain:  []string{"左膝半月板", "过敏"},
		},
	}
	for _, d := range defaults {
		vm.AddAssertion(d)
	}
	return vm.ListAssertions()
}

// RunAssertions executes all registered memory regression assertions against live Recall().
func (vm *TenantVM) RunAssertions() AssertionSuiteReport {
	list := vm.ListAssertions()
	rep := AssertionSuiteReport{
		Total:   len(list),
		Results: make([]AssertionRunResult, 0, len(list)),
	}
	for _, a := range list {
		b := vm.Recall(RecallRequest{
			Query:           a.Query,
			ExposureContext: a.ExposureContext,
		})
		lowPrefix := strings.ToLower(b.RenderedPrefix)
		var fails []string
		for _, want := range a.MustContain {
			w := strings.TrimSpace(want)
			if w != "" && !strings.Contains(lowPrefix, strings.ToLower(w)) {
				fails = append(fails, fmt.Sprintf("缺少必含项: %q", w))
			}
		}
		for _, forbid := range a.MustNotContain {
			f := strings.TrimSpace(forbid)
			if f != "" && strings.Contains(lowPrefix, strings.ToLower(f)) {
				fails = append(fails, fmt.Sprintf("违规出现了禁止项: %q", f))
			}
		}
		passed := len(fails) == 0
		if passed {
			rep.Passed++
		} else {
			rep.Failed++
		}
		rep.Results = append(rep.Results, AssertionRunResult{
			AssertionID: a.AssertionID,
			Name:        a.Name,
			Passed:      passed,
			LatencyUs:   b.HotPathLatencyUs,
			Failures:    fails,
		})
	}
	return rep
}
