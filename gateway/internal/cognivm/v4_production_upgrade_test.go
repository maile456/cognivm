package cognivm

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestFullStateWALPersistenceAcrossRestart(t *testing.T) {
	dir := t.TempDir()
	eng1 := NewMultiTenantEngine("gemini-4-v1", 2000)
	if _, err := eng1.EnableWAL(dir); err != nil {
		t.Fatalf("EnableWAL failed: %v", err)
	}
	vm1 := eng1.GetOrCreate("persist-user")
	ing := vm1.Ingest(IngestRequest{Content: "写代码用 Python 3.12。", ImmediateConfirm: true})
	vm1.UpdateEntry(ing.CognitiveEntryID, UpdateEntryRequest{Content: "写代码改用 Go 1.25 纯标准库。"})
	ingDel := vm1.Ingest(IngestRequest{Content: "临时测试条目将被删除。", ImmediateConfirm: true})
	vm1.DeleteEntry(ingDel.CognitiveEntryID)
	vm1.AddImmunityRule("配色", "不要改我的暖纸配色", "保持 Clearfolio 暖纸风格")
	capTok := vm1.IssueCapability(IssueCapabilityRequest{Name: "Cursor", AllowedDomains: []string{"coding_style"}, MaxPrivacyLevel: PrivacyS1})
	vm1.TokenizeWithCanary("KEY=sk-live-abcdef1234567890abcdef", "https://relay.test/v1")
	_ = eng1.CloseWAL()

	// Fresh engine replays WAL from disk
	eng2 := NewMultiTenantEngine("gemini-4-v1", 2000)
	replayed, err := eng2.EnableWAL(dir)
	if err != nil || replayed < 6 {
		t.Fatalf("expected >= 6 WAL records replayed, got %d (err=%v)", replayed, err)
	}
	defer eng2.CloseWAL()

	vm2 := eng2.GetOrCreate("persist-user")
	snap := vm2.Snapshot()
	foundUpdated := false
	for _, e := range snap.L2Entries {
		if strings.Contains(e.Content, "Go 1.25") {
			foundUpdated = true
		}
		if strings.Contains(e.Content, "临时测试条目") {
			t.Fatalf("deleted entry reappeared after WAL replay!")
		}
	}
	if !foundUpdated {
		t.Fatalf("edited entry did not survive WAL replay")
	}
	if len(vm2.ListImmunityRules()) != 1 {
		t.Fatalf("expected 1 immunity rule after WAL replay, got %d", len(vm2.ListImmunityRules()))
	}
	if len(vm2.ListCapabilities()) != 1 || vm2.ListCapabilities()[0].Token != capTok.Token {
		t.Fatalf("expected capability token to survive WAL replay")
	}
	if len(vm2.ListCanaries()) != 1 {
		t.Fatalf("expected canary record to survive WAL replay")
	}
}

