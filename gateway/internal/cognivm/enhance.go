package cognivm

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"reflect"
	"sort"
	"strings"
	"time"
)

// RecordHits increments AccessCount and updates LastAccessedMs for recalled entry IDs.
func (vm *TenantVM) RecordHits(entryIDs []string) {
	if len(entryIDs) == 0 {
		return
	}
	vm.mu.Lock()
	defer vm.mu.Unlock()
	now := time.Now().UnixMilli()
	for _, id := range entryIDs {
		if e, ok := vm.l1Entries[id]; ok {
			e.AccessCount++
			e.LastAccessedMs = now
		} else if e, ok := vm.l2Entries[id]; ok {
			e.AccessCount++
			e.LastAccessedMs = now
		}
	}
}

// RollbackTimeline performs 1-click Time-Travel Rollback on a SupersedeRecord or edit revision.
func (vm *TenantVM) RollbackTimeline(recordID string) (*SupersedeRecord, bool) {
	vm.mu.Lock()
	defer vm.mu.Unlock()

	idx := -1
	for i := range vm.supersededHistory {
		if vm.supersededHistory[i].RecordID == recordID {
			idx = i
			break
		}
	}
	if idx < 0 {
		return nil, false
	}
	rec := &vm.supersededHistory[idx]
	if rec.RolledBack {
		cp := *rec
		return &cp, true
	}

	// If a newer entry replaced the old one, remove the newer entry (unless same ID edit)
	if rec.NewEntryID != "" && rec.NewEntryID != rec.OldEntry.EntryID {
		if e, ok := vm.l1Entries[rec.NewEntryID]; ok {
			delete(vm.l1Entries, rec.NewEntryID)
			vm.markPageDirtyLocked("l1_core::user:self")
			_ = e
		}
		if e, ok := vm.l2Entries[rec.NewEntryID]; ok {
			delete(vm.l2Entries, rec.NewEntryID)
			for _, tag := range e.ImpactTags {
				vm.markPageDirtyLocked(l2PageID(e.Scope.EntityID, tag))
			}
		}
	}

	// Restore OldEntry into its original tier
	restored := rec.OldEntry
	restored.LastAccessedMs = time.Now().UnixMilli()
	delete(vm.l1Entries, restored.EntryID)
	delete(vm.l2Entries, restored.EntryID)

	if rec.OldTier == TierL1Core && restored.Scope.EntityID == "user:self" {
		vm.l1Entries[restored.EntryID] = &restored
		vm.enforceL1BudgetLocked()
		vm.markPageDirtyLocked("l1_core::user:self")
	} else {
		vm.l2Entries[restored.EntryID] = &restored
		for _, tag := range restored.ImpactTags {
			vm.markPageDirtyLocked(l2PageID(restored.Scope.EntityID, tag))
		}
	}

	rec.RolledBack = true
	vm.recompileDirtyLocked()
	vm.invalidateViewCacheLocked()
	cp := *rec
	return &cp, true
}

// --- Smart Import / Export (.cursorrules, CLAUDE.md, ChatGPT, Markdown, JSON Bundle) ---

type ImportRequest struct {
	Format   string `json:"format"` // auto | cursorrules | claude_md | chatgpt | markdown | json_bundle
	Text     string `json:"text"`
	EntityID string `json:"entity_id,omitempty"`
}

type ImportedItem struct {
	Content      string `json:"content"`
	RoutedTo     string `json:"routed_to"`
	PrivacyLevel string `json:"privacy_level"`
	EntryID      string `json:"entry_id,omitempty"`
}

type ImportReport struct {
	Format     string         `json:"format"`
	Imported   int            `json:"imported"`
	BlockedS4  int            `json:"blocked_s4"`
	SkippedDup int            `json:"skipped_dup"`
	FactsAdded int            `json:"facts_added"`
	Items      []ImportedItem `json:"items"`
}

type ExportBundle struct {
	Version    string           `json:"version"`
	TenantID   string           `json:"tenant_id"`
	ExportedAt string           `json:"exported_at"`
	L1Entries  []CognitiveEntry `json:"l1_entries"`
	L2Entries  []CognitiveEntry `json:"l2_entries"`
	ExactFacts []ExactFact      `json:"exact_facts"`
}

type ExportPayload struct {
	Format   string `json:"format"`
	Filename string `json:"filename"`
	Content  string `json:"content"`
	Count    int    `json:"count"`
}

func isHardRuleLine(line string) bool {
	low := strings.ToLower(line)
	markers := []string{
		"必须", "禁止", "严禁", "绝不", "永远", "务必", "红线", "过敏", "不能",
		"must ", "never ", "always ", "do not ", "don't ", "strictly", "forbidden", "allergic", "required",
	}
	for _, m := range markers {
		if strings.Contains(low, m) {
			return true
		}
	}
	return false
}

