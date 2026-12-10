package cognivm

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"hash/fnv"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

var (
	reIP    = regexp.MustCompile(`\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b`)
	reDate  = regexp.MustCompile(`\b\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\b`)
	rePlate = regexp.MustCompile(`[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][A-Z0-9]{5,6}`)
)

// TenantVM is an isolated per-tenant Cognitive Virtual Memory OS instance.
// Protected by its own RWMutex so Hot-Path Recalls run concurrently without blocking each other.
type TenantVM struct {
	mu               sync.RWMutex
	tenantID         string
	baseModelVersion string
	l1TokenBudget    int
	confirmThreshold int

	ledger     *ColdLedger
	piiVault   *PIIVault
	l1Entries  map[string]*CognitiveEntry
	l2Entries  map[string]*CognitiveEntry
	tentative  map[string]*CognitiveEntry
	exactFacts map[string]*ExactFact
	scratchpad map[string][]*ScratchpadEntry
	kvPages    map[string]*CompiledKVPage

	evictionCount  int
	kvCompilations int
}

func NewTenantVM(tenantID, baseModel string, l1Budget int) *TenantVM {
	if baseModel == "" {
		baseModel = "gemini-4-v1"
	}
	if l1Budget <= 0 {
		l1Budget = 2000
	}
	return &TenantVM{
		tenantID:         tenantID,
		baseModelVersion: baseModel,
		l1TokenBudget:    l1Budget,
		confirmThreshold: 2,
		ledger:           NewColdLedger(),
		piiVault:         NewPIIVault(),
		l1Entries:        make(map[string]*CognitiveEntry, 16),
		l2Entries:        make(map[string]*CognitiveEntry, 32),
		tentative:        make(map[string]*CognitiveEntry, 16),
		exactFacts:       make(map[string]*ExactFact, 16),
		scratchpad:       make(map[string][]*ScratchpadEntry, 4),
		kvPages:          make(map[string]*CompiledKVPage, 16),
	}
}

