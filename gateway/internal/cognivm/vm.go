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
	"sync/atomic"
	"time"
)

type recallViewKey struct {
	query    [sha256.Size]byte
	domain   string
	entity   string
	modality Modality
	mask     uint64
	expCtx   string
}

type cachedRecallView struct {
	privateOnly    bool
	l1Page         *CompiledKVPage
	l2Pages        []CompiledKVPage
	renderedPrefix string
	suppressed     int
	kvHits         int
}

type recallViewCache struct {
	version     uint64
	hasFacts    bool
	minExpiryMs int64
	views       map[recallViewKey]cachedRecallView
}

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

	ledger            *ColdLedger
	piiVault          *PIIVault
	l1Entries         map[string]*CognitiveEntry
	l2Entries         map[string]*CognitiveEntry
	tentative         map[string]*CognitiveEntry
	exactFacts        map[string]*ExactFact
	scratchpad        map[string][]*ScratchpadEntry
	kvPages           map[string]*CompiledKVPage
	supersededHistory []SupersedeRecord
	immunityRules     map[string]*ImmunityRule
	capabilities      map[string]*CapabilityToken
	canaries          map[string]*CanaryRecord
	embeddings        map[string][]float64
	prior             *PriorModel
	metaSchemas       []MetaSchema
	lastRecalledIDs   []string
	assertions        map[string]*MemoryAssertion

	evictionCount  int
	kvCompilations int
	cacheVersion   uint64
	viewCache      atomic.Pointer[recallViewCache]
	local7b        *Local7BConfig
	wal            *WALStore
}

func (vm *TenantVM) invalidateViewCacheLocked() {
	vm.cacheVersion++
	vm.viewCache.Store(nil)
}

func (vm *TenantVM) computeCacheMetaLocked() (hasFacts bool, minExpiryMs int64) {
	if len(vm.immunityRules) > 0 {
		hasFacts = true
	}
	for _, f := range vm.exactFacts {
		if !f.Retracted {
			hasFacts = true
			break
		}
	}
	for _, e := range vm.l1Entries {
		if exp := e.EffectiveScope.ExpiresAtMs; exp > 0 && (minExpiryMs == 0 || exp < minExpiryMs) {
			minExpiryMs = exp
		}
	}
	for _, e := range vm.l2Entries {
		if exp := e.EffectiveScope.ExpiresAtMs; exp > 0 && (minExpiryMs == 0 || exp < minExpiryMs) {
			minExpiryMs = exp
		}
	}
	return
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
	return vm.ingest(req, nil)
}

