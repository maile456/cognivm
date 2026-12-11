package cognivm

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestPIIVaultBoundedLRUEviction(t *testing.T) {
	v := NewPIIVault()
	for i := 0; i < maxVaultEntries+150; i++ {
		raw := fmt.Sprintf("sk-live-%024d", i)
		_, n := v.Tokenize("KEY=" + raw)
		if n < 1 {
			t.Fatalf("expected tokenization at i=%d", i)
		}
	}
	if v.Count() > maxVaultEntries {
		t.Fatalf("PIIVault exceeded bounded cap %d: got %d", maxVaultEntries, v.Count())
	}
}

func TestWALSnapshotCompactionPreservesActiveState(t *testing.T) {
	dir := t.TempDir()
	eng := NewMultiTenantEngine("gemini-4-v1", 2000)
	if _, err := eng.EnableWAL(dir); err != nil {
		t.Fatalf("EnableWAL failed: %v", err)
	}
	vm := eng.GetOrCreate("compact-user")
	// Create 10 entries, delete 8 of them, add 1 immunity rule & 1 assertion
	for i := 0; i < 10; i++ {
		ing := vm.Ingest(IngestRequest{Content: fmt.Sprintf("测试记忆条目编号 %d 号内容。", i), ImmediateConfirm: true})
		if i < 8 {
			vm.DeleteEntry(ing.CognitiveEntryID)
		}
	}
	vm.AddImmunityRule("配色", "不要改暖纸配色", "保持暖纸")
	vm.SeedDefaultAssertions()

	compacted, err := eng.CompactWAL()
	if err != nil {
		t.Fatalf("CompactWAL failed: %v", err)
	}
	if compacted > 10 {
		t.Fatalf("expected compact WAL to contain only active records (<=10), got %d", compacted)
	}
	_ = eng.CloseWAL()

	// Replay compacted WAL into a fresh engine
	eng2 := NewMultiTenantEngine("gemini-4-v1", 2000)
	replayed, err := eng2.EnableWAL(dir)
	if err != nil || replayed != compacted {
		t.Fatalf("expected %d replayed records from compacted WAL, got %d (err=%v)", compacted, replayed, err)
	}
	defer eng2.CloseWAL()
	vm2 := eng2.GetOrCreate("compact-user")
	if len(vm2.Snapshot().L2Entries) != 2 || len(vm2.ListImmunityRules()) != 1 || len(vm2.ListAssertions()) != 3 {
		t.Fatalf("compacted WAL state mismatch: l2=%d imm=%d asrt=%d",
			len(vm2.Snapshot().L2Entries), len(vm2.ListImmunityRules()), len(vm2.ListAssertions()))
	}
}

func TestProxySkipsCodeNoiseWhileStillMaskingSecrets(t *testing.T) {
	eng := NewMultiTenantEngine("gemini-4-v1", 2000)
	var upstreamSaw string
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var buf bytes.Buffer
		_, _ = buf.ReadFrom(r.Body)
		upstreamSaw = buf.String()
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"ok"}}]}`))
	}))
	defer mockCloud.Close()

	h := NewMultiProtocolProxyHandler(eng, OpenAIProxyConfig{UpstreamURL: mockCloud.URL}, "/chat/completions")
	stacktrace := "Traceback (most recent call last):\n  File \"app.py\", line 12\n  OPENAI_API_KEY=sk-proj-noise1234567890abcdef\n  ERROR dial tcp 10.22.33.44:5432\n  at main()"
	body, _ := json.Marshal(map[string]any{
		"model":    "gpt-4o",
		"messages": []map[string]string{{"role": "user", "content": stacktrace}},
	})
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewReader(body))
	req.Header.Set("X-CogniVM-Tenant", "noise-user")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)

	if rec.Header().Get("X-CogniVM-Routed-To") != "skipped_code_noise" {
		t.Fatalf("expected stacktrace paste to be skipped from memory ingestion, got %q", rec.Header().Get("X-CogniVM-Routed-To"))
	}
	if rec.Header().Get("X-CogniVM-PII-Masked-Count") == "0" || bytes.Contains([]byte(upstreamSaw), []byte("sk-proj-noise")) {
		t.Fatalf("secret MUST still be masked even when code noise skips memory ingestion! saw=%s", upstreamSaw)
	}
	if len(eng.GetOrCreate("noise-user").Snapshot().Tentative) != 0 {
		t.Fatalf("expected 0 stacktrace entries polluting Tentative inbox")
	}
}

func TestConfidentialWatchlistMaskingRoundTripAndWAL(t *testing.T) {
	dir := t.TempDir()
	eng := NewMultiTenantEngine("gemini-4-v1", 2000)
	if _, err := eng.EnableWAL(dir); err != nil {
		t.Fatalf("EnableWAL failed: %v", err)
	}
	vm := eng.GetOrCreate("biz-user")
	vm.AddWatchlistTerm("星辰收购案")
	vm.AddWatchlistTerm("Project-Titan")
	if _, err := eng.CompactWAL(); err != nil {
		t.Fatalf("CompactWAL failed: %v", err)
	}
	_ = eng.CloseWAL()

	eng2 := NewMultiTenantEngine("gemini-4-v1", 2000)
	if _, err := eng2.EnableWAL(dir); err != nil {
		t.Fatalf("re-EnableWAL failed: %v", err)
	}
	defer eng2.CloseWAL()
	vm2 := eng2.GetOrCreate("biz-user")

	raw := "我们下周二打算推进星辰收购案，核心模块叫 Project-Titan。"
	masked, n := vm2.piiVault.Tokenize(raw)
	if n < 2 || bytes.Contains([]byte(masked), []byte("星辰收购案")) || bytes.Contains([]byte(masked), []byte("Project-Titan")) {
		t.Fatalf("expected custom business secrets to be masked after WAL replay, got n=%d masked=%q", n, masked)
	}
	if restored := vm2.piiVault.Detokenize(masked); restored != raw {
		t.Fatalf("round-trip mismatch: got %q want %q", restored, raw)
	}
}