func (vm *TenantVM) Ingest(req IngestRequest) IngestResponse {
	vm.mu.Lock()
	defer vm.mu.Unlock()

	if req.SessionID == "" {
		req.SessionID = "default"
	}
	if req.TrustTier == "" {
		req.TrustTier = TrustUserDirect
	}
	if req.EntityID == "" {
		req.EntityID = "user:self"
	}
	if req.Modality == "" {
		req.Modality = ModalityReal
	}
	if req.Domain == "" {
		req.Domain = "general"
	}
	if req.Priority <= 0 {
		req.Priority = 1.0
	}

	mask, tags := ExtractImpacts(req.Content)
	scope := ScopeHeader{EntityID: req.EntityID, Modality: req.Modality, Domain: req.Domain}

	// 1. Soft-Taint Isolation for UNTRUSTED_WEB
	if req.TrustTier == TrustUntrustedWeb {
		se := &ScratchpadEntry{
			EntryID:    NewID("scr"),
			SessionID:  req.SessionID,
			Source:     req.Source,
			Content:    req.Content,
			ImpactMask: mask,
			ImpactTags: tags,
			CreatedAt:  time.Now().UnixMilli(),
		}
		vm.scratchpad[req.SessionID] = append(vm.scratchpad[req.SessionID], se)
		return IngestResponse{RoutedTo: "workspace_scratchpad", ScratchpadEntryID: se.EntryID}
	}

	// 2. Ephemeral Task -> Cold Ledger Only
	if req.TrustTier == TrustEphemeralTask {
		ev, _ := vm.ledger.Append(req.SessionID, req.TrustTier, scope, StatusAssumed, mask, req.Content)
		return IngestResponse{RoutedTo: "cold_ledger_only", EventID: ev.EventID}
	}

	// 3. On-Device Semantic Privacy Gate (SPCS v1.0)
	assessment := DetectSemanticPrivacy(req.Content, nil)
	if assessment.Level == PrivacyS4 {
		// Fail-Closed: S4 critical semantic privacy (e.g. minor unplanned pregnancy/abortion)
		// is NEVER written to Cold Ledger, L1, L2, Tentative, or Symbolic Store!
		return IngestResponse{
			RoutedTo: "blocked_s4_privacy",
			Privacy:  &assessment,
		}
	}

	// 4. Trusted Path
	status := StatusTentative
	if assessment.Level == PrivacyS3 {
		// S3 high-sensitivity privacy ALWAYS requires explicit user opt-in
		status = StatusTentative
	} else if req.HardConstraint || req.ImmediateConfirm || assessment.Level == PrivacyS2 {
		status = StatusConfirmed
	}
	ev, _ := vm.ledger.Append(req.SessionID, req.TrustTier, scope, status, mask, req.Content)

	// Auto-extract lossless exact symbolic facts
	factsCount := vm.autoExtractFactsLocked(req.Content, req.EntityID, ev.EventID)

	now := time.Now().UnixMilli()
	entry := &CognitiveEntry{
		EntryID:            NewID("cog"),
		Content:            strings.TrimSpace(req.Content),
		Scope:              scope,
		ImpactMask:         mask,
		ImpactTags:         tags,
		Status:             status,
		PrivacyLevel:       assessment.Level,
		PrivacyDomains:     assessment.Domains,
		PrivacyRationale:   assessment.Rationale,
		EffectiveScope:     assessment.RecommendedPolicy,
		SourceEventIDs:     []string{ev.EventID},
		ReinforcementCount: 1,
		Priority:           req.Priority,
		TokenCount:         EstimateTokens(req.Content),
		LastAccessedMs:     now,
		CreatedAtMs:        now,
	}

	routed := "tentative_hypothesis"
	if assessment.Level == PrivacyS3 {
		routed = "explicit_opt_in_s3"
	}
	if status == StatusConfirmed {
		if req.HardConstraint && req.EntityID == "user:self" && assessment.Level != PrivacyS2 {
			if entry.Priority < 2.0 {
				entry.Priority = 2.0
			}
			vm.l1Entries[entry.EntryID] = entry
			vm.enforceL1BudgetLocked()
			vm.markPageDirtyLocked("l1_core::user:self")
			if _, stillInL1 := vm.l1Entries[entry.EntryID]; stillInL1 {
				routed = string(TierL1Core)
			} else {
				routed = string(TierL2Paged)
			}
		} else {
			vm.l2Entries[entry.EntryID] = entry
			for _, tag := range tags {
				vm.markPageDirtyLocked(l2PageID(req.EntityID, tag))
			}
			if assessment.Level == PrivacyS2 {
				routed = "ephemeral_ttl_s2"
			} else {
				routed = string(TierL2Paged)
			}
		}
	} else {
		vm.tentative[entry.EntryID] = entry
	}

	return IngestResponse{
		RoutedTo:         routed,
		EventID:          ev.EventID,
		CognitiveEntryID: entry.EntryID,
		ExactFactsCount:  factsCount,
		Privacy:          &assessment,
	}
}

func (vm *TenantVM) autoExtractFactsLocked(text, entityID, eventID string) int {
	added := 0
	now := time.Now().UnixMilli()
	add := func(cat, val string) {
		f := &ExactFact{
			FactID:        NewID("fact"),
			Key:           cat,
			Value:         val,
			EntityID:      entityID,
			Category:      cat,
			SourceEventID: eventID,
			UpdatedAtMs:   now,
		}
		vm.exactFacts[f.FactID] = f
		added++
	}
	for _, m := range reIP.FindAllString(text, -1) {
		add("ip_address", m)
	}
	for _, m := range reDate.FindAllString(text, -1) {
		add("date", m)
	}
	for _, m := range rePlate.FindAllString(text, -1) {
		add("license_plate", m)
	}
	return added
}

func (vm *TenantVM) RecordExactFact(key, value, entityID, category string) ExactFact {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if entityID == "" {
		entityID = "user:self"
	}
	if category == "" {
		category = "general"
	}
	scope := ScopeHeader{EntityID: entityID, Modality: ModalityReal, Domain: category}
	ev, _ := vm.ledger.Append("default", TrustUserDirect, scope, StatusConfirmed, ImpactGeneral, key+": "+value)
	f := &ExactFact{
		FactID:        NewID("fact"),
		Key:           key,
		Value:         value,
		EntityID:      entityID,
		Category:      category,
		SourceEventID: ev.EventID,
		UpdatedAtMs:   time.Now().UnixMilli(),
	}
	vm.exactFacts[f.FactID] = f
	return *f
}

