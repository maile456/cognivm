package cognivm

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"strings"
	"time"
)

// entryAllowed is shared by the page, keyword, graph and vector readers.
// A manually widened switch cannot override a high-sensitivity floor.
func entryAllowed(e *CognitiveEntry, ctx, domain string, now int64) bool {
	if e == nil || e.Status != StatusConfirmed || e.PrivacyLevel == PrivacyS4 {
		return false
	}
	if ctx == "" {
		ctx = ExposurePrivateSolo
	}
	if domain == "" {
		domain = "general"
	}
	if ctx != ExposurePrivateSolo && ctx != ExposurePublicScreen && ctx != ExposureProactivePush {
		return false
	}
	if e.PrivacyLevel >= PrivacyS2 && ctx != ExposurePrivateSolo {
		return false
	}
	return e.EffectiveScope.Allows(ctx, domain, now)
}

func (vm *TenantVM) activeEntryLocked(id string) *CognitiveEntry {
	if e := vm.l1Entries[id]; e != nil {
		return e
	}
	return vm.l2Entries[id]
}

// projectRecallLocked reconstructs every outward-facing field from the same
// allowed entry IDs. Multiline content is one record, never one ACL per line.
func (vm *TenantVM) projectRecallLocked(l1 *CompiledKVPage, l2 []CompiledKVPage, facts []ExactFact, ctx, domain, entity string, now int64) (*CompiledKVPage, []CompiledKVPage, []ExactFact, string, int, bool) {
	privateOnly := false
	denied := 0
	seen := map[string]bool{}
	var sections []string
	project := func(p *CompiledKVPage) *CompiledKVPage {
		if p == nil {
			return nil
		}
		out := *p
		out.EntryIDs = nil
		out.TokenCount = 0
		header, _, _ := strings.Cut(p.RenderedText, "\n")
		var rows, unique []string
		for _, id := range p.EntryIDs {
			e := vm.activeEntryLocked(id)
			if !entryAllowed(e, ctx, domain, now) || e.Scope.EntityID != entity {
				denied++
				continue
			}
			if e.PrivacyLevel >= PrivacyS2 || !entryAllowed(e, ExposurePublicScreen, domain, now) {
				privateOnly = true
			}
			row := fmt.Sprintf("- [entity=%s | modality=%s | impacts=%s] %s", e.Scope.EntityID, e.Scope.Modality, strings.Join(e.ImpactTags, ","), e.Content)
			rows = append(rows, row)
			out.EntryIDs = append(out.EntryIDs, id)
			out.TokenCount += e.TokenCount
			if !seen[id] {
				seen[id] = true
				unique = append(unique, row)
			}
		}
		if len(rows) == 0 {
			return nil
		}
		out.RenderedText = header + "\n" + strings.Join(rows, "\n")
		digest := sha256.Sum256([]byte(out.BaseModelVersion + "|" + out.PageID + "|" + out.RenderedText))
		out.PrefixHash = hex.EncodeToString(digest[:8])
		if len(unique) > 0 {
			sections = append(sections, header+"\n"+strings.Join(unique, "\n"))
		}
		return &out
	}
	core := project(l1)
	var pages []CompiledKVPage
	for i := range l2 {
		if p := project(&l2[i]); p != nil {
			pages = append(pages, *p)
		}
	}
	var kept []ExactFact
	var lines []string
	for _, f := range facts {
		live := vm.exactFacts[f.FactID]
		// Standalone exact identifiers are private by default. Derived facts also
		// require the original entry to be live and in scope.
		if ctx != ExposurePrivateSolo || live == nil || live.Retracted || live.EntityID != entity || (live.OwnerEntryID != "" && !entryAllowed(vm.activeEntryLocked(live.OwnerEntryID), ctx, domain, now)) {
			denied++
			continue
		}
		kept = append(kept, *live)
		lines = append(lines, fmt.Sprintf("- (%s | %s) %s: %s", live.EntityID, live.Category, live.Key, live.Value))
	}
	if len(lines) > 0 {
		sections = append(sections, "[EXACT SYMBOLIC FACTS]\n"+strings.Join(lines, "\n"))
	}
	return core, pages, kept, strings.Join(sections, "\n\n"), denied, privateOnly || len(kept) > 0
}