func cleanRuleLine(raw string) string {
	s := strings.TrimSpace(raw)
	if s == "" || strings.HasPrefix(s, "#") || strings.HasPrefix(s, "```") || strings.HasPrefix(s, "---") || strings.HasPrefix(s, "<!--") {
		return ""
	}
	// Strip leading markdown bullets / numbered list prefixes
	for _, pfx := range []string{"- [ ] ", "- [x] ", "- ", "* ", "• ", "+ "} {
		if strings.HasPrefix(s, pfx) {
			s = strings.TrimSpace(strings.TrimPrefix(s, pfx))
			break
		}
	}
	// Strip leading "1. " / "2) "
	if len(s) > 3 && s[0] >= '0' && s[0] <= '9' {
		for i := 1; i < len(s) && i < 4; i++ {
			if s[i] == '.' || s[i] == ')' {
				s = strings.TrimSpace(s[i+1:])
				break
			}
			if s[i] < '0' || s[i] > '9' {
				break
			}
		}
	}
	return strings.TrimSpace(s)
}

func (vm *TenantVM) hasDuplicateContent(content, entityID string) bool {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	norm := strings.ToLower(strings.TrimSpace(content))
	for _, e := range vm.l1Entries {
		if e.Scope.EntityID == entityID && strings.ToLower(strings.TrimSpace(e.Content)) == norm {
			return true
		}
	}
	for _, e := range vm.l2Entries {
		if e.Scope.EntityID == entityID && strings.ToLower(strings.TrimSpace(e.Content)) == norm {
			return true
		}
	}
	return false
}

// ImportMemories parses external rules/memories (.cursorrules, CLAUDE.md, ChatGPT, Markdown, JSON)
// and ingests them through the full SPCS v1.0 privacy gate.
func (vm *TenantVM) ImportMemories(req ImportRequest) ImportReport {
	format := strings.TrimSpace(strings.ToLower(req.Format))
	if format == "" {
		format = "auto"
	}
	entityID := strings.TrimSpace(req.EntityID)
	if entityID == "" {
		entityID = "user:self"
	}
	raw := strings.TrimSpace(req.Text)
	report := ImportReport{Format: format, Items: make([]ImportedItem, 0)}
	if raw == "" {
		return report
	}

	// ChatGPT / Claude official conversations.json export array auto-detection
	if format == "chatgpt_json" || (format == "auto" && strings.HasPrefix(raw, "[")) {
		var convs []map[string]any
		if err := json.Unmarshal([]byte(raw), &convs); err == nil && len(convs) > 0 {
			report.Format = "chatgpt_json"
			userTexts := extractExportUserMessages(convs)
			for _, ut := range userTexts {
				for _, line := range strings.Split(strings.ReplaceAll(ut, "\r\n", "\n"), "\n") {
					cleaned := cleanRuleLine(line)
					if len([]rune(cleaned)) < 6 {
						continue
					}
					if DetectSemanticPrivacy(cleaned, vm.local7b).Level == PrivacyS4 {
						report.BlockedS4++
						continue
					}
					if !looksLikePersonalStatement(cleaned) {
						continue
					}
					if vm.hasDuplicateContent(cleaned, entityID) {
						report.SkippedDup++
						continue
					}
					hard := isHardRuleLine(cleaned)
					res := vm.Ingest(IngestRequest{
						Content:          cleaned,
						EntityID:         entityID,
						HardConstraint:   hard,
						ImmediateConfirm: true,
						Priority:         1.4,
						Source:           "import:chatgpt_claude_export",
					})
					lvl := PrivacyS0
					if res.Privacy != nil {
						lvl = res.Privacy.Level
					}
					if res.RoutedTo == "blocked_s4_privacy" {
						report.BlockedS4++
					} else {
						report.Imported++
						report.FactsAdded += res.ExactFactsCount
					}
					report.Items = append(report.Items, ImportedItem{
						Content: cleaned, RoutedTo: res.RoutedTo, PrivacyLevel: lvl, EntryID: res.CognitiveEntryID,
					})
				}
			}
			return report
		}
	}

	// JSON bundle auto-detection or explicit format
	if format == "json_bundle" || (format == "auto" && strings.HasPrefix(raw, "{")) {
		var bundle ExportBundle
		if err := json.Unmarshal([]byte(raw), &bundle); err == nil && (len(bundle.L1Entries) > 0 || len(bundle.L2Entries) > 0 || len(bundle.ExactFacts) > 0) {
			report.Format = "json_bundle"
			for _, e := range bundle.L1Entries {
				ent := e.Scope.EntityID
				if ent == "" {
					ent = entityID
				}
				if vm.hasDuplicateContent(e.Content, ent) {
					report.SkippedDup++
					continue
				}
				res := vm.Ingest(IngestRequest{
					Content:          e.Content,
					EntityID:         ent,
					HardConstraint:   true,
					ImmediateConfirm: true,
					Priority:         e.Priority,
					Source:           "import:json_bundle",
				})
				if res.RoutedTo == "blocked_s4_privacy" {
					report.BlockedS4++
				} else {
					report.Imported++
					report.FactsAdded += res.ExactFactsCount
				}
				lvl := PrivacyS0
				if res.Privacy != nil {
					lvl = res.Privacy.Level
				}
				report.Items = append(report.Items, ImportedItem{
					Content: e.Content, RoutedTo: res.RoutedTo, PrivacyLevel: lvl, EntryID: res.CognitiveEntryID,
				})
			}
			for _, e := range bundle.L2Entries {
				ent := e.Scope.EntityID
				if ent == "" {
					ent = entityID
				}
				if vm.hasDuplicateContent(e.Content, ent) {
					report.SkippedDup++
					continue
				}
				res := vm.Ingest(IngestRequest{
					Content:          e.Content,
					EntityID:         ent,
					HardConstraint:   false,
					ImmediateConfirm: true,
					Priority:         e.Priority,
					Source:           "import:json_bundle",
				})
				if res.RoutedTo == "blocked_s4_privacy" {
					report.BlockedS4++
				} else {
					report.Imported++
					report.FactsAdded += res.ExactFactsCount
				}
				lvl := PrivacyS0
				if res.Privacy != nil {
					lvl = res.Privacy.Level
				}
				report.Items = append(report.Items, ImportedItem{
					Content: e.Content, RoutedTo: res.RoutedTo, PrivacyLevel: lvl, EntryID: res.CognitiveEntryID,
				})
			}
			for _, f := range bundle.ExactFacts {
				vm.RecordExactFact(f.Key, f.Value, f.EntityID, f.Category)
				report.FactsAdded++
			}
			return report
		}
	}

	// Line-based parsing for .cursorrules, CLAUDE.md, ChatGPT memory, Markdown, or free text
	lines := strings.Split(strings.ReplaceAll(raw, "\r\n", "\n"), "\n")
	inCodeBlock := false
	for _, line := range lines {
		trimmed := strings.TrimSpace(line)
		if strings.HasPrefix(trimmed, "```") {
			inCodeBlock = !inCodeBlock
			continue
		}
		if inCodeBlock {
			continue
		}
		cleaned := cleanRuleLine(trimmed)
		if len([]rune(cleaned)) < 4 {
			continue
		}
		if vm.hasDuplicateContent(cleaned, entityID) {
			report.SkippedDup++
			continue
		}
		hard := isHardRuleLine(cleaned)
		prio := 1.2
		if hard {
			prio = 2.0
		}
		res := vm.Ingest(IngestRequest{
			Content:          cleaned,
			EntityID:         entityID,
			HardConstraint:   hard,
			ImmediateConfirm: true,
			Priority:         prio,
			Source:           "import:" + format,
		})
		lvl := PrivacyS0
		if res.Privacy != nil {
			lvl = res.Privacy.Level
		}
		if res.RoutedTo == "blocked_s4_privacy" {
			report.BlockedS4++
		} else {
			report.Imported++
			report.FactsAdded += res.ExactFactsCount
		}
		report.Items = append(report.Items, ImportedItem{
			Content:      cleaned,
			RoutedTo:     res.RoutedTo,
			PrivacyLevel: lvl,
			EntryID:      res.CognitiveEntryID,
		})
	}
	return report
}