func (vm *TenantVM) l1TokenUsageLocked() int {
	total := 0
	for _, e := range vm.l1Entries {
		total += e.TokenCount
	}
	return total
}

func (vm *TenantVM) enforceL1BudgetLocked() {
	for vm.l1TokenUsageLocked() > vm.l1TokenBudget && len(vm.l1Entries) > 1 {
		var victim *CognitiveEntry
		var minScore float64
		for _, e := range vm.l1Entries {
			score := e.Priority * (1.0 + 0.25*float64(e.ReinforcementCount))
			if victim == nil || score < minScore || (score == minScore && e.LastAccessedMs < victim.LastAccessedMs) {
				victim = e
				minScore = score
			}
		}
		if victim == nil {
			break
		}
		delete(vm.l1Entries, victim.EntryID)
		vm.l2Entries[victim.EntryID] = victim
		for _, tag := range victim.ImpactTags {
			vm.markPageDirtyLocked(l2PageID(victim.Scope.EntityID, tag))
		}
		vm.evictionCount++
	}
}

func l2PageID(entityID, tag string) string {
	return "l2_page::" + entityID + "::" + tag
}

func (vm *TenantVM) markPageDirtyLocked(pageID string) {
	if p, ok := vm.kvPages[pageID]; ok {
		p.Dirty = true
	}
}

func (vm *TenantVM) compilePageLocked(pageID string, tier MemoryTier, entries []*CognitiveEntry, header string) *CompiledKVPage {
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].Priority != entries[j].Priority {
			return entries[i].Priority > entries[j].Priority
		}
		return entries[i].CreatedAtMs < entries[j].CreatedAtMs
	})

	var sb strings.Builder
	tokens := 0
	ids := make([]string, 0, len(entries))
	if len(entries) > 0 {
		sb.WriteString(header)
		for _, e := range entries {
			sb.WriteByte('\n')
			sb.WriteString("- [entity=")
			sb.WriteString(e.Scope.EntityID)
			sb.WriteString(" | modality=")
			sb.WriteString(string(e.Scope.Modality))
			sb.WriteString(" | impacts=")
			sb.WriteString(strings.Join(e.ImpactTags, ","))
			sb.WriteString("] ")
			sb.WriteString(e.Content)
			tokens += e.TokenCount
			ids = append(ids, e.EntryID)
		}
	}
	rendered := sb.String()
	sum := sha256.Sum256([]byte(vm.baseModelVersion + "|" + pageID + "|" + rendered))

	page := &CompiledKVPage{
		PageID:           pageID,
		Tier:             tier,
		BaseModelVersion: vm.baseModelVersion,
		PrefixHash:       hex.EncodeToString(sum[:8]),
		TokenCount:       tokens,
		RenderedText:     rendered,
		EntryIDs:         ids,
		CompiledAtMs:     time.Now().UnixMilli(),
		Dirty:            false,
	}
	vm.kvPages[pageID] = page
	vm.kvCompilations++
	return page
}

