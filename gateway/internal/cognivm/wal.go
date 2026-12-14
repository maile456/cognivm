package cognivm

import (
	"bufio"
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// walRecord is a single append-only mutation record persisted to cognivm_wal.jsonl.
// S4 critical privacy events are NEVER written to the WAL (strict fail-closed).
type walRecord struct {
	TS       int64           `json:"ts"`
	TenantID string          `json:"tenant_id"`
	Op       string          `json:"op"`
	Payload  json.RawMessage `json:"payload"`
}

// savedIngest is private to the WAL. HTTP callers cannot manufacture approval.
type savedIngest struct {
	IngestRequest
	EntryID  string                `json:"saved_entry_id,omitempty"`
	Level    string                `json:"saved_level,omitempty"`
	Policy   *EffectiveScopePolicy `json:"saved_policy,omitempty"`
	Approved bool                  `json:"saved_approval,omitempty"`
}

func saveEntry(e CognitiveEntry, hard bool) savedIngest {
	return savedIngest{IngestRequest: IngestRequest{Content: e.Content, EntityID: e.Scope.EntityID, Modality: e.Scope.Modality, Domain: e.Scope.Domain, HardConstraint: hard, ImmediateConfirm: true, Priority: e.Priority}, EntryID: e.EntryID, Level: e.PrivacyLevel, Policy: &e.EffectiveScope, Approved: e.Status == StatusConfirmed}
}

// WALStore provides zero-dependency durable append-only persistence for MultiTenantEngine.
type WALStore struct {
	mu        sync.Mutex
	path      string
	file      *os.File
	replaying bool
}

func OpenWALStore(dir string) (*WALStore, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	p := filepath.Join(dir, "cognivm_wal.jsonl")
	f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	return &WALStore{path: p, file: f}, nil
}

func (w *WALStore) Append(tenantID, op string, payload any) {
	if w == nil {
		return
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.replaying || w.file == nil {
		return
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return
	}
	rec := walRecord{
		TS:       time.Now().UnixMilli(),
		TenantID: tenantID,
		Op:       op,
		Payload:  raw,
	}
	line, err := json.Marshal(rec)
	if err != nil {
		return
	}
	_, _ = w.file.Write(append(line, '\n'))
}

func (w *WALStore) Close() error {
	if w == nil {
		return nil
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.file != nil {
		err := w.file.Close()
		w.file = nil
		return err
	}
	return nil
}

// EnableWAL opens (or creates) the append-only WAL in dir, replays any existing records
// into the MultiTenantEngine, and enables live durability for all subsequent mutations.
func (e *MultiTenantEngine) EnableWAL(dir string) (int, error) {
	store, err := OpenWALStore(dir)
	if err != nil {
		return 0, err
	}
	e.wal = store
	// Attach to any already-created tenants
	for i := 0; i < numShards; i++ {
		e.shards[i].mu.RLock()
		for _, vm := range e.shards[i].tenants {
			vm.mu.Lock()
			vm.wal = store
			vm.mu.Unlock()
		}
		e.shards[i].mu.RUnlock()
	}

	// Replay existing WAL records
	store.mu.Lock()
	store.replaying = true
	_, _ = store.file.Seek(0, 0)
	scanner := bufio.NewScanner(store.file)
	scanner.Buffer(make([]byte, 0, 64*1024), 4*1024*1024)
	var records []walRecord
	for scanner.Scan() {
		line := scanner.Bytes()
		if len(line) == 0 {
			continue
		}
		var rec walRecord
		if err := json.Unmarshal(line, &rec); err == nil {
			records = append(records, rec)
		}
	}
	store.mu.Unlock()

	replayed := 0
	for _, rec := range records {
		vm := e.GetOrCreate(rec.TenantID)
		switch rec.Op {
		case "ingest":
			var req savedIngest
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.ingest(req.IngestRequest, &req)
				replayed++
			}
		case "forget_entry":
			var id string
			if json.Unmarshal(rec.Payload, &id) == nil && id != "" {
				vm.DeleteEntry(id)
				replayed++
			}
		case "record_fact":
			var req struct {
				FactID   string `json:"fact_id"`
				Key      string `json:"key"`
				Value    string `json:"value"`
				EntityID string `json:"entity_id"`
				Category string `json:"category"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.mu.Lock()
				vm.recordExactFactLocked(req.Key, req.Value, req.EntityID, req.Category, req.FactID)
				vm.mu.Unlock()
				replayed++
			}
		case "forget_fact":
			var factID string
			if json.Unmarshal(rec.Payload, &factID) == nil && factID != "" {
				vm.mu.Lock()
				if f := vm.exactFacts[factID]; f != nil {
					f.Retracted = true
					if f.OwnerEntryID == "" {
						vm.ledger.CryptoShred(f.SourceEventID)
					}
				}
				vm.invalidateViewCacheLocked()
				vm.mu.Unlock()
				replayed++
			}
		case "unlearn":
			var req struct {
				Topic        string   `json:"topic"`
				RelatedTerms []string `json:"related_terms"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				cands := vm.ProposeUnlearning(req.Topic, req.RelatedTerms)
				vm.ExecuteUnlearning(req.Topic, cands)
				replayed++
			}
		case "migrate":
			var req struct {
				Version string `json:"version"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.MigrateBaseModel(req.Version)
				replayed++
			}
		case "add_immunity":
			var req ImmunityRule
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.RuleID != "" {
				vm.mu.Lock()
				if vm.immunityRules == nil {
					vm.immunityRules = make(map[string]*ImmunityRule, 8)
				}
				cp := req
				vm.immunityRules[cp.RuleID] = &cp
				vm.invalidateViewCacheLocked()
				vm.mu.Unlock()
				replayed++
			}
		case "delete_immunity":
			var req struct {
				RuleID string `json:"rule_id"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.DeleteImmunityRule(req.RuleID)
				replayed++
			}
		case "issue_capability":
			var req CapabilityToken
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.Token != "" {
				vm.mu.Lock()
				if vm.capabilities == nil {
					vm.capabilities = make(map[string]*CapabilityToken, 8)
				}
				cp := req
				vm.capabilities[cp.Token] = &cp
				vm.mu.Unlock()
				replayed++
			}
		case "revoke_capability":
			var req struct {
				Token string `json:"token"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.RevokeCapability(req.Token)
				replayed++
			}
		case "record_canary":
			var req CanaryRecord
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.FakeToken != "" {
				vm.mu.Lock()
				if vm.canaries == nil {
					vm.canaries = make(map[string]*CanaryRecord, 8)
				}
				cp := req
				vm.canaries[cp.FakeToken] = &cp
				vm.mu.Unlock()
				replayed++
			}
		case "delete_content":
			var req struct {
				Content string `json:"content"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.Content != "" {
				vm.deleteByContentLockedReplay(req.Content)
				replayed++
			}
		case "update_content":
			var req struct {
				OldContent string `json:"old_content"`
				NewContent string `json:"new_content"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.OldContent != "" && req.NewContent != "" {
				vm.updateByContentLockedReplay(req.OldContent, req.NewContent)
				replayed++
			}
		case "add_assertion":
			var req MemoryAssertion
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.AssertionID != "" {
				vm.AddAssertion(req)
				replayed++
			}
		case "delete_assertion":
			var req struct {
				AssertionID string `json:"assertion_id"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.AssertionID != "" {
				vm.DeleteAssertion(req.AssertionID)
				replayed++
			}
		case "add_watchlist":
			var req struct {
				Term string `json:"term"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.Term != "" {
				vm.AddWatchlistTerm(req.Term)
				replayed++
			}
		case "remove_watchlist":
			var req struct {
				Term string `json:"term"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil && req.Term != "" {
				vm.RemoveWatchlistTerm(req.Term)
				replayed++
			}
		}
	}

	store.mu.Lock()
	store.replaying = false
	store.mu.Unlock()
	return replayed, nil
}

// CompactWAL atomically rewrites cognivm_wal.jsonl into a compact snapshot of only currently
// active entries, facts, immunity rules, capabilities, canaries, and assertions — preventing
// unbounded WAL growth over months of 24/7 usage.
func (e *MultiTenantEngine) CompactWAL() (int, error) {
	if e.wal == nil {
		return 0, nil
	}
	e.wal.mu.Lock()
	defer e.wal.mu.Unlock()
	if e.wal.file == nil {
		return 0, nil
	}

	tmpPath := e.wal.path + ".compact.tmp"
	f, err := os.OpenFile(tmpPath, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
	if err != nil {
		return 0, err
	}
	written := 0
	writeRec := func(tenantID, op string, payload any) {
		raw, err := json.Marshal(payload)
		if err != nil {
			return
		}
		line, err := json.Marshal(walRecord{
			TS:       time.Now().UnixMilli(),
			TenantID: tenantID,
			Op:       op,
			Payload:  raw,
		})
		if err != nil {
			return
		}
		_, _ = f.Write(append(line, '\n'))
		written++
	}

	for i := 0; i < numShards; i++ {
		e.shards[i].mu.RLock()
		for tid, vm := range e.shards[i].tenants {
			snap := vm.Snapshot()
			for _, ent := range snap.L1Entries {
				writeRec(tid, "ingest", saveEntry(ent, true))
			}
			for _, ent := range snap.L2Entries {
				writeRec(tid, "ingest", saveEntry(ent, false))
			}
			for _, fact := range snap.ExactFacts {
				if fact.OwnerEntryID != "" {
					continue
				}
				writeRec(tid, "record_fact", map[string]string{
					"fact_id": fact.FactID, "key": fact.Key, "value": fact.Value, "entity_id": fact.EntityID, "category": fact.Category,
				})
			}
			for _, imm := range vm.ListImmunityRules() {
				writeRec(tid, "add_immunity", imm)
			}
			for _, capTok := range vm.ListCapabilities() {
				if !capTok.Revoked {
					writeRec(tid, "issue_capability", capTok)
				}
			}
			for _, cnr := range vm.ListCanaries() {
				writeRec(tid, "record_canary", cnr)
			}
			for _, asrt := range vm.ListAssertions() {
				writeRec(tid, "add_assertion", asrt)
			}
			for _, term := range vm.ListWatchlistTerms() {
				writeRec(tid, "add_watchlist", map[string]string{"term": term})
			}
		}
		e.shards[i].mu.RUnlock()
	}

	_ = f.Sync()
	_ = f.Close()
	_ = e.wal.file.Close()
	if err := os.Rename(tmpPath, e.wal.path); err != nil {
		e.wal.file, _ = os.OpenFile(e.wal.path, os.O_CREATE|os.O_APPEND|os.O_RDWR, 0o600)
		return 0, err
	}
	reopened, err := os.OpenFile(e.wal.path, os.O_CREATE|os.O_APPEND|os.O_RDWR, 0o600)
	if err != nil {
		return written, err
	}
	e.wal.file = reopened
	return written, nil
}

// CloseWAL flushes and closes the backing WAL file if enabled.
func (e *MultiTenantEngine) CloseWAL() error {
	if e.wal != nil {
		return e.wal.Close()
	}
	return nil
}
