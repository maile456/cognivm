package cognivm

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func gzipBytes(t *testing.T, data []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	zw := gzip.NewWriter(&buf)
	if _, err := zw.Write(data); err != nil {
		t.Fatalf("gzip write failed: %v", err)
	}
	if err := zw.Close(); err != nil {
		t.Fatalf("gzip close failed: %v", err)
	}
	return buf.Bytes()
}

// 1. OpenAI /v1/chat/completions with GZIP response + multiline PEM private key JSON safety
func TestOpenAIChatCompletionsGzipAndMultilinePEMJSONSafety(t *testing.T) {
	pemKey := "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQE\n-----END PRIVATE KEY-----"
	var upstreamSaw string

	mockUpstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/chat/completions" {
			t.Errorf("unexpected path: %s", r.URL.Path)
		}
		b, _ := io.ReadAll(r.Body)
		upstreamSaw = string(b)

		// Upstream replies with GZIP-compressed JSON echoing back <PRIVATE_KEY_1>
		replyJSON := `{"id":"cmpl-gz","choices":[{"message":{"role":"assistant","content":"Rotate key:\n<PRIVATE_KEY_1>"}}]}`
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Content-Encoding", "gzip")
		_, _ = w.Write(gzipBytes(t, []byte(replyJSON)))
	}))
	defer mockUpstream.Close()

	engine := NewMultiTenantEngine("gemini-4-v1", 2000)
	handler := NewMultiProtocolProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockUpstream.URL}, "/chat/completions")

	reqPayload, _ := json.Marshal(map[string]any{
		"model": "gpt-4o",
		"messages": []map[string]any{
			{"role": "user", "content": "Help check this key:\n" + pemKey},
		},
	})
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", bytes.NewReader(reqPayload))
	req.Header.Set("X-CogniVM-Tenant", "pem-user")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	if rec.Header().Get("Content-Encoding") != "" {
		t.Fatalf("Content-Encoding header must be stripped after decompression, got %q", rec.Header().Get("Content-Encoding"))
	}
	if strings.Contains(upstreamSaw, "MIIEvQIBADANBgkqhkiG9w0BAQE") {
		t.Fatalf("raw PEM private key leaked to upstream: %s", upstreamSaw)
	}

	// Client response MUST be 100% valid JSON even after restoring multiline PEM key!
	var parsed struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &parsed); err != nil {
		t.Fatalf("restored JSON is invalid (multiline PEM broke JSON syntax!): %v\nbody: %s", err, rec.Body.String())
	}
	if len(parsed.Choices) == 0 || !strings.Contains(parsed.Choices[0].Message.Content, pemKey) {
		t.Fatalf("PEM key was not losslessly restored: %+v", parsed)
	}
}

// 2. OpenAI /v1/responses (Codex CLI) with instructions + input array + cross-chunk SSE detokenization
func TestCodexOpenAIResponsesProtocolAndSSECrossChunk(t *testing.T) {
	var upstreamSaw string
	mockCodex := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/responses" {
			t.Errorf("expected /responses, got %s", r.URL.Path)
		}
		b, _ := io.ReadAll(r.Body)
		upstreamSaw = string(b)

		w.Header().Set("Content-Type", "text/event-stream")
		flusher := w.(http.Flusher)
		// Split <SECRET_1> and <DB_URI_1> right across SSE flush boundaries!
		chunks := []string{
			"event: response.output_text.delta\ndata: {\"delta\":\"Check <SEC",
			"RET_1> and <DB_U",
			"RI_1> now\"}\n\n",
		}
		for _, c := range chunks {
			_, _ = w.Write([]byte(c))
			flusher.Flush()
		}
	}))
	defer mockCodex.Close()

	engine := NewMultiTenantEngine("gpt-5-codex", 2000)
	vm := engine.GetOrCreate("codex-dev")
	vm.Ingest(IngestRequest{Content: "后端接口协议全面换成 gRPC。", ImmediateConfirm: true})

	handler := NewMultiProtocolProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockCodex.URL}, "/responses")

	codexReq := map[string]any{
		"model":        "gpt-5-codex",
		"instructions": "You are Codex CLI.",
		"stream":       true,
		"input": []map[string]any{
			{
				"role": "user",
				"content": []map[string]any{
					{
						"type": "input_text",
						"text": "帮我修一下 gRPC 服务连接：STRIPE_SECRET=rk_live_99a8b7c6d5e4f3a2b1c0 DATABASE_URL=postgres://dev:Pass99!@10.20.30.40:5432/db",
					},
				},
			},
		},
	}
	raw, _ := json.Marshal(codexReq)
	req := httptest.NewRequest(http.MethodPost, "/v1/responses", bytes.NewReader(raw))
	req.Header.Set("X-CogniVM-Tenant", "codex-dev")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec.Code)
	}
	// Verify zero raw secrets sent to Codex upstream, AND memory was injected into "instructions"
	if strings.Contains(upstreamSaw, "rk_live_99a8b7c6d5e4f3a2b1c0") || strings.Contains(upstreamSaw, "Pass99!") {
		t.Fatalf("Codex /v1/responses leaked secrets: %s", upstreamSaw)
	}
	if !strings.Contains(upstreamSaw, "gRPC") {
		t.Fatalf("expected user memory injected into /v1/responses instructions: %s", upstreamSaw)
	}
	// Verify cross-chunk SSE stream restored both secrets cleanly
	out := rec.Body.String()
	if !strings.Contains(out, "rk_live_99a8b7c6d5e4f3a2b1c0") || !strings.Contains(out, "postgres://dev:Pass99!@10.20.30.40:5432/db") {
		t.Fatalf("Codex SSE cross-chunk detokenization failed:\n%s", out)
	}
}