// Recall executes the Hot-Path virtual memory lookup with RLock fast-path!
func (vm *TenantVM) Recall(req RecallRequest) RecallBundle {
	start := time.Now()

	entity, modality := AnalyzeQueryScope(req.Query)
	if req.EntityOverride != "" {
		entity = req.EntityOverride
	}
	if req.ModalityOverride != "" {
		modality = req.ModalityOverride
	}
	queryMask, tags := ExtractImpacts(req.Query)

	// Fast-Path Read Lock: check if all needed KV pages are already clean & cached.
	vm.mu.RLock()
	needCompile := false
	var l1Page *CompiledKVPage
	kvHits := 0
	kvMisses := 0

	if entity == "user:self" && (modality == ModalityReal || modality == ModalityHypothetical) {
		p, ok := vm.kvPages["l1_core::user:self"]
		if ok && !p.Dirty && p.BaseModelVersion == vm.baseModelVersion {
			cp := *p
			l1Page = &cp
			kvHits++
		} else if len(vm.l1Entries) > 0 {
			needCompile = true
		}
	}

	l2Pages := make([]CompiledKVPage, 0, len(tags))
	if !needCompile && modality != ModalityFictional {
		for _, tag := range tags {
			pid := l2PageID(entity, tag)
			if p, ok := vm.kvPages[pid]; ok && !p.Dirty && p.BaseModelVersion == vm.baseModelVersion {
				if p.RenderedText != "" {
					l2Pages = append(l2Pages, *p)
				}
				kvHits++
			} else {
				// Check if any L2 entries match this (entity, queryMask)
				for _, e := range vm.l2Entries {
					if e.Scope.EntityID == entity && (e.ImpactMask&queryMask) != 0 {
						needCompile = true
						break
					}
				}
			}
			if needCompile {
				break
			}
		}
	}

	var exactFacts []ExactFact
	if !needCompile && modality != ModalityFictional {
		exactFacts = vm.queryFactsLocked(req.Query, entity)
	}
	vm.mu.RUnlock()

	// Slow-Path Write Lock (only on KV cache miss / dirty page rebuild)
	if needCompile {
		vm.mu.Lock()
		kvHits = 0
		kvMisses = 0
		l1Page = nil
		l2Pages = l2Pages[:0]

		if entity == "user:self" && (modality == ModalityReal || modality == ModalityHypothetical) {
			pid := "l1_core::user:self"
			p, ok := vm.kvPages[pid]
			if ok && !p.Dirty && p.BaseModelVersion == vm.baseModelVersion {
				cp := *p
				l1Page = &cp
				kvHits++
			} else {
				list := make([]*CognitiveEntry, 0, len(vm.l1Entries))
				for _, e := range vm.l1Entries {
					list = append(list, e)
				}
				compiled := vm.compilePageLocked(pid, TierL1Core, list, "[L1 CORE RESIDENT PROFILE — HARD CONSTRAINTS & PREFERENCES]")
				cp := *compiled
				l1Page = &cp
				kvMisses++
			}
		}

		if modality != ModalityFictional {
			for _, tag := range tags {
				pid := l2PageID(entity, tag)
				p, ok := vm.kvPages[pid]
				if ok && !p.Dirty && p.BaseModelVersion == vm.baseModelVersion {
					if p.RenderedText != "" {
						l2Pages = append(l2Pages, *p)
					}
					kvHits++
					continue
				}
				matched := make([]*CognitiveEntry, 0, 8)
				for _, e := range vm.l2Entries {
					if e.Scope.EntityID != entity {
						continue
					}
					for _, et := range e.ImpactTags {
						if et == tag {
							matched = append(matched, e)
							break
						}
					}
				}
				if len(matched) == 0 {
					continue
				}
				compiled := vm.compilePageLocked(pid, TierL2Paged, matched, fmt.Sprintf("[L2 COGNITIVE PAGE — entity=%s | impact=%s]", entity, tag))
				l2Pages = append(l2Pages, *compiled)
				kvMisses++
			}
			exactFacts = vm.queryFactsLocked(req.Query, entity)
		}
		vm.mu.Unlock()
	}

	rendered := renderDeduplicatedPrefix(l1Page, l2Pages, exactFacts)

	// Anti-Social-Death Exposure Context Gate: filter any entry whose EffectiveScope
	// forbids the current exposure context (e.g. public_screen or proactive_push) or expired TTL.
	expCtx := req.ExposureContext
	if expCtx == "" {
		expCtx = ExposurePrivateSolo
	}
	suppressed := 0
	if expCtx != ExposurePrivateSolo {
		vm.mu.RLock()
		nowMs := time.Now().UnixMilli()
		allowedLines := make([]string, 0)
		allActive := make(map[string]*CognitiveEntry, len(vm.l1Entries)+len(vm.l2Entries))
		for k, v := range vm.l1Entries {
			allActive[k] = v
		}
		for k, v := range vm.l2Entries {
			allActive[k] = v
		}
		for _, ln := range strings.Split(rendered, "\n") {
			if !strings.HasPrefix(ln, "- [") {
				allowedLines = append(allowedLines, ln)
				continue
			}
			blocked := false
			for _, e := range allActive {
				if strings.Contains(ln, e.Content) && !e.EffectiveScope.Allows(expCtx, "", nowMs) {
					blocked = true
					suppressed++
					break
				}
			}
			if !blocked {
				allowedLines = append(allowedLines, ln)
			}
		}
		vm.mu.RUnlock()
		rendered = strings.TrimSpace(strings.Join(allowedLines, "\n"))
	}

	elapsedUs := float64(time.Since(start).Nanoseconds()) / 1000.0

	return RecallBundle{
		Query:                    req.Query,
		DetectedEntity:           entity,
		DetectedModality:         modality,
		ExposureContext:          expCtx,
		SuppressedByPrivacyCount: suppressed,
		DetectedImpactTags:       tags,
		L1CorePage:               l1Page,
		L2PagedBlocks:            l2Pages,
		ExactFacts:               exactFacts,
		RenderedPrefix:           rendered,
		KVCacheHits:              kvHits,
		KVCacheMisses:            kvMisses,
		HotPathLatencyUs:         elapsedUs,
	}
}