func extractExportUserMessages(convs []map[string]any) []string {
	out := make([]string, 0, 32)
	for _, conv := range convs {
		// 1. Official ChatGPT conversations.json format: conv["mapping"][nodeID]["message"]
		if mapping, ok := conv["mapping"].(map[string]any); ok {
			for _, nodeRaw := range mapping {
				node, ok := nodeRaw.(map[string]any)
				if !ok {
					continue
				}
				msg, ok := node["message"].(map[string]any)
				if !ok || msg == nil {
					continue
				}
				author, _ := msg["author"].(map[string]any)
				role, _ := author["role"].(string)
				if role != "user" {
					continue
				}
				content, _ := msg["content"].(map[string]any)
				if parts, ok := content["parts"].([]any); ok {
					for _, p := range parts {
						if s, ok := p.(string); ok && strings.TrimSpace(s) != "" {
							out = append(out, s)
						}
					}
				}
			}
		}
		// 2. Official Claude export format: conv["chat_messages"][i] where sender == "human"
		if msgs, ok := conv["chat_messages"].([]any); ok {
			for _, mRaw := range msgs {
				m, ok := mRaw.(map[string]any)
				if !ok {
					continue
				}
				sender, _ := m["sender"].(string)
				if sender == "human" || sender == "user" {
					if t, ok := m["text"].(string); ok && strings.TrimSpace(t) != "" {
						out = append(out, t)
					}
				}
			}
		}
	}
	return out
}