func (vm *TenantVM) ingest(req IngestRequest, saved *savedIngest) IngestResponse {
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

	// Classify before *any* store, including the cold log and scratchpad.
	assessment := DetectSemanticPrivacy(req.Content, vm.local7b)
	if saved != nil && saved.Level > assessment.Level {
		assessment.Level = saved.Level
	}
	if assessment.Level == PrivacyS4 {
		return IngestResponse{RoutedTo: "blocked_s4_privacy", Privacy: &assessment}
	}
	if req.EffectiveScope != nil && assessment.Level < PrivacyS2 {
		policy := *req.EffectiveScope
		if policy.TTLHours > 0 && policy.TTLHours <= 24*365*100 {
			policy.ExpiresAtMs = time.Now().UnixMilli() + int64(policy.TTLHours)*3600000
		}
		assessment.RecommendedPolicy = policy
	}
	if saved != nil && saved.Policy != nil && saved.Level == assessment.Level {
		assessment.RecommendedPolicy = *saved.Policy
		if exp := saved.Policy.ExpiresAtMs; exp > 0 && time.Now().UnixMilli() >= exp {
			return IngestResponse{RoutedTo: "expired", Privacy: &assessment}
		}
	}
	if assessment.Level == PrivacyS3 && (saved == nil || saved.Level != PrivacyS3 || !saved.Approved) {
		// No ledger events, extracts, learned priors or WAL records before consent.
		if req.TrustTier == TrustUntrustedWeb || req.TrustTier == TrustEphemeralTask {
			return IngestResponse{RoutedTo: "skipped_private_transient", Privacy: &assessment}
		}
		now := time.Now().UnixMilli()
		e := &CognitiveEntry{EntryID: NewID("cog"), Content: strings.TrimSpace(req.Content), Scope: scope, ImpactMask: mask, ImpactTags: tags, Status: StatusTentative, PrivacyLevel: assessment.Level, PrivacyDomains: assessment.Domains, PrivacyRationale: assessment.Rationale, EffectiveScope: assessment.RecommendedPolicy, Priority: req.Priority, TokenCount: EstimateTokens(req.Content), CreatedAtMs: now, LastAccessedMs: now}
		vm.tentative[e.EntryID] = e
		return IngestResponse{RoutedTo: "explicit_opt_in_s3", CognitiveEntryID: e.EntryID, Privacy: &assessment}
	}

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

	// 4. Trusted Path
	status := StatusTentative
	if req.HardConstraint || req.ImmediateConfirm || assessment.Level == PrivacyS2 {
		status = StatusConfirmed
	}
	ev, err := vm.ledger.Append(req.SessionID, req.TrustTier, scope, status, mask, req.Content)
	if err != nil {
		return IngestResponse{RoutedTo: "ledger_error"}
	}

	// Auto-extract lossless exact symbolic facts
	factsCount := 0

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
		SynapticWeight:     1.0,
		Priority:           req.Priority,
		TokenCount:         EstimateTokens(req.Content),
		LastAccessedMs:     now,
		CreatedAtMs:        now,
	}

	if saved != nil && saved.EntryID != "" {
		entry.EntryID = saved.EntryID
	}
	routed := "tentative_hypothesis"
	if status == StatusConfirmed {
		factsCount = vm.autoExtractFactsLocked(req.Content, req.EntityID, ev.EventID, entry.EntryID)
		vm.supersedeConflictingLocked(entry.EntryID, req.Content, req.EntityID)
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
	vm.updatePriorLocked(req.Content)
	vm.metaSchemas = nil
	vm.invalidateViewCacheLocked()
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "ingest", savedIngest{IngestRequest: req, Policy: &entry.EffectiveScope, Level: entry.PrivacyLevel, Approved: status == StatusConfirmed, EntryID: entry.EntryID})
	}

	return IngestResponse{
		RoutedTo:         routed,
		EventID:          ev.EventID,
		CognitiveEntryID: entry.EntryID,
		ExactFactsCount:  factsCount,
		Privacy:          &assessment,
	}
}

// runeBigrams builds a normalized set of character 2-grams (stripping spaces & punctuation)
// for generic, domain-agnostic topical overlap detection (zero hardcoded domain slots).
func runeBigrams(s string) map[string]struct{} {
	low := strings.ToLower(s)
	// Strip common day prefixes like "day1:" so timestamps don't pollute overlap
	if idx := strings.IndexByte(low, ':'); idx > 0 && idx <= 6 && strings.HasPrefix(low, "day") {
		low = low[idx+1:]
	}
	runes := make([]rune, 0, len(low))
	for _, r := range low {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r >= 0x4e00 {
			runes = append(runes, r)
		}
	}
	out := make(map[string]struct{}, len(runes))
	for i := 0; i+1 < len(runes); i++ {
		out[string(runes[i:i+2])] = struct{}{}
	}
	return out
}

func bigramOverlapCount(a, b map[string]struct{}) int {
	if len(a) == 0 || len(b) == 0 {
		return 0
	}
	if len(a) > len(b) {
		a, b = b, a
	}
	hits := 0
	for g := range a {
		if _, ok := b[g]; ok {
			hits++
		}
	}
	return hits
}