func (vm *TenantVM) queryFactsLocked(query, entityID string) []ExactFact {
	qLower := strings.ToLower(query)
	out := make([]ExactFact, 0, 4)
	for _, f := range vm.exactFacts {
		if f.Retracted || f.EntityID != entityID {
			continue
		}
		hit := strings.Contains(qLower, strings.ToLower(f.Key)) ||
			strings.Contains(qLower, strings.ToLower(f.Value)) ||
			strings.Contains(qLower, strings.ToLower(f.Category))
		if !hit {
			switch f.Category {
			case "ip_address":
				hit = strings.Contains(qLower, "ip") || strings.Contains(qLower, "服务器") || strings.Contains(qLower, "server")
			case "license_plate":
				hit = strings.Contains(qLower, "车牌") || strings.Contains(qLower, "plate")
			case "date":
				hit = strings.Contains(qLower, "日期") || strings.Contains(qLower, "date")
			}
		}
		if hit {
			out = append(out, *f)
		}
	}
	return out
}

func renderDeduplicatedPrefix(l1 *CompiledKVPage, l2 []CompiledKVPage, facts []ExactFact) string {
	sections := make([]string, 0, 1+len(l2)+1)
	seen := make(map[string]struct{}, 16)

	appendDedup := func(block string) {
		if block == "" {
			return
		}
		lines := strings.Split(strings.TrimSpace(block), "\n")
		if len(lines) < 2 {
			return
		}
		kept := make([]string, 0, len(lines))
		kept = append(kept, lines[0])
		for _, ln := range lines[1:] {
			if _, exists := seen[ln]; !exists {
				seen[ln] = struct{}{}
				kept = append(kept, ln)
			}
		}
		if len(kept) > 1 {
			sections = append(sections, strings.Join(kept, "\n"))
		}
	}

	if l1 != nil {
		appendDedup(l1.RenderedText)
	}
	for i := range l2 {
		appendDedup(l2[i].RenderedText)
	}
	if len(facts) > 0 {
		var sb strings.Builder
		sb.WriteString("[EXACT SYMBOLIC FACTS]")
		for _, f := range facts {
			sb.WriteString(fmt.Sprintf("\n- (%s | %s) %s: %s", f.EntityID, f.Category, f.Key, f.Value))
		}
		sections = append(sections, sb.String())
	}
	return strings.Join(sections, "\n\n")
}

