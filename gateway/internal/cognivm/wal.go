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

// WALStore provides zero-dependency durable append-only persistence for MultiTenantEngine.
type WALStore struct {
	mu       sync.Mutex
	path     string
	file     *os.File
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
			var req IngestRequest
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.Ingest(req)
				replayed++
			}
		case "record_fact":
			var req struct {
				Key      string `json:"key"`
				Value    string `json:"value"`
				EntityID string `json:"entity_id"`
				Category string `json:"category"`
			}
			if err := json.Unmarshal(rec.Payload, &req); err == nil {
				vm.RecordExactFact(req.Key, req.Value, req.EntityID, req.Category)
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
		}
	}

	store.mu.Lock()
	store.replaying = false
	store.mu.Unlock()
	return replayed, nil
}

// CloseWAL flushes and closes the backing WAL file if enabled.
func (e *MultiTenantEngine) CloseWAL() error {
	if e.wal != nil {
		return e.wal.Close()
	}
	return nil
}