// 3. Anthropic /v1/messages (Claude Code) with x-api-key/anthropic-version forwarding,
//    recursive system + tool_use.input masking, and GZIP-compressed SSE streaming detokenization!
func TestClaudeCodeAnthropicMessagesProtocolHeadersAndGzipSSE(t *testing.T) {
	var upstreamSaw string
	var gotAPIKey, gotVersion, gotBeta string

	mockAnthropic := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/messages" {
			t.Errorf("expected /messages, got %s", r.URL.Path)
		}
		gotAPIKey = r.Header.Get("x-api-key")
		gotVersion = r.Header.Get("anthropic-version")
		gotBeta = r.Header.Get("anthropic-beta")
		b, _ := io.ReadAll(r.Body)
		upstreamSaw = string(b)

		// Return GZIP-compressed Anthropic SSE stream
		sse := "event: content_block_delta\ndata: {\"type\":\"content_block_delta\",\"delta\":{\"type\":\"text_delta\",\"text\":\"Fixed webhook <WEBHOOK_1> and token <AUTH_TOKEN_1>\"}}\n\n"
		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Content-Encoding", "gzip")
		_, _ = w.Write(gzipBytes(t, []byte(sse)))
	}))
	defer mockAnthropic.Close()

	engine := NewMultiTenantEngine("claude-4-sonnet", 2000)
	handler := NewMultiProtocolProxyHandler(engine, OpenAIProxyConfig{UpstreamURL: mockAnthropic.URL}, "/messages")

	claudeReq := map[string]any{
		"model":      "claude-sonnet-4-20250514",
		"max_tokens": 1024,
		"stream":     true,
		"system": []map[string]any{
			{"type": "text", "text": "You are Claude Code."},
		},
		"messages": []map[string]any{
			{
				"role": "assistant",
				"content": []map[string]any{
					{
						"type": "tool_use",
						"id":   "toolu_01",
						"name": "bash",
						"input": map[string]any{
							"command": `curl -H "Authorization: Bearer claude_live_token_99887766" https://open.feishu.cn/open-apis/bot/v2/hook/9a8b7c6d-1234-5678-90ab-cdef12345678`,
						},
					},
				},
			},
			{
				"role": "user",
				"content": []map[string]any{
					{"type": "tool_result", "tool_use_id": "toolu_01", "content": "HTTP 200 OK"},
				},
			},
		},
	}
	raw, _ := json.Marshal(claudeReq)
	req := httptest.NewRequest(http.MethodPost, "/v1/messages", bytes.NewReader(raw))
	req.Header.Set("x-api-key", "sk-ant-test-key")
	req.Header.Set("anthropic-version", "2023-06-01")
	req.Header.Set("anthropic-beta", "prompt-caching-2024-07-31")
	req.Header.Set("X-CogniVM-Tenant", "claude-dev")
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	// Verify all Anthropic headers forwarded faithfully
	if gotAPIKey != "sk-ant-test-key" || gotVersion != "2023-06-01" || gotBeta != "prompt-caching-2024-07-31" {
		t.Fatalf("Anthropic headers not forwarded: key=%q ver=%q beta=%q", gotAPIKey, gotVersion, gotBeta)
	}
	// Verify nested tool_use.input secrets never leaked to Anthropic
	if strings.Contains(upstreamSaw, "claude_live_token_99887766") || strings.Contains(upstreamSaw, "9a8b7c6d-1234-5678-90ab-cdef12345678") {
		t.Fatalf("Anthropic tool_use.input leaked secrets: %s", upstreamSaw)
	}
	// Verify GZIP-compressed SSE stream was decompressed & detokenized cleanly
	out := rec.Body.String()
	if !strings.Contains(out, "claude_live_token_99887766") || !strings.Contains(out, "9a8b7c6d-1234-5678-90ab-cdef12345678") {
		t.Fatalf("Anthropic GZIP SSE detokenization failed:\n%s", out)
	}
}

// 4. --offline-audit Zero-Trust Verification: MUST send 0 bytes to upstream even when UpstreamURL is set
func TestOfflineAuditZeroBytesOutboundAndDiffProof(t *testing.T) {
	outboundHits := 0
	mockCloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		outboundHits++
		w.WriteHeader(http.StatusOK)
	}))
	defer mockCloud.Close()

	engine := NewMultiTenantEngine("gpt-4o", 2000)
	handler := NewMultiProtocolProxyHandler(engine, OpenAIProxyConfig{
		UpstreamURL:  mockCloud.URL,
		OfflineAudit: true,
		ShowDiff:     true,
	}, "/chat/completions")

	body := `{"model":"gpt-4o","messages":[{"role":"user","content":"OPENAI_API_KEY=sk-proj-audit1234567890abcdef"}]}`
	req := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(body))
	rec := httptest.NewRecorder()
	handler(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200 in offline-audit, got %d", rec.Code)
	}
	if outboundHits != 0 {
		t.Fatalf("offline-audit violated zero-outbound guarantee: dialed upstream %d time(s)!", outboundHits)
	}
	if rec.Header().Get("X-CogniVM-Routing-Target") != "offline_audit_0_bytes_sent" {
		t.Fatalf("unexpected routing header: %s", rec.Header().Get("X-CogniVM-Routing-Target"))
	}
	if strings.Contains(rec.Body.String(), "sk-proj-audit1234567890abcdef") {
		t.Fatalf("raw secret leaked in offline-audit sanitized preview: %s", rec.Body.String())
	}
	if !strings.Contains(rec.Body.String(), "<SECRET_1>") {
		t.Fatalf("expected <SECRET_1> placeholder in offline-audit preview: %s", rec.Body.String())
	}
}