// ExportMemories exports active memories as .cursorrules, CLAUDE.md, system_prompt, or json_bundle.
func (vm *TenantVM) ExportMemories(format, exposureCtx string) ExportPayload {
	format = strings.TrimSpace(strings.ToLower(format))
	if format == "" {
		format = "cursorrules"
	}
	if exposureCtx == "" {
		exposureCtx = ExposurePrivateSolo
	}

	snap := vm.Snapshot()
	nowMs := time.Now().UnixMilli()
	allowed := func(e CognitiveEntry) bool {
		if e.PrivacyLevel == PrivacyS4 {
			return false
		}
		if e.EffectiveScope.ExpiresAtMs > 0 && nowMs > e.EffectiveScope.ExpiresAtMs {
			return false
		}
		if exposureCtx == ExposurePublicScreen && len(e.EffectiveScope.AllowContexts) > 0 {
			okPub := false
			for _, c := range e.EffectiveScope.AllowContexts {
				if c == ExposurePublicScreen {
					okPub = true
					break
				}
			}
			if !okPub {
				return false
			}
		}
		return true
	}

	l1 := make([]CognitiveEntry, 0, len(snap.L1Entries))
	for _, e := range snap.L1Entries {
		if allowed(e) {
			l1 = append(l1, e)
		}
	}
	l2 := make([]CognitiveEntry, 0, len(snap.L2Entries))
	for _, e := range snap.L2Entries {
		if allowed(e) {
			l2 = append(l2, e)
		}
	}

	if format == "json_bundle" || format == "json" {
		bundle := ExportBundle{
			Version:    "cognivm-v1.5",
			TenantID:   snap.Stats.TenantID,
			ExportedAt: time.Now().UTC().Format(time.RFC3339),
			L1Entries:  l1,
			L2Entries:  l2,
			ExactFacts: snap.ExactFacts,
		}
		b, _ := json.MarshalIndent(bundle, "", "  ")
		return ExportPayload{
			Format:   "json_bundle",
			Filename: fmt.Sprintf("cognivm-%s-backup.json", snap.Stats.TenantID),
			Content:  string(b),
			Count:    len(l1) + len(l2) + len(snap.ExactFacts),
		}
	}

	var sb strings.Builder
	switch format {
	case "claude_md":
		sb.WriteString("# CLAUDE.md — Exported from CogniVM\n\n")
		sb.WriteString("## Hard Constraints & Non-Negotiable Rules (L1)\n")
		for _, e := range l1 {
			sb.WriteString("- " + e.Content + "\n")
		}
		sb.WriteString("\n## Context & Preferences (L2)\n")
		for _, e := range l2 {
			sb.WriteString(fmt.Sprintf("- [%s] %s\n", e.Scope.EntityID, e.Content))
		}
		if len(snap.ExactFacts) > 0 {
			sb.WriteString("\n## Exact Reference Facts\n")
			for _, f := range snap.ExactFacts {
				sb.WriteString(fmt.Sprintf("- `%s`: `%s`\n", f.Key, f.Value))
			}
		}
		return ExportPayload{Format: "claude_md", Filename: "CLAUDE.md", Content: sb.String(), Count: len(l1) + len(l2) + len(snap.ExactFacts)}

	case "system_prompt":
		sb.WriteString("You are assisting a user with the following verified local memory profile:\n\n")
		if len(l1) > 0 {
			sb.WriteString("[HARD CONSTRAINTS — ALWAYS RESPECT]\n")
			for _, e := range l1 {
				sb.WriteString("- " + e.Content + "\n")
			}
			sb.WriteString("\n")
		}
		if len(l2) > 0 {
			sb.WriteString("[PREFERENCES & CONTEXT]\n")
			for _, e := range l2 {
				sb.WriteString(fmt.Sprintf("- (%s) %s\n", e.Scope.EntityID, e.Content))
			}
			sb.WriteString("\n")
		}
		if len(snap.ExactFacts) > 0 {
			sb.WriteString("[EXACT FACTS]\n")
			for _, f := range snap.ExactFacts {
				sb.WriteString(fmt.Sprintf("- %s = %s\n", f.Key, f.Value))
			}
		}
		return ExportPayload{Format: "system_prompt", Filename: "system-prompt.txt", Content: sb.String(), Count: len(l1) + len(l2) + len(snap.ExactFacts)}

	default: // cursorrules
		sb.WriteString("# .cursorrules — Synced from CogniVM Local Memory\n\n")
		sb.WriteString("## Always-On Rules (L1 Core)\n")
		for _, e := range l1 {
			sb.WriteString("- " + e.Content + "\n")
		}
		sb.WriteString("\n## Working Style & Domain Preferences (L2)\n")
		for _, e := range l2 {
			tags := strings.Join(e.ImpactTags, ", ")
			sb.WriteString(fmt.Sprintf("- (%s) %s\n", tags, e.Content))
		}
		if len(snap.ExactFacts) > 0 {
			sb.WriteString("\n## Exact Constants & Environment\n")
			for _, f := range snap.ExactFacts {
				sb.WriteString(fmt.Sprintf("- %s: %s\n", f.Key, f.Value))
			}
		}
		return ExportPayload{Format: "cursorrules", Filename: ".cursorrules", Content: sb.String(), Count: len(l1) + len(l2) + len(snap.ExactFacts)}
	}
}

// --- Interactive Entity-Memory Graph ---

type GraphNode struct {
	ID         string `json:"id"`
	Label      string `json:"label"`
	FullText   string `json:"full_text,omitempty"`
	Kind       string `json:"kind"` // entity | domain | l1 | l2 | fact
	Privacy    string `json:"privacy,omitempty"`
	AccessHits int    `json:"access_hits"`
	EntryID    string `json:"entry_id,omitempty"`
}

type GraphEdge struct {
	Source string `json:"source"`
	Target string `json:"target"`
	Kind   string `json:"kind"` // has_domain | has_memory | has_fact
}

type MemoryGraph struct {
	Nodes []GraphNode `json:"nodes"`
	Edges []GraphEdge `json:"edges"`
}

func truncateLabel(s string, maxRunes int) string {
	r := []rune(strings.TrimSpace(s))
	if len(r) <= maxRunes {
		return string(r)
	}
	return string(r[:maxRunes]) + "…"
}