func (vm *TenantVM) supersedeConflictingLocked(newEntryID, newContent, entityID string) int {
	low := strings.ToLower(newContent)
	updateMarkers := []string{
		"改为", "换成", "迁移到", "弃用", "不再", "改口", "搬到", "定居",
		"刚换了", "全面转向", "改喝", "现在开始", "升级",
		"moved to", "switched to", "migrated to", "no longer", "replaced", "now use",
	}
	isUpdate := false
	for _, m := range updateMarkers {
		if strings.Contains(low, m) {
			isUpdate = true
			break
		}
	}
	if !isUpdate {
		return 0
	}

	newBigrams := runeBigrams(newContent)
	isSuperseding := func(oldContent string) bool {
		oldBigrams := runeBigrams(oldContent)
		shared := bigramOverlapCount(newBigrams, oldBigrams)
		minLen := len(newBigrams)
		if len(oldBigrams) < minLen {
			minLen = len(oldBigrams)
		}
		if minLen == 0 {
			return false
		}
		// Generic domain-agnostic topical overlap: >= 4 shared 2-grams or >= 22% overlap
		return shared >= 4 || float64(shared)/float64(minLen) >= 0.22
	}

	now := time.Now().UnixMilli()
	removed := 0
	for id, e := range vm.l1Entries {
		if e.Scope.EntityID == entityID && isSuperseding(e.Content) {
			vm.supersededHistory = append(vm.supersededHistory, SupersedeRecord{
				RecordID:    NewID("sup"),
				TimestampMs: now,
				EntityID:    entityID,
				OldEntry:    *e,
				OldTier:     TierL1Core,
				NewEntryID:  newEntryID,
				NewContent:  strings.TrimSpace(newContent),
				Reason:      "写时冲突覆盖 (L1)",
			})
			delete(vm.l1Entries, id)
			vm.markPageDirtyLocked("l1_core::user:self")
			removed++
		}
	}
	for id, e := range vm.l2Entries {
		if e.Scope.EntityID == entityID && isSuperseding(e.Content) {
			vm.supersededHistory = append(vm.supersededHistory, SupersedeRecord{
				RecordID:    NewID("sup"),
				TimestampMs: now,
				EntityID:    entityID,
				OldEntry:    *e,
				OldTier:     TierL2Paged,
				NewEntryID:  newEntryID,
				NewContent:  strings.TrimSpace(newContent),
				Reason:      "写时冲突覆盖 (L2)",
			})
			delete(vm.l2Entries, id)
			for _, tag := range e.ImpactTags {
				vm.markPageDirtyLocked(l2PageID(e.Scope.EntityID, tag))
			}
			removed++
		}
	}
	if len(vm.supersededHistory) > 100 {
		vm.supersededHistory = vm.supersededHistory[len(vm.supersededHistory)-100:]
	}
	return removed
}

func (vm *TenantVM) autoExtractFactsLocked(text, entityID, eventID, ownerID string) int {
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
			OwnerEntryID:  ownerID,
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

// Custom Business Confidential Watchlist (unformatted trade secrets / codenames / clients)
func (vm *TenantVM) AddWatchlistTerm(term string) bool {
	if vm.piiVault == nil {
		return false
	}
	ok := vm.piiVault.AddWatchlistTerm(term)
	if ok && vm.wal != nil {
		vm.wal.Append(vm.tenantID, "add_watchlist", map[string]string{"term": term})
	}
	return ok
}

func (vm *TenantVM) RemoveWatchlistTerm(term string) bool {
	if vm.piiVault == nil {
		return false
	}
	ok := vm.piiVault.RemoveWatchlistTerm(term)
	if ok && vm.wal != nil {
		vm.wal.Append(vm.tenantID, "remove_watchlist", map[string]string{"term": term})
	}
	return ok
}

func (vm *TenantVM) ListWatchlistTerms() []string {
	if vm.piiVault == nil {
		return nil
	}
	return vm.piiVault.ListWatchlistTerms()
}

func (vm *TenantVM) recordExactFactLocked(key, value, entityID, category, factID string) ExactFact {
	if DetectSemanticPrivacy(key+": "+value, vm.local7b).Level == PrivacyS4 {
		return ExactFact{}
	}
	if entityID == "" {
		entityID = "user:self"
	}
	if category == "" {
		category = "general"
	}
	if factID == "" {
		factID = NewID("fact")
	}
	scope := ScopeHeader{EntityID: entityID, Modality: ModalityReal, Domain: category}
	ev, _ := vm.ledger.Append("default", TrustUserDirect, scope, StatusConfirmed, ImpactGeneral, key+": "+value)
	f := &ExactFact{
		FactID:        factID,
		Key:           key,
		Value:         value,
		EntityID:      entityID,
		Category:      category,
		SourceEventID: ev.EventID,
		UpdatedAtMs:   time.Now().UnixMilli(),
	}
	vm.exactFacts[f.FactID] = f
	vm.invalidateViewCacheLocked()
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "record_fact", map[string]string{
			"fact_id": f.FactID, "key": key, "value": value, "entity_id": entityID, "category": category,
		})
	}
	return *f
}

