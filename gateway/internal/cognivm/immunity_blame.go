package cognivm

import (
	"math"
	"sort"
	"strings"
	"time"
)

// --- Innovation 1: Mistake & Correction Immunity System ("犯错免疫系统") ---
// Automatically detects when the user corrects or rejects an AI output ("回退", "别用", "不要再",
// "改的不好", "don't use", "never do") and crystallizes a high-priority negative guardrail
// so the AI stops repeating the same mistake across sessions.

type ImmunityRule struct {
	RuleID      string   `json:"rule_id"`
	Trigger     string   `json:"trigger"`   // Context / scenario where mistake happened
	Forbidden   string   `json:"forbidden"` // What the AI must NEVER repeat
	Preferred   string   `json:"preferred"` // What the user wants instead
	ImpactTags  []string `json:"impact_tags"`
	HitCount    int      `json:"hit_count"`
	CreatedAtMs int64    `json:"created_at_ms"`
}

type CorrectionResult struct {
	Detected bool          `json:"detected"`
	Rule     *ImmunityRule `json:"rule,omitempty"`
}

var correctionMarkers = []string{
	"回退", "改的不好", "改得不好", "别用", "不要再", "不要改", "禁止改", "说了多少次",
	"不是这样", "错了", "搞错了", "别动我", "别乱改", "不要动", "别删",
	"don't use", "do not use", "stop using", "never use", "revert", "rollback",
	"wrong approach", "told you not to", "don't change", "don't touch",
}

func isCorrectionMessage(msg string) bool {
	low := strings.ToLower(strings.TrimSpace(msg))
	if len([]rune(low)) < 3 {
		return false
	}
	for _, m := range correctionMarkers {
		if strings.Contains(low, m) {
			return true
		}
	}
	return false
}

// AddImmunityRule manually or automatically adds a mistake-immunity guardrail.
func (vm *TenantVM) AddImmunityRule(trigger, forbidden, preferred string) ImmunityRule {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	combined := strings.TrimSpace(trigger + " " + forbidden + " " + preferred)
	_, tags := ExtractImpacts(combined)
	rule := &ImmunityRule{
		RuleID:      NewID("imm"),
		Trigger:     strings.TrimSpace(trigger),
		Forbidden:   strings.TrimSpace(forbidden),
		Preferred:   strings.TrimSpace(preferred),
		ImpactTags:  tags,
		CreatedAtMs: time.Now().UnixMilli(),
	}
	if vm.immunityRules == nil {
		vm.immunityRules = make(map[string]*ImmunityRule, 8)
	}
	vm.immunityRules[rule.RuleID] = rule
	vm.invalidateViewCacheLocked()
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "add_immunity", *rule)
	}
	return *rule
}

// ListImmunityRules returns all active mistake-immunity rules sorted newest first.
func (vm *TenantVM) ListImmunityRules() []ImmunityRule {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	out := make([]ImmunityRule, 0, len(vm.immunityRules))
	for _, r := range vm.immunityRules {
		out = append(out, *r)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAtMs > out[j].CreatedAtMs })
	return out
}

// DeleteImmunityRule removes a mistake-immunity guardrail by ID.
func (vm *TenantVM) DeleteImmunityRule(ruleID string) bool {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if _, ok := vm.immunityRules[ruleID]; !ok {
		return false
	}
	delete(vm.immunityRules, ruleID)
	vm.invalidateViewCacheLocked()
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "delete_immunity", map[string]string{"rule_id": ruleID})
	}
	return true
}

// DetectAndRecordCorrection inspects a user reply (optionally paired with the previous AI reply)
// and automatically creates a Mistake Immunity Rule when a correction/rejection signal is present.
func (vm *TenantVM) DetectAndRecordCorrection(prevAssistantReply, userCorrection string) CorrectionResult {
	if !isCorrectionMessage(userCorrection) || DetectSemanticPrivacy(userCorrection, nil).Level >= PrivacyS2 || DetectSemanticPrivacy(prevAssistantReply, nil).Level >= PrivacyS2 {
		return CorrectionResult{Detected: false}
	}
	trigger := "通用开发与交互场景"
	if strings.TrimSpace(prevAssistantReply) != "" {
		trigger = truncateLabel(prevAssistantReply, 32)
	}
	forbidden := truncateLabel(strings.TrimSpace(userCorrection), 48)
	preferred := "严格遵循用户纠正指令：" + strings.TrimSpace(userCorrection)

	// Avoid duplicate immunity rules for the same correction text
	vm.mu.RLock()
	for _, existing := range vm.immunityRules {
		if existing.Forbidden == forbidden {
			cp := *existing
			vm.mu.RUnlock()
			return CorrectionResult{Detected: true, Rule: &cp}
		}
	}
	vm.mu.RUnlock()

	r := vm.AddImmunityRule(trigger, forbidden, preferred)
	return CorrectionResult{Detected: true, Rule: &r}
}