// BuildGraph produces a structured entity -> domain -> memory/fact graph for visualization.
func (vm *TenantVM) BuildGraph() MemoryGraph {
	snap := vm.Snapshot()
	nodes := make([]GraphNode, 0, 32)
	edges := make([]GraphEdge, 0, 48)
	seen := make(map[string]bool)

	addNode := func(n GraphNode) {
		if seen[n.ID] {
			return
		}
		seen[n.ID] = true
		nodes = append(nodes, n)
	}

	addEntry := func(e CognitiveEntry, kind string) {
		entNodeID := "ent::" + e.Scope.EntityID
		addNode(GraphNode{ID: entNodeID, Label: e.Scope.EntityID, Kind: "entity"})

		memNodeID := "mem::" + e.EntryID
		addNode(GraphNode{
			ID:         memNodeID,
			Label:      truncateLabel(e.Content, 16),
			FullText:   e.Content,
			Kind:       kind,
			Privacy:    e.PrivacyLevel,
			AccessHits: e.AccessCount,
			EntryID:    e.EntryID,
		})

		if len(e.ImpactTags) == 0 {
			edges = append(edges, GraphEdge{Source: entNodeID, Target: memNodeID, Kind: "has_memory"})
			return
		}
		// Connect via primary impact domain to keep graph crisp and readable
		tag := e.ImpactTags[0]
		domNodeID := "dom::" + e.Scope.EntityID + "::" + tag
		addNode(GraphNode{ID: domNodeID, Label: "#" + tag, Kind: "domain"})
		edgeKey := entNodeID + "->" + domNodeID
		if !seen[edgeKey] {
			seen[edgeKey] = true
			edges = append(edges, GraphEdge{Source: entNodeID, Target: domNodeID, Kind: "has_domain"})
		}
		edges = append(edges, GraphEdge{Source: domNodeID, Target: memNodeID, Kind: "has_memory"})
	}

	for _, e := range snap.L1Entries {
		addEntry(e, "l1")
	}
	for _, e := range snap.L2Entries {
		addEntry(e, "l2")
	}
	for _, f := range snap.ExactFacts {
		entNodeID := "ent::" + f.EntityID
		addNode(GraphNode{ID: entNodeID, Label: f.EntityID, Kind: "entity"})
		factNodeID := "fact::" + f.FactID
		addNode(GraphNode{
			ID:       factNodeID,
			Label:    truncateLabel(f.Key+"="+f.Value, 18),
			FullText: f.Key + ": " + f.Value,
			Kind:     "fact",
		})
		edges = append(edges, GraphEdge{Source: entNodeID, Target: factNodeID, Kind: "has_fact"})
	}

	return MemoryGraph{Nodes: nodes, Edges: edges}
}

// --- Memory Sleep Consolidation ("睡眠整理": Dedup, Hot-Promote, Cold-Flag) ---

type ConsolidationReport struct {
	MergedDuplicates int      `json:"merged_duplicates"`
	PromotedToL1     int      `json:"promoted_to_l1"`
	ColdSuggestions  int      `json:"cold_suggestions"`
	TokensSaved      int      `json:"tokens_saved"`
	Summary          []string `json:"summary"`
}

func (vm *TenantVM) Consolidate() ConsolidationReport {
	vm.mu.Lock()
	defer vm.mu.Unlock()

	rep := ConsolidationReport{Summary: make([]string, 0)}

	// 1. Deduplicate near-identical entries within L2 (and L1) using Rune 2-gram similarity >= 0.62
	dedupPool := func(pool map[string]*CognitiveEntry, tier MemoryTier) {
		list := make([]*CognitiveEntry, 0, len(pool))
		for _, e := range pool {
			list = append(list, e)
		}
		sort.Slice(list, func(i, j int) bool {
			return list[i].CreatedAtMs > list[j].CreatedAtMs // keep newer/richer entry
		})
		removed := make(map[string]bool)
		for i := 0; i < len(list); i++ {
			if removed[list[i].EntryID] {
				continue
			}
			bi := runeBigrams(list[i].Content)
			if len(bi) < 3 {
				continue
			}
			for j := i + 1; j < len(list); j++ {
				if removed[list[j].EntryID] || list[i].PrivacyLevel >= PrivacyS2 || list[j].PrivacyLevel >= PrivacyS2 || list[i].Scope != list[j].Scope || !reflect.DeepEqual(list[i].EffectiveScope, list[j].EffectiveScope) {
					continue
				}
				bj := runeBigrams(list[j].Content)
				if len(bj) < 3 {
					continue
				}
				shared := bigramOverlapCount(bi, bj)
				minLen := len(bi)
				if len(bj) < minLen {
					minLen = len(bj)
				}
				if float64(shared)/float64(minLen) >= 0.62 {
					// Merge j into i
					list[i].ReinforcementCount += list[j].ReinforcementCount
					list[i].AccessCount += list[j].AccessCount
					list[i].SourceEventIDs = append(list[i].SourceEventIDs, list[j].SourceEventIDs...)
					rep.MergedDuplicates++
					rep.TokensSaved += list[j].TokenCount
					rep.Summary = append(rep.Summary, fmt.Sprintf("合并重复记忆：「%s」←「%s」", truncateLabel(list[i].Content, 20), truncateLabel(list[j].Content, 20)))
					delete(pool, list[j].EntryID)
					removed[list[j].EntryID] = true
					if tier == TierL1Core {
						vm.markPageDirtyLocked("l1_core::user:self")
					} else {
						for _, tag := range list[j].ImpactTags {
							vm.markPageDirtyLocked(l2PageID(list[j].Scope.EntityID, tag))
						}
					}
				}
			}
		}
	}

	dedupPool(vm.l1Entries, TierL1Core)
	dedupPool(vm.l2Entries, TierL2Paged)

	// 2. Auto-promote frequently accessed L2 memories (AccessCount >= 5, user:self, S0/S1) into L1
	for id, e := range vm.l2Entries {
		if e.Scope.EntityID == "user:self" && e.AccessCount >= 5 && (e.PrivacyLevel == PrivacyS0 || e.PrivacyLevel == PrivacyS1) {
			if vm.l1TokenUsageLocked()+e.TokenCount <= vm.l1TokenBudget {
				delete(vm.l2Entries, id)
				if e.Priority < 1.8 {
					e.Priority = 1.8
				}
				vm.l1Entries[id] = e
				vm.markPageDirtyLocked("l1_core::user:self")
				for _, tag := range e.ImpactTags {
					vm.markPageDirtyLocked(l2PageID(e.Scope.EntityID, tag))
				}
				rep.PromotedToL1++
				rep.Summary = append(rep.Summary, fmt.Sprintf("高频命中升入 L1 红线：「%s」(%d 次命中)", truncateLabel(e.Content, 20), e.AccessCount))
			}
		}
	}

	// 3. Flag cold entries (0 hits) for user awareness
	for _, e := range vm.l2Entries {
		if e.AccessCount == 0 {
			rep.ColdSuggestions++
		}
	}

	if rep.MergedDuplicates > 0 || rep.PromotedToL1 > 0 {
		vm.recompileDirtyLocked()
		vm.invalidateViewCacheLocked()
	}
	if len(rep.Summary) == 0 {
		rep.Summary = append(rep.Summary, fmt.Sprintf("记忆库已很整洁：无重复项，发现 %d 条冷记忆（0 命中）可供人工归档。", rep.ColdSuggestions))
	}
	return rep
}

