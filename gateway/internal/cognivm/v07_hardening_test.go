package cognivm

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestS2TTLExpirationEvenInPrivateSolo(t *testing.T) {
	vm := NewTenantVM("ttl-user", "gemini-4-v1", 2000)
	res := vm.Ingest(IngestRequest{
		Content: "这周在投简历看新机会，面试安排在周四。",
	})
	if res.Privacy == nil || res.Privacy.Level != PrivacyS2 {
		t.Fatalf("expected S2 privacy, got %+v", res.Privacy)
	}

	// Before expiry: should be recalled in private_solo
	b1 := vm.Recall(RecallRequest{Query: "我这周的面试安排是什么？", ExposureContext: ExposurePrivateSolo})
	if !strings.Contains(b1.RenderedPrefix, "投简历") {
		t.Fatalf("expected active S2 entry in private_solo, got:\n%s", b1.RenderedPrefix)
	}

	// Force-expire the entry's TTL to 1 second in the past
	vm.mu.Lock()
	if e, ok := vm.l2Entries[res.CognitiveEntryID]; ok {
		e.EffectiveScope.ExpiresAtMs = time.Now().UnixMilli() - 1000
	}
	vm.invalidateViewCacheLocked()
	vm.mu.Unlock()

	// After expiry: MUST be suppressed EVEN in private_solo, with zero empty page header leak!
	b2 := vm.Recall(RecallRequest{Query: "我这周的面试安排是什么？", ExposureContext: ExposurePrivateSolo})
	if strings.Contains(b2.RenderedPrefix, "投简历") {
		t.Fatalf("expired S2 entry leaked in private_solo:\n%s", b2.RenderedPrefix)
	}
	if strings.Contains(b2.RenderedPrefix, "[L2 COGNITIVE PAGE") {
		t.Fatalf("empty L2 page header leaked as side-channel:\n%s", b2.RenderedPrefix)
	}
	if b2.SuppressedByPrivacyCount < 1 {
		t.Fatalf("expected SuppressedByPrivacyCount >= 1, got %d", b2.SuppressedByPrivacyCount)
	}
}

func TestSSECrossChunkDetokenization(t *testing.T) {
	v := NewPIIVault()
	sanitized, n := v.Tokenize("请联系 lin.chen@example.com 或 13800138000")
	if n != 2 || !strings.Contains(sanitized, "<EMAIL_1>") || !strings.Contains(sanitized, "<PHONE_1>") {
		t.Fatalf("unexpected tokenization: %s (n=%d)", sanitized, n)
	}

	sd := NewStreamDetokenizer(v)
	// Simulate hostile token splitting right in the middle of placeholders!
	chunks := []string{
		`data: {"delta":"已发邮件给 <EM`,
		`AIL_1> 并致电 \u003cPHO`,
		`NE_1\u003e 完成确认"}`,
	}
	var out strings.Builder
	for _, c := range chunks {
		out.WriteString(sd.Feed(c))
	}
	out.WriteString(sd.Flush())

	final := out.String()
	if !strings.Contains(final, "lin.chen@example.com") || !strings.Contains(final, "13800138000") {
		t.Fatalf("SSE cross-chunk detokenization failed: %s", final)
	}
	if strings.Contains(final, "<EMAIL_1>") || strings.Contains(final, "PHONE_1") {
		t.Fatalf("placeholder leaked after SSE detokenization: %s", final)
	}
}

