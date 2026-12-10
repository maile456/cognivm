package cognivm

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestOpenAIProxyNonBypassablePrivacyAndInjection(t *testing.T) {
	// Mock upstream OpenAI-compatible LLM server
	var receivedMessages []map[string]any
	mockUpstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		raw, _ := json.Marshal(body["messages"])
		_ = json.Unmarshal(raw, &receivedMessages)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"id":"chatcmpl-test","choices":[{"message":{"role":"assistant","content":"ok"}}]}`))
	}))
	defer mockUpstream.Close()

	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	vm := engine.GetOrCreate("proxy-user")
	vm.Ingest(IngestRequest{Content: "我左膝半月板受过伤，不能久走。", HardConstraint: true})

	handler := NewOpenAIProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockUpstream.URL})

	// 1. S4 Xiaohong prompt -> forwarded for current answer, NEVER persisted, header signals S4!
	s4Body := `{"model":"gpt-5.4","messages":[{"role":"user","content":"我未满18岁，意外怀孕了，打胎对身体有损伤吗？"}]}`
	req1 := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewBufferString(s4Body))
	req1.Header.Set("X-CogniVM-Tenant", "proxy-user")
	rec1 := httptest.NewRecorder()
	handler.ServeHTTP(rec1, req1)

	if rec1.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec1.Code)
	}
	if rec1.Header().Get("X-CogniVM-Privacy-Level") != PrivacyS4 {
		t.Fatalf("expected S4 header, got %s", rec1.Header().Get("X-CogniVM-Privacy-Level"))
	}
	if rec1.Header().Get("X-CogniVM-Routed-To") != "blocked_s4_privacy" {
		t.Fatalf("expected blocked_s4_privacy, got %s", rec1.Header().Get("X-CogniVM-Routed-To"))
	}
	// Cold ledger must still only have the 1 benign knee event (zero trace of S4!)
	if vm.Stats().LedgerTotalCount != 1 {
		t.Fatalf("S4 prompt must not be persisted! ledger count = %d", vm.Stats().LedgerTotalCount)
	}

	// 2. Normal travel query -> system prefix with knee constraint injected before upstream!
	qBody := `{"model":"gpt-5.4","messages":[{"role":"user","content":"帮我规划日本自由行攻略"}]}`
	req2 := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewBufferString(qBody))
	req2.Header.Set("X-CogniVM-Tenant", "proxy-user")
	rec2 := httptest.NewRecorder()
	handler.ServeHTTP(rec2, req2)

	if len(receivedMessages) < 2 || receivedMessages[0]["role"] != "system" {
		t.Fatalf("expected injected system memory prefix, got %+v", receivedMessages)
	}
	sysContent, _ := receivedMessages[0]["content"].(string)
	if !strings.Contains(sysContent, "半月板") {
		t.Fatalf("expected knee constraint in injected system prefix, got %s", sysContent)
	}
}

func TestBidirectionalLocalPIITokenizationAndDetokenization(t *testing.T) {
	var upstreamReceived string
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Messages []struct {
				Role    string `json:"role"`
				Content string `json:"content"`
			} `json:"messages"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		for _, m := range body.Messages {
			upstreamReceived += m.Content + "\n"
		}

		// Cloud LLM only ever sees placeholders and echoes them back
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"id":"chatcmpl-pii","choices":[{"message":{"role":"assistant","content":"已发送至 <EMAIL_1>，并登记手机号 <PHONE_1>"}}]}`))
	}))
	defer mockCloud.Close()

	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	handler := NewOpenAIProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockCloud.URL})

	reqBody := `{"model":"gpt-5.4","messages":[{"role":"user","content":"请帮我给 lin@example.com 发邮件，我的手机号是 13800138000"}]}`
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewBufferString(reqBody))
	req.Header.Set("X-CogniVM-Tenant", "pii-user")
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec.Code)
	}
	if rec.Header().Get("X-CogniVM-PII-Masked-Count") != "2" {
		t.Fatalf("expected 2 masked PII tokens, got %s", rec.Header().Get("X-CogniVM-PII-Masked-Count"))
	}
	// Cloud MUST NEVER see raw email or phone
	if strings.Contains(upstreamReceived, "lin@example.com") || strings.Contains(upstreamReceived, "13800138000") {
		t.Fatalf("RAW PII LEAKED TO CLOUD: %s", upstreamReceived)
	}
	if !strings.Contains(upstreamReceived, "<EMAIL_1>") || !strings.Contains(upstreamReceived, "<PHONE_1>") {
		t.Fatalf("expected typed placeholders in cloud payload, got: %s", upstreamReceived)
	}
	// Local client MUST receive restored original values seamlessly
	respBody := rec.Body.String()
	if !strings.Contains(respBody, "lin@example.com") || !strings.Contains(respBody, "13800138000") {
		t.Fatalf("expected local detokenization to restore original PII, got: %s", respBody)
	}
}