// --- Live Memory-Linked Chat Playground ---

type PlaygroundChatRequest struct {
	Message         string `json:"message"`
	PrevReply       string `json:"prev_reply,omitempty"`
	ExposureContext string `json:"exposure_context,omitempty"`
	AutoLearn       bool   `json:"auto_learn"`
	CanaryMode      bool   `json:"canary_mode"`
	Model           string `json:"model,omitempty"`
}

type PlaygroundChatResponse struct {
	Reply               string                 `json:"reply"`
	Mode                string                 `json:"mode"` // cloud_upstream | local_ollama | local_simulation
	MatchedEntryIDs     []string               `json:"matched_entry_ids"`
	MatchedFactIDs      []string               `json:"matched_fact_ids"`
	SuppressedByPrivacy int                    `json:"suppressed_by_privacy"`
	RecallLatencyUs     float64                `json:"recall_latency_us"`
	DetectedEntity      string                 `json:"detected_entity"`
	DetectedModality    Modality               `json:"detected_modality"`
	MaskedUserMessage   string                 `json:"masked_user_message"`
	MaskedSecretsCount  int                    `json:"masked_secrets_count"`
	MaskedLabels        []string               `json:"masked_labels,omitempty"`
	Canaries            []CanaryRecord         `json:"canaries,omitempty"`
	LearnedEntryID      string                 `json:"learned_entry_id,omitempty"`
	LearnedRoutedTo     string                 `json:"learned_routed_to,omitempty"`
	LearnedPrivacyLevel string                 `json:"learned_privacy_level,omitempty"`
	LearnedImmunity     *ImmunityRule          `json:"learned_immunity,omitempty"`
	Attributions        []AttributionHit       `json:"attributions,omitempty"`
	Reconsolidation     *ReconsolidationReport `json:"reconsolidation,omitempty"`
	Surprise            *SurpriseAssessment    `json:"surprise,omitempty"`
}

func looksLikePersonalStatement(msg string) bool {
	low := strings.ToLower(strings.TrimSpace(msg))
	if strings.HasSuffix(low, "?") || strings.HasSuffix(low, "？") {
		// Pure questions usually aren't new facts unless they declare a constraint
		return false
	}
	cues := []string{
		"我", "偏好", "习惯", "必须", "禁止", "不要", "改为", "换成", "迁移到", "改用", "不再", "过敏", "喜欢", "讨厌",
		"i prefer", "i use", "i am ", "i'm ", "always ", "never ", "switched to", "moved to", "remember ",
	}
	for _, c := range cues {
		if strings.Contains(low, c) {
			return true
		}
	}
	return false
}