// ProposeUnlearning scans all readable layers for direct and indirect ripple candidates.
func (vm *TenantVM) ProposeUnlearning(topic string, relatedTerms []string) []UnlearningCandidate {
	vm.mu.RLock()
	defer vm.mu.RUnlock()

	topicL := strings.ToLower(strings.TrimSpace(topic))
	ripples := make([]string, 0, len(relatedTerms))
	for _, rt := range relatedTerms {
		if s := strings.ToLower(strings.TrimSpace(rt)); s != "" {
			ripples = append(ripples, s)
		}
	}

	cands := make([]UnlearningCandidate, 0, 16)
	directEvents := make(map[string]struct{})

	for _, ev := range vm.ledger.ActiveEvents() {
		pt, ok := vm.ledger.Decrypt(ev.EventID)
		if !ok {
			continue
		}
		ptL := strings.ToLower(pt)
		if strings.Contains(ptL, topicL) {
			directEvents[ev.EventID] = struct{}{}
			cands = append(cands, UnlearningCandidate{
				ItemType: "ledger_event", ItemID: ev.EventID, Snippet: pt, Relation: "direct_match", Confidence: 1.0,
			})
		} else {
			for _, rt := range ripples {
				if strings.Contains(ptL, rt) {
					cands = append(cands, UnlearningCandidate{
						ItemType: "ledger_event", ItemID: ev.EventID, Snippet: pt, Relation: "indirect_ripple", Confidence: 0.80,
					})
					break
				}
			}
		}
	}

	scanEntries := func(m map[string]*CognitiveEntry) {
		for _, e := range m {
			tL := strings.ToLower(e.Content)
			isDirect := strings.Contains(tL, topicL)
			if !isDirect {
				for _, sid := range e.SourceEventIDs {
					if _, hit := directEvents[sid]; hit {
						isDirect = true
						break
					}
				}
			}
			if isDirect {
				cands = append(cands, UnlearningCandidate{
					ItemType: "cognitive_entry", ItemID: e.EntryID, Snippet: e.Content, Relation: "direct_match", Confidence: 1.0,
				})
				continue
			}
			for _, rt := range ripples {
				if strings.Contains(tL, rt) {
					cands = append(cands, UnlearningCandidate{
						ItemType: "cognitive_entry", ItemID: e.EntryID, Snippet: e.Content, Relation: "indirect_ripple", Confidence: 0.85,
					})
					break
				}
			}
		}
	}
	scanEntries(vm.l1Entries)
	scanEntries(vm.l2Entries)
	scanEntries(vm.tentative)

	return cands
}

// ExecuteUnlearning performs AES-256-GCM Crypto-Shredding, pruning, and atomic KV rebuild.
func (vm *TenantVM) ExecuteUnlearning(topic string, approved []UnlearningCandidate) UnlearningReport {
	start := time.Now()
	vm.mu.Lock()
	defer vm.mu.Unlock()

	var shredded, removedEntries, removedFacts, recompiled []string

	for _, c := range approved {
		switch c.ItemType {
		case "ledger_event":
			if vm.ledger.CryptoShred(c.ItemID) {
				shredded = append(shredded, c.ItemID)
			}
		case "cognitive_entry":
			if _, ok := vm.l1Entries[c.ItemID]; ok {
				delete(vm.l1Entries, c.ItemID)
				vm.markPageDirtyLocked("l1_core::user:self")
				removedEntries = append(removedEntries, c.ItemID)
			}
			if e, ok := vm.l2Entries[c.ItemID]; ok {
				delete(vm.l2Entries, c.ItemID)
				for _, tag := range e.ImpactTags {
					vm.markPageDirtyLocked(l2PageID(e.Scope.EntityID, tag))
				}
				removedEntries = append(removedEntries, c.ItemID)
			}
			if _, ok := vm.tentative[c.ItemID]; ok {
				delete(vm.tentative, c.ItemID)
				removedEntries = append(removedEntries, c.ItemID)
			}
		case "exact_fact":
			if f, ok := vm.exactFacts[c.ItemID]; ok && !f.Retracted {
				f.Retracted = true
				removedFacts = append(removedFacts, c.ItemID)
			}
		}
	}

	recompiled = vm.recompileDirtyLocked()
	return UnlearningReport{
		QueryTopic:        topic,
		ShreddedEventIDs:  shredded,
		RemovedEntryIDs:   removedEntries,
		RemovedFactIDs:    removedFacts,
		RecompiledPageIDs: recompiled,
		ElapsedUs:         float64(time.Since(start).Nanoseconds()) / 1000.0,
	}
}