// SnapshotForExposure returns a read-only presentation view. Administrative
// material (past revisions, raw ledger, unconfirmed items) stays private.
func (vm *TenantVM) SnapshotForExposure(ctx, domain string) TenantSnapshot {
	if ctx == "" || ctx == ExposurePrivateSolo {
		return vm.Snapshot()
	}
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	now := time.Now().UnixMilli()
	visible := func(pool map[string]*CognitiveEntry) []CognitiveEntry {
		list := []CognitiveEntry{}
		for _, e := range pool {
			if entryAllowed(e, ctx, domain, now) {
				list = append(list, CognitiveEntry{EntryID: e.EntryID, Content: e.Content, Scope: e.Scope, Status: e.Status, PrivacyLevel: e.PrivacyLevel, ImpactTags: e.ImpactTags, TokenCount: e.TokenCount})
			}
		}
		return list
	}
	s := TenantSnapshot{L1Entries: visible(vm.l1Entries), L2Entries: visible(vm.l2Entries), Tentative: []CognitiveEntry{}, ExactFacts: []ExactFact{}, Scratchpad: []ScratchpadEntry{}, Ledger: []LedgerViewItem{}, Timeline: []SupersedeRecord{}, ImmunityRules: []ImmunityRule{}}
	s.Stats = TenantStats{L1Entries: len(s.L1Entries), L2Entries: len(s.L2Entries), L1TokenBudget: vm.l1TokenBudget, BaseModelVersion: vm.baseModelVersion}
	for _, e := range s.L1Entries {
		s.Stats.L1Tokens += e.TokenCount
	}
	return s
}

func (vm *TenantVM) discardDerivedLocked(e *CognitiveEntry) {
	delete(vm.embeddings, e.EntryID)
	for id, f := range vm.exactFacts {
		if f.OwnerEntryID == e.EntryID {
			delete(vm.exactFacts, id)
		}
	}
	vm.metaSchemas = nil
	history := vm.supersededHistory[:0]
	for _, rev := range vm.supersededHistory {
		if rev.OldEntry.EntryID != e.EntryID && rev.NewEntryID != e.EntryID {
			history = append(history, rev)
		}
	}
	vm.supersededHistory = history
}

// Expand only explicitly represented source links. Textual similarity is
// never sufficient to include an unrelated entry in a deletion.
func (vm *TenantVM) expandUnlearningLocked(seed []UnlearningCandidate) []UnlearningCandidate {
	var out []UnlearningCandidate
	seen := map[string]bool{}
	add := func(kind, id string) {
		if id != "" && !seen[kind+":"+id] {
			seen[kind+":"+id] = true
			out = append(out, UnlearningCandidate{ItemType: kind, ItemID: id})
		}
	}
	for _, c := range seed {
		add(c.ItemType, c.ItemID)
	}
	for i := 0; i < len(out); i++ {
		c := out[i]
		switch c.ItemType {
		case "cognitive_entry":
			e := vm.activeEntryLocked(c.ItemID)
			if e == nil {
				e = vm.tentative[c.ItemID]
			}
			if e != nil {
				for _, sid := range e.SourceEventIDs {
					add("ledger_event", sid)
				}
			}
		case "ledger_event":
			for _, pool := range []map[string]*CognitiveEntry{vm.l1Entries, vm.l2Entries, vm.tentative} {
				for id, e := range pool {
					for _, sid := range e.SourceEventIDs {
						if sid == c.ItemID {
							add("cognitive_entry", id)
						}
					}
				}
			}
			for id, f := range vm.exactFacts {
				if f.SourceEventID == c.ItemID {
					add("exact_fact", id)
				}
			}
		case "exact_fact":
			if f := vm.exactFacts[c.ItemID]; f != nil && f.OwnerEntryID == "" {
				add("ledger_event", f.SourceEventID)
			}
		}
	}
	return out
}