// MatchImmunityRules finds mistake-immunity guardrails relevant to the current query
// (via impact tag overlap or Rune 2-gram overlap) and increments their HitCount.
func (vm *TenantVM) MatchImmunityRules(query string) []ImmunityRule {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if len(vm.immunityRules) == 0 {
		return nil
	}
	_, qTags := ExtractImpacts(query)
	qTagSet := make(map[string]bool, len(qTags))
	for _, t := range qTags {
		if t != "general" {
			qTagSet[t] = true
		}
	}
	qBi := runeBigrams(query)

	matched := make([]ImmunityRule, 0, 4)
	for _, r := range vm.immunityRules {
		hit := false
		for _, rt := range r.ImpactTags {
			if qTagSet[rt] {
				hit = true
				break
			}
		}
		if !hit && bigramOverlapCount(qBi, runeBigrams(r.Trigger+" "+r.Forbidden+" "+r.Preferred)) >= 2 {
			hit = true
		}
		if hit {
			r.HitCount++
			matched = append(matched, *r)
		}
	}
	sort.Slice(matched, func(i, j int) bool { return matched[i].HitCount > matched[j].HitCount })
	if len(matched) > 3 {
		matched = matched[:3]
	}
	return matched
}

// --- Innovation 2: Memory Attribution / "git blame" for AI Replies ---
// Explains WHICH specific memory entries influenced a given AI response, with overlap
// confidence and matched key terms, enabling 1-click "Blame & Fix" when AI behaves strangely.

type AttributionHit struct {
	EntryID      string   `json:"entry_id"`
	Tier         string   `json:"tier"` // l1_core | l2_paged | immunity
	Snippet      string   `json:"snippet"`
	Confidence   float64  `json:"confidence"`
	MatchedTerms []string `json:"matched_terms"`
}

// AttributeReply performs lightweight lexical & bigram attribution between an AI reply
// and the candidate memory IDs that were injected into its context.
func (vm *TenantVM) AttributeReply(reply string, candidateIDs []string) []AttributionHit {
	if strings.TrimSpace(reply) == "" {
		return nil
	}
	replyTokens := tokenizeHybrid(reply)
	replySet := make(map[string]bool, len(replyTokens))
	for _, tk := range replyTokens {
		if len([]rune(tk)) >= 2 {
			replySet[tk] = true
		}
	}
	if len(replySet) == 0 {
		return nil
	}

	vm.mu.RLock()
	defer vm.mu.RUnlock()

	checkIDs := make(map[string]bool, len(candidateIDs))
	for _, id := range candidateIDs {
		checkIDs[id] = true
	}

	scoreText := func(id, tier, content string) (AttributionHit, bool) {
		toks := tokenizeHybrid(content)
		seen := make(map[string]bool)
		matched := make([]string, 0, 6)
		totalLong := 0
		for _, tk := range toks {
			if len([]rune(tk)) < 2 || seen[tk] {
				continue
			}
			seen[tk] = true
			totalLong++
			if replySet[tk] {
				matched = append(matched, tk)
			}
		}
		if len(matched) == 0 || totalLong == 0 {
			return AttributionHit{}, false
		}
		conf := float64(len(matched)) / math.Min(float64(totalLong), 8.0)
		if conf > 0.99 {
			conf = 0.99
		}
		if len(matched) > 5 {
			matched = matched[:5]
		}
		return AttributionHit{
			EntryID:      id,
			Tier:         tier,
			Snippet:      truncateLabel(content, 44),
			Confidence:   math.Round(conf*100) / 100,
			MatchedTerms: matched,
		}, true
	}

	hits := make([]AttributionHit, 0, 6)
	for id, e := range vm.l1Entries {
		if len(checkIDs) > 0 && !checkIDs[id] {
			continue
		}
		if h, ok := scoreText(id, string(TierL1Core), e.Content); ok {
			hits = append(hits, h)
		}
	}
	for id, e := range vm.l2Entries {
		if len(checkIDs) > 0 && !checkIDs[id] {
			continue
		}
		if h, ok := scoreText(id, string(TierL2Paged), e.Content); ok {
			hits = append(hits, h)
		}
	}
	for id, r := range vm.immunityRules {
		if h, ok := scoreText(id, "immunity", r.Forbidden+" "+r.Preferred); ok {
			hits = append(hits, h)
		}
	}

	sort.Slice(hits, func(i, j int) bool { return hits[i].Confidence > hits[j].Confidence })
	if len(hits) > 5 {
		hits = hits[:5]
	}
	return hits
}