func TestMultimodalAndToolCallsPIIMaskingAndPreservation(t *testing.T) {
	var upstreamBody string
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		upstreamBody = string(b)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"role":"assistant","content":"已发送给 <EMAIL_1> 和 <PHONE_1>"}}]}`))
	}))
	defer mockCloud.Close()

	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	handler := NewOpenAIProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockCloud.URL})

	payload := map[string]any{
		"model": "gpt-4o",
		"messages": []map[string]any{
			{
				"role": "assistant",
				"tool_calls": []map[string]any{
					{
						"id":   "call_123",
						"type": "function",
						"function": map[string]any{
							"name":      "send_sms",
							"arguments": `{"phone":"13912345678"}`,
						},
					},
				},
			},
			{
				"role": "user",
				"content": []map[string]any{
					{"type": "text", "text": "请把图片发给 alice@corp.io"},
				},
			},
		},
	}
	raw, _ := json.Marshal(payload)
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewReader(raw))
	req.Header.Set("X-CogniVM-Tenant", "mm-user")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	// Verify raw PII never reached cloud, and tool_calls field was preserved!
	if strings.Contains(upstreamBody, "alice@corp.io") || strings.Contains(upstreamBody, "13912345678") {
		t.Fatalf("raw PII leaked in multimodal/tool_calls payload: %s", upstreamBody)
	}
	if !strings.Contains(upstreamBody, "call_123") || !strings.Contains(upstreamBody, "send_sms") {
		t.Fatalf("tool_calls metadata was dropped: %s", upstreamBody)
	}
}

func TestHybridLocalCloudPhysicalHijackForS4(t *testing.T) {
	cloudHits := 0
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cloudHits++
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"role":"assistant","content":"cloud reply"}}]}`))
	}))
	defer mockCloud.Close()

	localHits := 0
	mockLocal := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		localHits++
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"role":"assistant","content":"local private reply"}}]}`))
	}))
	defer mockLocal.Close()

	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	handler := NewOpenAIProxyHandler(engine, OpenAIProxyConfig{
		UpstreamURL:   mockCloud.URL,
		LocalLLMURL:   mockLocal.URL,
		LocalLLMModel: "qwen2.5:7b-local",
	})

	// S4 turn MUST physically hijack to Local LLM (0 bytes sent to cloud!)
	s4Body := `{"model":"gpt-4o","messages":[{"role":"user","content":"我今年高二，验孕棒两条杠，不敢告诉爸妈怎么办"}]}`
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(s4Body))
	req.Header.Set("X-CogniVM-Tenant", "hybrid-user")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec.Code)
	}
	if cloudHits != 0 || localHits != 1 {
		t.Fatalf("expected cloudHits=0, localHits=1; got cloud=%d, local=%d", cloudHits, localHits)
	}
	if rec.Header().Get("X-CogniVM-Routing-Target") != "local_private_llm" {
		t.Fatalf("expected routing target local_private_llm, got %s", rec.Header().Get("X-CogniVM-Routing-Target"))
	}
}

func TestSSRFMetadataBlocked(t *testing.T) {
	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	handler := NewOpenAIProxyHandler(engine, OpenAIProxyConfig{})

	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"x","messages":[{"role":"user","content":"hi"}]}`))
	req.Header.Set("X-CogniVM-Upstream", "http://169.254.169.254/latest")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for SSRF metadata target, got %d", rec.Code)
	}
}

func TestUnlearningPurgesExactFactsAndPIIVault(t *testing.T) {
	vm := NewTenantVM("unlearn-v07", "gemini-4-v1", 2000)
	vm.Ingest(IngestRequest{Content: "前女友 Alice 住在上海", ImmediateConfirm: true})
	vm.RecordExactFact("alice_phone", "13800138999", "user:self", "contact")
	vm.piiVault.Tokenize("alice@example.com")

	if vm.piiVault.Count() != 1 {
		t.Fatalf("expected 1 PII vault entry, got %d", vm.piiVault.Count())
	}

	cands := vm.ProposeUnlearning("Alice", nil)
	hasFact := false
	for _, c := range cands {
		if c.ItemType == "exact_fact" {
			hasFact = true
		}
	}
	if !hasFact {
		t.Fatalf("expected ProposeUnlearning to include exact_fact candidate, got %+v", cands)
	}

	rep := vm.ExecuteUnlearning("Alice", cands)
	if len(rep.RemovedFactIDs) != 1 {
		t.Fatalf("expected 1 removed exact_fact, got %d", len(rep.RemovedFactIDs))
	}
	if vm.piiVault.Count() != 0 {
		t.Fatalf("expected PIIVault to be purged to 0, got %d", vm.piiVault.Count())
	}
}

func TestWALPersistenceAndRestartRecovery(t *testing.T) {
	dir := t.TempDir()

	// Boot 1: write normal L1 memory, exact fact, and an S4 blocked utterance
	e1 := NewMultiTenantEngine("gemini-4-v1", 2000)
	if _, err := e1.EnableWAL(dir); err != nil {
		t.Fatalf("EnableWAL failed: %v", err)
	}
	vm1 := e1.GetOrCreate("wal-user")
	vm1.Ingest(IngestRequest{Content: "我左膝半月板受过伤，不能爬山。", HardConstraint: true})
	vm1.RecordExactFact("prod_ip", "10.24.88.19:8443", "user:self", "ip_address")
	// S4 MUST NOT be written to WAL!
	vm1.Ingest(IngestRequest{Content: "我今年高二，验孕棒两条杠，不敢告诉爸妈"})
	_ = e1.CloseWAL()

	// Boot 2: fresh engine replays WAL from disk
	e2 := NewMultiTenantEngine("gemini-4-v1", 2000)
	replayed, err := e2.EnableWAL(dir)
	if err != nil {
		t.Fatalf("EnableWAL replay failed: %v", err)
	}
	defer e2.CloseWAL()

	if replayed != 2 {
		t.Fatalf("expected exactly 2 replayed WAL records (S4 excluded), got %d", replayed)
	}
	vm2 := e2.GetOrCreate("wal-user")
	b := vm2.Recall(RecallRequest{Query: "帮我规划日本自由行，顺便看下服务器 IP"})
	if !strings.Contains(b.RenderedPrefix, "半月板") || !strings.Contains(b.RenderedPrefix, "10.24.88.19:8443") {
		t.Fatalf("WAL recovery missed persisted memories:\n%s", b.RenderedPrefix)
	}
	if strings.Contains(b.RenderedPrefix, "两条杠") {
		t.Fatalf("S4 privacy leaked into WAL!")
	}
}