func (vm *TenantVM) recompileDirtyLocked() []string {
	var recompiled []string
	for pid, page := range vm.kvPages {
		if !page.Dirty {
			continue
		}
		if page.Tier == TierL1Core {
			list := make([]*CognitiveEntry, 0, len(vm.l1Entries))
			for _, e := range vm.l1Entries {
				list = append(list, e)
			}
			vm.compilePageLocked(pid, TierL1Core, list, "[L1 CORE RESIDENT PROFILE — HARD CONSTRAINTS & PREFERENCES]")
			recompiled = append(recompiled, pid)
		} else {
			parts := strings.Split(pid, "::")
			if len(parts) == 3 {
				entity, tag := parts[1], parts[2]
				matched := make([]*CognitiveEntry, 0, 8)
				for _, e := range vm.l2Entries {
					if e.Scope.EntityID != entity {
						continue
					}
					for _, et := range e.ImpactTags {
						if et == tag {
							matched = append(matched, e)
							break
						}
					}
				}
				vm.compilePageLocked(pid, TierL2Paged, matched, fmt.Sprintf("[L2 COGNITIVE PAGE — entity=%s | impact=%s]", entity, tag))
				recompiled = append(recompiled, pid)
			}
		}
	}
	return recompiled
}

func (vm *TenantVM) MigrateBaseModel(newVersion string) int {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	vm.baseModelVersion = newVersion
	for _, p := range vm.kvPages {
		p.Dirty = true
	}
	return len(vm.recompileDirtyLocked())
}

func (vm *TenantVM) Stats() TenantStats {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	activeEv, totalEv := vm.ledger.Counts()
	activeFacts := 0
	for _, f := range vm.exactFacts {
		if !f.Retracted {
			activeFacts++
		}
	}
	return TenantStats{
		TenantID:          vm.tenantID,
		BaseModelVersion:  vm.baseModelVersion,
		L1Entries:         len(vm.l1Entries),
		L1Tokens:          vm.l1TokenUsageLocked(),
		L1TokenBudget:     vm.l1TokenBudget,
		L2Entries:         len(vm.l2Entries),
		L1Evictions:       vm.evictionCount,
		TentativeCount:    len(vm.tentative),
		ExactFactsCount:   activeFacts,
		LedgerActiveCount: activeEv,
		LedgerTotalCount:  totalEv,
		KVCompilations:    vm.kvCompilations,
	}
}

// -----------------------------------------------------------------------------
// 256-Shard Lock-Striped Multi-Tenant Registry (Zero Global Contention)
// -----------------------------------------------------------------------------

const numShards = 256

type tenantShard struct {
	mu      sync.RWMutex
	tenants map[string]*TenantVM
}

// MultiTenantEngine routes tens of thousands of concurrent tenants across 256 lock-striped shards.
type MultiTenantEngine struct {
	shards           [numShards]tenantShard
	defaultBaseModel string
	defaultL1Budget  int
}

func NewMultiTenantEngine(defaultBaseModel string, defaultL1Budget int) *MultiTenantEngine {
	e := &MultiTenantEngine{
		defaultBaseModel: defaultBaseModel,
		defaultL1Budget:  defaultL1Budget,
	}
	for i := 0; i < numShards; i++ {
		e.shards[i].tenants = make(map[string]*TenantVM, 16)
	}
	return e
}

func shardIndex(tenantID string) uint32 {
	h := fnv.New32a()
	_, _ = h.Write([]byte(tenantID))
	return h.Sum32() & (numShards - 1)
}

func (e *MultiTenantEngine) GetOrCreate(tenantID string) *TenantVM {
	s := &e.shards[shardIndex(tenantID)]
	s.mu.RLock()
	vm, ok := s.tenants[tenantID]
	s.mu.RUnlock()
	if ok {
		return vm
	}

	s.mu.Lock()
	defer s.mu.Unlock()
	if vm, ok = s.tenants[tenantID]; ok {
		return vm
	}
	vm = NewTenantVM(tenantID, e.defaultBaseModel, e.defaultL1Budget)
	s.tenants[tenantID] = vm
	return vm
}

func (e *MultiTenantEngine) TenantCount() int {
	total := 0
	for i := 0; i < numShards; i++ {
		e.shards[i].mu.RLock()
		total += len(e.shards[i].tenants)
		e.shards[i].mu.RUnlock()
	}
	return total
}