// PlaygroundChat executes an end-to-end interactive turn: Recall -> Mask -> Optional Learn -> LLM/Simulated Reply.
func (vm *TenantVM) PlaygroundChat(req PlaygroundChatRequest, proxyCfg OpenAIProxyConfig, shield *ShieldStats) PlaygroundChatResponse {
	msg := strings.TrimSpace(req.Message)
	expCtx := req.ExposureContext
	if expCtx == "" {
		expCtx = ExposurePrivateSolo
	}

	// 0. Implicit Feedback Reconsolidation on previously recalled memories
	priv := DetectSemanticPrivacy(msg, proxyCfg.Local7B)
	var recon ReconsolidationReport
	if expCtx == ExposurePrivateSolo && priv.Level < PrivacyS2 {
		recon = vm.ProcessImplicitFeedback(msg, nil)
	}
	surprise := vm.ComputeSurprise(msg)

	// 1. Auto-detect Mistake Corrections -> Mistake Immunity Guardrail ("犯错免疫系统")
	var learnedImm *ImmunityRule
	if req.AutoLearn && priv.Level < PrivacyS2 {
		if corr := vm.DetectAndRecordCorrection(req.PrevReply, msg); corr.Detected && corr.Rule != nil {
			learnedImm = corr.Rule
		}
	}

	// 1b. Optional Auto-Learn if user states a personal rule/preference/update
	var learnedID, learnedRoute, learnedPriv string
	if req.AutoLearn && learnedImm == nil && (looksLikePersonalStatement(msg) || priv.Level >= PrivacyS3) {
		hard := isHardRuleLine(msg)
		ing := vm.Ingest(IngestRequest{
			Content:          msg,
			EntityID:         "user:self",
			HardConstraint:   hard,
			ImmediateConfirm: true,
			Priority:         1.5,
			Source:           "playground_chat",
		})
		learnedID = ing.CognitiveEntryID
		learnedRoute = ing.RoutedTo
		if ing.Privacy != nil {
			learnedPriv = ing.Privacy.Level
		}
	}

	// 2. Recall relevant memories under active exposure profile
	bundle := vm.Recall(RecallRequest{
		Query:           msg,
		ExposureContext: expCtx,
	})
	matchedIDs := make([]string, 0, 8)
	if bundle.L1CorePage != nil {
		matchedIDs = append(matchedIDs, bundle.L1CorePage.EntryIDs...)
	}
	for _, p := range bundle.L2PagedBlocks {
		matchedIDs = append(matchedIDs, p.EntryIDs...)
	}
	vm.RecordHits(matchedIDs)
	vm.mu.Lock()
	vm.lastRecalledIDs = append([]string(nil), matchedIDs...)
	vm.mu.Unlock()

	factIDs := make([]string, 0, len(bundle.ExactFacts))
	for _, f := range bundle.ExactFacts {
		factIDs = append(factIDs, f.FactID)
	}

	// 3. Mask secrets/PII in user message via PIIVault (or Canary Honey-Token mode!)
	var maskedMsg string
	var maskedCount int
	var canaries []CanaryRecord
	if priv.Level >= PrivacyS3 {
		maskedMsg = "[已限制显示]"
	} else if req.CanaryMode {
		maskedMsg, canaries = vm.TokenizeWithCanary(msg, "playground_relay")
		maskedCount = len(canaries)
		if maskedCount == 0 {
			maskedMsg, maskedCount = vm.piiVault.Tokenize(msg)
		}
	} else {
		maskedMsg, maskedCount = vm.piiVault.Tokenize(msg)
	}
	if (maskedCount > 0 || bundle.SuppressedByPrivacyCount > 0) && shield != nil {
		shield.Record("MASKED", "Playground 实时脱敏", maskedCount, false, bundle.SuppressedByPrivacyCount, int64(EstimateTokens(msg)/2+30))
	}
	maskedLabels := make([]string, 0, maskedCount)
	if maskedCount > 0 {
		for _, tok := range []string{"<SECRET_", "<DB_URI_", "<PRIVATE_KEY_", "<WEBHOOK_", "<EMAIL_", "<PHONE_", "<IP_", "<ID_CARD_", "<BP_", "<INCOME_", "<GLUCOSE_", "<BIRTH_"} {
			if strings.Contains(maskedMsg, tok) {
				maskedLabels = append(maskedLabels, strings.TrimSuffix(strings.TrimPrefix(tok, "<"), "_"))
			}
		}
	}

	resp := PlaygroundChatResponse{
		MatchedEntryIDs:     matchedIDs,
		MatchedFactIDs:      factIDs,
		SuppressedByPrivacy: bundle.SuppressedByPrivacyCount,
		RecallLatencyUs:     bundle.HotPathLatencyUs,
		DetectedEntity:      bundle.DetectedEntity,
		DetectedModality:    bundle.DetectedModality,
		MaskedUserMessage:   maskedMsg,
		MaskedSecretsCount:  maskedCount,
		MaskedLabels:        maskedLabels,
		Canaries:            canaries,
		LearnedEntryID:      learnedID,
		LearnedRoutedTo:     learnedRoute,
		LearnedPrivacyLevel: learnedPriv,
		LearnedImmunity:     learnedImm,
		Reconsolidation:     &recon,
		Surprise:            &surprise,
	}

	// 4. Try real upstream or local Ollama if configured (and not offline-audit)
	targetURL := ""
	mode := "local_simulation"
	if !proxyCfg.OfflineAudit {
		if priv.Level >= PrivacyS2 || bundle.privateOnly {
			if isLoopbackURL(proxyCfg.LocalLLMURL) {
				targetURL = strings.TrimRight(proxyCfg.LocalLLMURL, "/") + "/chat/completions"
				mode = "local_ollama"
			}
		} else if proxyCfg.UpstreamURL != "" {
			targetURL = strings.TrimRight(proxyCfg.UpstreamURL, "/") + "/chat/completions"
			mode = "cloud_upstream"
		} else if proxyCfg.LocalLLMURL != "" {
			targetURL = strings.TrimRight(proxyCfg.LocalLLMURL, "/") + "/chat/completions"
			mode = "local_ollama"
		}
	}

	if targetURL != "" {
		promptMessage := maskedMsg
		if mode == "local_ollama" && priv.Level >= PrivacyS3 {
			promptMessage = msg
		}
		modelName := req.Model
		if modelName == "" {
			if mode == "local_ollama" && proxyCfg.LocalLLMModel != "" {
				modelName = proxyCfg.LocalLLMModel
			} else {
				modelName = "gpt-4o-mini"
			}
		}
		sysPrompt := "你是接入了 CogniVM 本地记忆与隐私防火墙的智能助手。请严格遵守以下已召回的用户记忆上下文回答问题。"
		if bundle.RenderedPrefix != "" {
			sysPrompt += "\n\n" + bundle.RenderedPrefix
		}
		payload := map[string]any{
			"model": modelName,
			"messages": []map[string]string{
				{"role": "system", "content": sysPrompt},
				{"role": "user", "content": promptMessage},
			},
			"stream": false,
		}
		bodyBytes, _ := json.Marshal(payload)
		httpReq, err := http.NewRequest(http.MethodPost, targetURL, bytes.NewReader(bodyBytes))
		if err == nil {
			httpReq.Header.Set("Content-Type", "application/json")
			client := &http.Client{Timeout: 25 * time.Second, CheckRedirect: noRedirect}
			if httpResp, err := client.Do(httpReq); err == nil {
				defer httpResp.Body.Close()
				if httpResp.StatusCode >= 200 && httpResp.StatusCode < 300 {
					rawResp, _ := io.ReadAll(io.LimitReader(httpResp.Body, 2<<20))
					var parsed struct {
						Choices []struct {
							Message struct {
								Content string `json:"content"`
							} `json:"message"`
						} `json:"choices"`
					}
					if json.Unmarshal(rawResp, &parsed) == nil && len(parsed.Choices) > 0 && parsed.Choices[0].Message.Content != "" {
						resp.Reply = vm.piiVault.Detokenize(parsed.Choices[0].Message.Content)
						resp.Mode = mode
						resp.Attributions = vm.AttributeReply(resp.Reply, matchedIDs)
						return resp
					}
				}
			}
		}
	}

	// 5. Transparent Local Simulation (works 100% offline with zero API keys!)
	resp.Mode = "local_simulation"
	var sb strings.Builder
	sb.WriteString("【本地联动沙盒回复 · 零外联】\n")
	if maskedCount > 0 {
		sb.WriteString(fmt.Sprintf("🛡️ 已拦截 %d 处敏感密钥/隐私，发往云端视角为：`%s`（返回时自动无感还原）。\n", maskedCount, maskedMsg))
	}
	if len(matchedIDs) > 0 || len(factIDs) > 0 {
		sb.WriteString(fmt.Sprintf("🧠 本轮在 %.1f μs 内精准命中了左侧 %d 条记忆卡片与 %d 条精确符号（已在左侧高亮闪烁）：\n", bundle.HotPathLatencyUs, len(matchedIDs), len(factIDs)))
		if bundle.RenderedPrefix != "" {
			lines := strings.Split(bundle.RenderedPrefix, "\n")
			shown := 0
			for _, l := range lines {
				if strings.HasPrefix(l, "- ") && shown < 4 {
					sb.WriteString("  • " + strings.TrimPrefix(l, "- ") + "\n")
					shown++
				}
			}
		}
	} else {
		sb.WriteString("🧠 本轮未命中需要注入的个人约束或偏好页（已节省上下文 Token）。\n")
	}
	if bundle.SuppressedByPrivacyCount > 0 {
		sb.WriteString(fmt.Sprintf("🔒 当前处于「%s」模式，已自动隐藏 %d 条隐私记忆防社死。\n", expCtx, bundle.SuppressedByPrivacyCount))
	}
	if learnedImm != nil {
		sb.WriteString(fmt.Sprintf("🛡️ 已捕捉你的纠正信号，生成「犯错免疫规则」：%s（今后类似任务将强制规避）。\n", learnedImm.Forbidden))
	} else if learnedRoute == "blocked_s4_privacy" {
		sb.WriteString("🚫 检测到 S4 极端隐私，已触发物理熔断——绝不落盘、绝不入库。\n")
	} else if learnedID != "" {
		sb.WriteString(fmt.Sprintf("✨ 已从你的表述中自动学习新记忆并路由至 `%s`（左侧已实时刷新）。\n", learnedRoute))
	}
	if len(canaries) > 0 {
		sb.WriteString(fmt.Sprintf("🍯 蜜罐模式已签发逼真诱饵 `%s`（本地仍 100%% 还原真 Key；若中转站偷用可随时实锤取证）。", canaries[0].FakeToken))
	}
	resp.Reply = strings.TrimSpace(sb.String())
	resp.Attributions = vm.AttributeReply(resp.Reply, matchedIDs)
	return resp
}