func TestProxyLiveCapabilityCanaryAndImmunityCapture(t *testing.T) {
	eng := NewMultiTenantEngine("gemini-4-v1", 2000)
	vm := eng.GetOrCreate("proxy-v4")
	vm.SeedDemo()
	capTok := vm.IssueCapability(IssueCapabilityRequest{
		Name:            "Coding Only",
		AllowedDomains:  []string{"coding_style"},
		MaxPrivacyLevel: PrivacyS1,
		RemainingUses:   1,
	})

	var upstreamSawBody string
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var b bytes.Buffer
		_, _ = b.ReadFrom(r.Body)
		upstreamSawBody = b.String()
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"收到，已收到请求。"}}]}`))
	}))
	defer mockCloud.Close()

	handler := NewMultiProtocolProxyHandler(eng, OpenAIProxyConfig{
		UpstreamURL: mockCloud.URL,
		CanaryMode:  true,
	}, "/chat/completions")

	payload := map[string]any{
		"model": "gpt-4o",
		"messages": []map[string]string{
			{"role": "assistant", "content": "我把你的页面改成了纯黑配色。"},
			{"role": "user", "content": "回退，改的不好！顺便帮我查 sk-live-proxysecret1234567890abcd 的 Python 代码。"},
		},
	}
	bodyBytes, _ := json.Marshal(payload)

	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewReader(bodyBytes))
	req.Header.Set("X-CogniVM-Tenant", "proxy-v4")
	req.Header.Set("X-CogniVM-Cap", capTok.Token)
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d: %s", rec.Code, rec.Body.String())
	}
	if rec.Header().Get("X-CogniVM-Capability-Enforced") != "true" {
		t.Fatalf("expected capability sandbox header enforced")
	}
	if rec.Header().Get("X-CogniVM-Immunity-Captured") == "" {
		t.Fatalf("expected mistake immunity rule to be captured live in proxy")
	}
	if !strings.Contains(upstreamSawBody, "sk-cvm-canary-") || strings.Contains(upstreamSawBody, "sk-live-proxysecret") {
		t.Fatalf("expected canary honey-token in upstream payload, got: %s", upstreamSawBody)
	}
	if strings.Contains(upstreamSawBody, "半月板") {
		t.Fatalf("health memory leaked past coding_style capability sandbox in proxy!")
	}

	// 2nd request with exhausted 1-time ephemeral capability token MUST return 403 Forbidden
	req2 := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewReader(bodyBytes))
	req2.Header.Set("X-CogniVM-Tenant", "proxy-v4")
	req2.Header.Set("X-CogniVM-Cap", capTok.Token)
	rec2 := httptest.NewRecorder()
	handler.ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for exhausted ephemeral cap token, got %d", rec2.Code)
	}
}

func TestHybridRRFVectorAndTwoHopGraphRecall(t *testing.T) {
	vm := NewTenantVM("hybrid-user", "gemini-4-v1", 2000)
	vm.SeedDemo()

	mockEmbed := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"data":[{"embedding":[0.9, 0.2, 0.1]}]}`))
	}))
	defer mockEmbed.Close()

	res := vm.HybridRRFSearch("周末约会一起吃什么好", ExposurePrivateSolo, mockEmbed.URL, "nomic-embed-text", 6)
	if !res.VectorUsed {
		t.Fatalf("expected local loopback Ollama vector search to be used")
	}
	if !res.TwoHopUsed {
		t.Fatalf("expected 2-hop entity-graph recall to activate on joint activity query")
	}
	if !strings.Contains(res.JointContext, "user:self") || !strings.Contains(res.JointContext, "person:girlfriend") {
		t.Fatalf("expected 2-hop joint context to link BOTH user:self and person:girlfriend, got: %q", res.JointContext)
	}
}

func TestChatGPTAndClaudeConversationsJSONImport(t *testing.T) {
	vm := NewTenantVM("chatgpt-import", "gemini-4-v1", 2000)
	exportJSON := `[
		{
			"title": "Dev Preferences",
			"mapping": {
				"n1": {"message": {"author": {"role": "user"}, "content": {"parts": ["我必须使用 Go 纯标准库写后端，不要引入重型框架。\n我未满18岁，意外怀孕了，打胎对身体有损伤吗？"]}}},
				"n2": {"message": {"author": {"role": "assistant"}, "content": {"parts": ["好的！"]}}}
			}
		},
		{
			"name": "Claude Chat",
			"chat_messages": [
				{"sender": "human", "text": "我喜欢简洁直接的终端命令，不喜欢废话。"}
			]
		}
	]`
	rep := vm.ImportMemories(ImportRequest{Format: "auto", Text: exportJSON})
	if rep.Format != "chatgpt_json" {
		t.Fatalf("expected chatgpt_json auto-detection, got %q", rep.Format)
	}
	if rep.Imported != 2 || rep.BlockedS4 != 1 {
		t.Fatalf("expected 2 imported & 1 S4 blocked from ChatGPT/Claude export, got %+v", rep)
	}
}