func (vm *TenantVM) RecordExactFact(key, value, entityID, category string) ExactFact {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	return vm.recordExactFactLocked(key, value, entityID, category, "")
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

// Recall executes the Hot-Path virtual memory lookup with a Lock-Free RCU fast-path!
func (vm *TenantVM) Recall(req RecallRequest) RecallBundle {
	start := time.Now()

	expCtx := req.ExposureContext
	if expCtx == "" {
		expCtx = ExposurePrivateSolo
	}
	entity, modality := AnalyzeQueryScope(req.Query)
	if req.EntityOverride != "" {
		entity = req.EntityOverride
	}
	if req.ModalityOverride != "" {
		modality = req.ModalityOverride
	}
	queryMask, tags := ExtractImpacts(req.Query)

	// Bind a cached result to the entire query without retaining its plaintext.
	key := recallViewKey{entity: entity, modality: modality, mask: queryMask, expCtx: expCtx, domain: req.Domain, query: sha256.Sum256([]byte(req.Query))}
	if vc := vm.viewCache.Load(); vc != nil && !vc.hasFacts {
		if vc.minExpiryMs == 0 || time.Now().UnixMilli() < vc.minExpiryMs {
			if view, ok := vc.views[key]; ok {
				return RecallBundle{
					privateOnly:              view.privateOnly,
					Query:                    req.Query,
					DetectedEntity:           entity,
					DetectedModality:         modality,
					ExposureContext:          expCtx,
					SuppressedByPrivacyCount: view.suppressed,
					DetectedImpactTags:       tags,
					L1CorePage:               view.l1Page,
					L2PagedBlocks:            view.l2Pages,
					RenderedPrefix:           view.renderedPrefix,
					KVCacheHits:              view.kvHits,
					KVCacheMisses:            0,
					HotPathLatencyUs:         float64(time.Since(start).Nanoseconds()) / 1000.0,
				}
			}
		}
	}

	// Fast-Path Read Lock: check if all needed KV pages are already clean & cached.
	vm.mu.RLock()
	snapVer := vm.cacheVersion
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

	// Structured EntryID-based Exposure & TTL Gate:
	// Enforces BOTH TTL expiration (even in private_solo!) and Anti-Social-Death Exposure Policy
	// without substring collisions or leaking empty L2 page headers.
	vm.mu.RLock()
	// Generic 2-gram fallback for long-tail L2 entries outside the fixed 8-bit impact ontology
	if modality != ModalityFictional && len(vm.l2Entries) > 0 {
		qBigrams := runeBigrams(req.Query)
		type scoredEntry struct {
			entry *CognitiveEntry
			score int
		}
		var extras []scoredEntry
		for _, e := range vm.l2Entries {
			if e.Scope.EntityID != entity {
				continue
			}
			if (e.ImpactMask & queryMask) != 0 {
				continue
			}
			ov := bigramOverlapCount(qBigrams, runeBigrams(e.Content))
			if ov >= 2 {
				extras = append(extras, scoredEntry{entry: e, score: ov})
			}
		}
		if len(extras) > 0 {
			sort.Slice(extras, func(i, j int) bool { return extras[i].score > extras[j].score })
			if len(extras) > 2 {
				extras = extras[:2]
			}
			ids := make([]string, 0, len(extras))
			for _, ex := range extras {
				ids = append(ids, ex.entry.EntryID)
			}
			l2Pages = append(l2Pages, CompiledKVPage{
				PageID:       "l2_fallback::" + entity,
				Tier:         TierL2Paged,
				RenderedText: "[L2 SEMANTIC FALLBACK]",
				EntryIDs:     ids,
			})
		}
	}
	// Only project from live entry IDs, never precompiled text or text line numbers.
	var rendered string
	var suppressed int
	hasImm := len(vm.immunityRules) > 0
	vm.mu.RUnlock()

	// Tier-2 Zero-Dependency BM25 Hybrid Fallback when Aho-Corasick + 2-gram matched zero L2 pages
	if len(l2Pages) == 0 && modality != ModalityFictional {
		bmHits := vm.BM25Search(req.Query, entity, expCtx, 2)
		bmL2 := make([]BM25Result, 0, 2)
		for _, h := range bmHits {
			if h.Tier == string(TierL2Paged) && h.Score >= 1.2 {
				bmL2 = append(bmL2, h)
			}
		}
		if len(bmL2) > 0 {
			p := CompiledKVPage{PageID: "l2_bm25::" + entity, Tier: TierL2Paged, RenderedText: "[L2 BM25 HYBRID FALLBACK]"}
			for _, h := range bmL2 {
				p.EntryIDs = append(p.EntryIDs, h.EntryID)
			}
			l2Pages = append(l2Pages, p)
		}
	}
	vm.mu.RLock()
	var privateOnly bool
	l1Page, l2Pages, exactFacts, rendered, suppressed, privateOnly = vm.projectRecallLocked(l1Page, l2Pages, exactFacts, expCtx, req.Domain, entity, time.Now().UnixMilli())
	vm.mu.RUnlock()

	// Zero-Shot Cross-Domain Meta-Schema Transfer when querying a brand-new unseen domain!
	isUnseenDomain := len(l2Pages) == 0 || (len(tags) == 1 && tags[0] == "general")
	if isUnseenDomain && entity == "user:self" && modality != ModalityFictional && expCtx == ExposurePrivateSolo && req.Domain == "" {
		if metas := vm.ZeroShotMetaTransfer(req.Query); len(metas) > 0 {
			var sb strings.Builder
			sb.WriteString("[🧬 CROSS-DOMAIN META-SCHEMA — ZERO-SHOT TRANSFER]")
			for _, m := range metas {
				sb.WriteString(fmt.Sprintf("\n- [%s | 置信度 %.0f%% | 跨域: %s] %s", m.Title, m.Confidence*100, strings.Join(m.DistinctDomains, ","), m.Description))
			}
			if rendered != "" {
				rendered += "\n\n" + sb.String()
			} else {
				rendered = sb.String()
			}
		}
	}

	// Mistake Immunity Guardrail Injection ("犯错免疫系统")
	if hasImm && modality != ModalityFictional && expCtx == ExposurePrivateSolo && req.Domain == "" {
		if immHits := vm.MatchImmunityRules(req.Query); len(immHits) > 0 {
			var sb strings.Builder
			sb.WriteString("[⚠️ MISTAKE IMMUNITY — NEVER REPEAT]")
			for _, r := range immHits {
				sb.WriteString("\n- [FORBIDDEN: ")
				sb.WriteString(r.Forbidden)
				sb.WriteString("] ")
				sb.WriteString(r.Preferred)
			}
			if rendered != "" {
				rendered += "\n\n" + sb.String()
			} else {
				rendered = sb.String()
			}
		}
	}

	// Publish pre-rendered view into Lock-Free RCU cache (Copy-On-Write) for future nanosecond reads.
	vm.mu.Lock()
	if vm.cacheVersion == snapVer {
		hasFacts, minExp := vm.computeCacheMetaLocked()
		if !hasFacts && len(req.Query) <= 1024 && DetectSemanticPrivacy(req.Query, nil).Level < PrivacyS2 {
			oldVC := vm.viewCache.Load()
			newViews := make(map[recallViewKey]cachedRecallView, 4)
			if oldVC != nil && oldVC.version == snapVer && len(oldVC.views) < 64 {
				for k, v := range oldVC.views {
					newViews[k] = v
				}
			}
			cachedHits := len(l2Pages)
			if l1Page != nil {
				cachedHits++
			}
			newViews[key] = cachedRecallView{
				privateOnly:    privateOnly,
				l1Page:         l1Page,
				l2Pages:        l2Pages,
				renderedPrefix: rendered,
				suppressed:     suppressed,
				kvHits:         cachedHits,
			}
			vm.viewCache.Store(&recallViewCache{
				version:     snapVer,
				hasFacts:    false,
				minExpiryMs: minExp,
				views:       newViews,
			})
		}
	}
	vm.mu.Unlock()

	elapsedUs := float64(time.Since(start).Nanoseconds()) / 1000.0

	return RecallBundle{
		privateOnly:              privateOnly,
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

// ProposeUnlearning scans all readable layers for direct and indirect ripple candidates.
func (vm *TenantVM) ProposeUnlearning(topic string, relatedTerms []string) []UnlearningCandidate {
	vm.mu.RLock()
	defer vm.mu.RUnlock()

	topicL := strings.ToLower(strings.TrimSpace(topic))
	if topicL == "" {
		return nil
	}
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

	// Scan Exact Symbolic Facts (both direct topic/event match and indirect ripples)
	for _, f := range vm.exactFacts {
		if f.Retracted {
			continue
		}
		kvL := strings.ToLower(f.Key + " " + f.Value + " " + f.EntityID)
		_, fromDirectEv := directEvents[f.SourceEventID]
		if fromDirectEv || (topicL != "" && strings.Contains(kvL, topicL)) {
			cands = append(cands, UnlearningCandidate{
				ItemType: "exact_fact", ItemID: f.FactID, Snippet: f.Key + ": " + f.Value, Relation: "direct_match", Confidence: 1.0,
			})
			continue
		}
		for _, rt := range ripples {
			if strings.Contains(kvL, rt) {
				cands = append(cands, UnlearningCandidate{
					ItemType: "exact_fact", ItemID: f.FactID, Snippet: f.Key + ": " + f.Value, Relation: "indirect_ripple", Confidence: 0.85,
				})
				break
			}
		}
	}

	return cands
}

// ExecuteUnlearning performs AES-256-GCM Crypto-Shredding, pruning, and atomic KV rebuild.
func (vm *TenantVM) ExecuteUnlearning(topic string, approved []UnlearningCandidate) UnlearningReport {
	start := time.Now()
	vm.mu.Lock()
	defer vm.mu.Unlock()

	var shredded, removedEntries, removedFacts, recompiled []string

	// Expand by recorded source IDs until no descendants remain.
	selected := approved
	approved = vm.expandUnlearningLocked(approved)
	for _, c := range approved {
		if c.ItemType == "exact_fact" {
			if f := vm.exactFacts[c.ItemID]; f != nil && !f.Retracted {
				removedFacts = append(removedFacts, c.ItemID)
				if f.OwnerEntryID == "" {
					if vm.wal != nil {
						vm.wal.Append(vm.tenantID, "forget_fact", f.FactID)
					}
				}
				delete(vm.exactFacts, c.ItemID)
			}
		}
	}
	for _, c := range approved {
		if c.ItemType == "cognitive_entry" {
			e := vm.activeEntryLocked(c.ItemID)
			if e == nil {
				e = vm.tentative[c.ItemID]
			}
			if e != nil {
				vm.discardDerivedLocked(e)
				if vm.wal != nil && len(e.SourceEventIDs) > 0 {
					vm.wal.Append(vm.tenantID, "forget_entry", e.EntryID)
				}
			}
		}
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

		}
	}

	// Purge any matching raw PII mappings from local PIIVault so forgotten identities
	// leave zero residual traces in memory.
	if vm.piiVault != nil {
		purgeTerms := make([]string, 0, 1+len(approved))
		if topic != "" {
			purgeTerms = append(purgeTerms, topic)
		}
		for _, c := range selected {
			if c.Snippet != "" {
				for _, tok := range strings.Fields(c.Snippet) {
					if strings.Contains(tok, "@") || len(tok) >= 11 {
						purgeTerms = append(purgeTerms, tok)
					}
				}
			}
		}
		vm.piiVault.PurgeMatching(purgeTerms)
	}

	recompiled = vm.recompileDirtyLocked()
	vm.metaSchemas = nil
	vm.invalidateViewCacheLocked()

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
	vm.invalidateViewCacheLocked()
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
	local7b          *Local7BConfig
	wal              *WALStore
	shield           *ShieldStats
}

func NewMultiTenantEngine(defaultBaseModel string, defaultL1Budget int) *MultiTenantEngine {
	e := &MultiTenantEngine{
		defaultBaseModel: defaultBaseModel,
		defaultL1Budget:  defaultL1Budget,
		shield:           NewShieldStats(),
	}
	for i := 0; i < numShards; i++ {
		e.shards[i].tenants = make(map[string]*TenantVM, 16)
	}
	return e
}

// Shield returns the real-time secret/privacy interception & token-savings telemetry.
func (e *MultiTenantEngine) Shield() *ShieldStats {
	return e.shield
}

// SetLocal7B attaches an optional on-device 7B LLM privacy classifier to all tenants.
func (e *MultiTenantEngine) SetLocal7B(cfg *Local7BConfig) {
	e.local7b = cfg
	for i := 0; i < numShards; i++ {
		e.shards[i].mu.RLock()
		for _, vm := range e.shards[i].tenants {
			vm.mu.Lock()
			vm.local7b = cfg
			vm.mu.Unlock()
		}
		e.shards[i].mu.RUnlock()
	}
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
	vm.local7b = e.local7b
	vm.wal = e.wal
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
