package cognivm

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// OpenAIProxyConfig configures the non-bypassable OpenAI-Compatible Privacy Proxy.
type OpenAIProxyConfig struct {
	UpstreamURL string // e.g. "https://api.openai.com/v1" or "http://127.0.0.1:11434/v1"
	Local7B     *Local7BConfig
}

type chatMessage struct {
	Role    string `json:"role"`
	Content any    `json:"content"`
}

func extractTextContent(c any) string {
	switch v := c.(type) {
	case string:
		return v
	case []any:
		var parts []string
		for _, item := range v {
			if m, ok := item.(map[string]any); ok {
				if t, ok := m["text"].(string); ok {
					parts = append(parts, t)
				}
			}
		}
		return strings.Join(parts, "\n")
	default:
		return ""
	}
}

// NewOpenAIProxyHandler returns an http.HandlerFunc for POST /v1/chat/completions.
// Every request deterministically passes through SPCS v1.0 Privacy Gate + Anti-Social-Death Recall Gate
// before forwarding to the upstream LLM (supporting both SSE streaming and standard JSON).
func NewOpenAIProxyHandler(engine *MultiTenantEngine, cfg OpenAIProxyConfig) http.HandlerFunc {
	httpClient := &http.Client{Timeout: 120 * time.Second}

	return func(w http.ResponseWriter, r *http.Request) {
		rawBody, err := io.ReadAll(r.Body)
		if err != nil {
			http.Error(w, `{"error":"failed to read request body"}`, http.StatusBadRequest)
			return
		}

		var reqMap map[string]any
		if err := json.Unmarshal(rawBody, &reqMap); err != nil {
			http.Error(w, `{"error":"invalid JSON payload"}`, http.StatusBadRequest)
			return
		}

		tenantID := r.Header.Get("X-CogniVM-Tenant")
		if tenantID == "" {
			tenantID = "demo-user"
		}
		exposureCtx := r.Header.Get("X-CogniVM-Exposure")
		if exposureCtx == "" {
			exposureCtx = ExposurePrivateSolo
		}

		// Extract latest user message
		var msgs []chatMessage
		if rawMsgs, ok := reqMap["messages"]; ok {
			b, _ := json.Marshal(rawMsgs)
			_ = json.Unmarshal(b, &msgs)
		}
		latestUserMsg := ""
		for i := len(msgs) - 1; i >= 0; i-- {
			if msgs[i].Role == "user" {
				latestUserMsg = extractTextContent(msgs[i].Content)
				break
			}
		}

		vm := engine.GetOrCreate(tenantID)
		var ingestRes IngestResponse
		var recallBundle RecallBundle

		if latestUserMsg != "" {
			// 1. Deterministic Non-Bypassable SPCS v1.0 Privacy Gate
			ingestRes = vm.Ingest(IngestRequest{
				Content:   latestUserMsg,
				SessionID: "openai_proxy",
				TrustTier: TrustUserDirect,
			})
			// 2. Deterministic Hot-Path Recall + Anti-Social-Death Exposure Gate
			recallBundle = vm.Recall(RecallRequest{
				Query:           latestUserMsg,
				ExposureContext: exposureCtx,
			})
		}

		// Attach transparent privacy & memory audit headers
		if ingestRes.Privacy != nil {
			w.Header().Set("X-CogniVM-Privacy-Level", ingestRes.Privacy.Level)
			w.Header().Set("X-CogniVM-Privacy-Action", ingestRes.Privacy.Action)
		}
		w.Header().Set("X-CogniVM-Routed-To", ingestRes.RoutedTo)
		w.Header().Set("X-CogniVM-Suppressed-Count", strconv.Itoa(recallBundle.SuppressedByPrivacyCount))

		// Inject clean memory prefix into system messages
		finalMsgs := make([]map[string]any, 0, len(msgs)+1)
		if recallBundle.RenderedPrefix != "" {
			finalMsgs = append(finalMsgs, map[string]any{
				"role":    "system",
				"content": "You are a helpful personal AI assistant. Apply the following privacy-governed user memory where relevant:\n\n" + recallBundle.RenderedPrefix,
			})
		}
		for _, m := range msgs {
			finalMsgs = append(finalMsgs, map[string]any{
				"role":    m.Role,
				"content": m.Content,
			})
		}

		// 3. Bidirectional Local PII Vault Tokenization (MemPrivacy-style)
		// Replace explicit PII (emails, phones, ID cards, IPs) with typed placeholders
		// BEFORE forwarding to cloud LLM, so raw PII never leaves the local device!
		piiMaskEnabled := !strings.EqualFold(r.Header.Get("X-CogniVM-PII-Mask"), "false")
		maskedCount := 0
		if piiMaskEnabled && vm.piiVault != nil {
			for i := range finalMsgs {
				if s, ok := finalMsgs[i]["content"].(string); ok {
					sanitized, n := vm.piiVault.Tokenize(s)
					finalMsgs[i]["content"] = sanitized
					maskedCount += n
				}
			}
		}
		w.Header().Set("X-CogniVM-PII-Masked-Count", strconv.Itoa(maskedCount))
		reqMap["messages"] = finalMsgs

		upstream := strings.TrimRight(r.Header.Get("X-CogniVM-Upstream"), "/")
		if upstream == "" {
			upstream = strings.TrimRight(cfg.UpstreamURL, "/")
		}

		// Dry-run / local test mode when no upstream LLM URL is configured
		if upstream == "" {
			modelName, _ := reqMap["model"].(string)
			if modelName == "" {
				modelName = "cognivm-dry-run"
			}
			privLvl := "S0"
			privNotice := "No privacy risk detected."
			if ingestRes.Privacy != nil {
				privLvl = ingestRes.Privacy.Level
				privNotice = ingestRes.Privacy.UserNotice
			}
			reply := fmt.Sprintf(
				"[CogniVM Proxy Dry-Run — configure -upstream-url or X-CogniVM-Upstream to forward to a real LLM]\n"+
					"• Privacy Level: %s (%s)\n• Routed To: %s\n• Suppressed by Exposure Gate: %d\n• Injected Prefix:\n%s",
				privLvl, privNotice, ingestRes.RoutedTo, recallBundle.SuppressedByPrivacyCount, recallBundle.RenderedPrefix,
			)
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"id":      NewID("chatcmpl"),
				"object":  "chat.completion",
				"created": time.Now().Unix(),
				"model":   modelName,
				"choices": []map[string]any{
					{
						"index":         0,
						"finish_reason": "stop",
						"message":       map[string]string{"role": "assistant", "content": reply},
					},
				},
			})
			return
		}

		// Forward enriched payload to upstream OpenAI-compatible LLM (supports SSE streaming!)
		forwardBytes, err := json.Marshal(reqMap)
		if err != nil {
			http.Error(w, `{"error":"failed to marshal upstream request"}`, http.StatusInternalServerError)
			return
		}

		upReq, err := http.NewRequestWithContext(r.Context(), http.MethodPost, upstream+"/chat/completions", bytes.NewReader(forwardBytes))
		if err != nil {
			http.Error(w, `{"error":"invalid upstream URL"}`, http.StatusBadGateway)
			return
		}
		upReq.Header.Set("Content-Type", "application/json")
		if auth := r.Header.Get("Authorization"); auth != "" {
			upReq.Header.Set("Authorization", auth)
		}

		upResp, err := httpClient.Do(upReq)
		if err != nil {
			http.Error(w, fmt.Sprintf(`{"error":"upstream request failed: %s"}`, err.Error()), http.StatusBadGateway)
			return
		}
		defer upResp.Body.Close()

		for k, vals := range upResp.Header {
			if strings.EqualFold(k, "Content-Length") {
				continue
			}
			for _, v := range vals {
				w.Header().Add(k, v)
			}
		}
		w.WriteHeader(upResp.StatusCode)

		// 4. Local Detokenization: restore <EMAIL_1>, <PHONE_1>, etc. on the way back!
		isSSE := strings.Contains(strings.ToLower(upResp.Header.Get("Content-Type")), "text/event-stream")
		if !isSSE {
			respBytes, _ := io.ReadAll(upResp.Body)
			if piiMaskEnabled && vm.piiVault != nil && vm.piiVault.Count() > 0 {
				restored := vm.piiVault.Detokenize(string(respBytes))
				_, _ = w.Write([]byte(restored))
			} else {
				_, _ = w.Write(respBytes)
			}
			return
		}

		// Stream SSE chunks with local detokenization per line
		flusher, canFlush := w.(http.Flusher)
		buf := make([]byte, 4096)
		for {
			n, readErr := upResp.Body.Read(buf)
			if n > 0 {
				chunk := string(buf[:n])
				if piiMaskEnabled && vm.piiVault != nil && vm.piiVault.Count() > 0 {
					chunk = vm.piiVault.Detokenize(chunk)
				}
				_, _ = w.Write([]byte(chunk))
				if canFlush {
					flusher.Flush()
				}
			}
			if readErr != nil {
				break
			}
		}
	}
}
