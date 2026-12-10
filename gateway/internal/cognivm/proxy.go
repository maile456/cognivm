package cognivm

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const maxProxyBodyBytes = 4 << 20 // 4 MiB request body guard against OOM DoS

// OpenAIProxyConfig configures the non-bypassable OpenAI-Compatible Privacy Proxy.
type OpenAIProxyConfig struct {
	UpstreamURL   string // Cloud LLM base URL (e.g. "https://api.openai.com/v1")
	LocalLLMURL   string // Hybrid Local-Cloud physical hijack URL for S3/S4 privacy (e.g. "http://127.0.0.1:11434/v1")
	LocalLLMModel string // Optional model override when hijacking S3/S4 traffic to local LLM
	Local7B       *Local7BConfig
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

// tokenizeMessageInPlace recursively masks explicit PII in string content,
// OpenAI multimodal content arrays ([{"type":"text","text":"..."}]), and tool_calls arguments.
func tokenizeMessageInPlace(msg map[string]any, vault *PIIVault) int {
	if vault == nil {
		return 0
	}
	masked := 0
	switch c := msg["content"].(type) {
	case string:
		sanitized, n := vault.Tokenize(c)
		msg["content"] = sanitized
		masked += n
	case []any:
		for _, item := range c {
			if m, ok := item.(map[string]any); ok {
				if t, ok := m["text"].(string); ok {
					sanitized, n := vault.Tokenize(t)
					m["text"] = sanitized
					masked += n
				}
			}
		}
	}
	if rawCalls, ok := msg["tool_calls"].([]any); ok {
		for _, tc := range rawCalls {
			if m, ok := tc.(map[string]any); ok {
				if fn, ok := m["function"].(map[string]any); ok {
					if args, ok := fn["arguments"].(string); ok {
						sanitized, n := vault.Tokenize(args)
						fn["arguments"] = sanitized
						masked += n
					}
				}
			}
		}
	}
	return masked
}

// isBlockedSSRFTarget rejects cloud instance metadata endpoints (e.g. 169.254.169.254)
// and non-HTTP(S) schemes when a client supplies an override upstream URL.
func isBlockedSSRFTarget(rawURL string) bool {
	u, err := url.Parse(rawURL)
	if err != nil {
		return true
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return true
	}
	host := strings.ToLower(u.Hostname())
	if host == "" || host == "169.254.169.254" || host == "metadata.google.internal" || strings.HasPrefix(host, "169.254.") {
		return true
	}
	return false
}

// NewOpenAIProxyHandler returns an http.HandlerFunc for POST /v1/chat/completions.
// Every request deterministically passes through:
//  1. SPCS v1.0 Semantic Privacy Gate
//  2. Anti-Social-Death Recall + TTL Gate
//  3. Hybrid Local-Cloud Physical Hijack (routes S3/S4 strictly to Local LLM if configured)
//  4. Bidirectional Local PII Vault Tokenization (string + multimodal + tool_calls) &
//     Chunk-Boundary-Safe SSE Stream Detokenization.
func NewOpenAIProxyHandler(engine *MultiTenantEngine, cfg OpenAIProxyConfig) http.HandlerFunc {
	httpClient := &http.Client{Timeout: 120 * time.Second}

	return func(w http.ResponseWriter, r *http.Request) {
		reqStart := time.Now()
		r.Body = http.MaxBytesReader(w, r.Body, maxProxyBodyBytes)
		rawBody, err := io.ReadAll(r.Body)
		if err != nil {
			http.Error(w, `{"error":"request body too large or unreadable"}`, http.StatusRequestEntityTooLarge)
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

		// Preserve FULL OpenAI message objects (including tool_calls, tool_call_id, name, multimodal arrays!)
		var rawMsgMaps []map[string]any
		if rawMsgs, ok := reqMap["messages"].([]any); ok {
			rawMsgMaps = make([]map[string]any, 0, len(rawMsgs))
			for _, item := range rawMsgs {
				if m, ok := item.(map[string]any); ok {
					rawMsgMaps = append(rawMsgMaps, m)
				}
			}
		}

		latestUserMsg := ""
		for i := len(rawMsgMaps) - 1; i >= 0; i-- {
			if role, _ := rawMsgMaps[i]["role"].(string); role == "user" {
				latestUserMsg = extractTextContent(rawMsgMaps[i]["content"])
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
			// 2. Deterministic Hot-Path Recall + Anti-Social-Death Exposure & TTL Gate
			recallBundle = vm.Recall(RecallRequest{
				Query:           latestUserMsg,
				ExposureContext: exposureCtx,
			})
		}

		// Attach transparent privacy & memory audit headers
		privLevel := PrivacyS0
		if ingestRes.Privacy != nil {
			privLevel = ingestRes.Privacy.Level
			w.Header().Set("X-CogniVM-Privacy-Level", ingestRes.Privacy.Level)
			w.Header().Set("X-CogniVM-Privacy-Action", ingestRes.Privacy.Action)
		}
		w.Header().Set("X-CogniVM-Routed-To", ingestRes.RoutedTo)
		w.Header().Set("X-CogniVM-Suppressed-Count", strconv.Itoa(recallBundle.SuppressedByPrivacyCount))

		// Inject clean memory prefix into system messages while preserving all original message fields
		finalMsgs := make([]map[string]any, 0, len(rawMsgMaps)+1)
		if recallBundle.RenderedPrefix != "" {
			finalMsgs = append(finalMsgs, map[string]any{
				"role":    "system",
				"content": "You are a helpful personal AI assistant. Apply the following privacy-governed user memory where relevant:\n\n" + recallBundle.RenderedPrefix,
			})
		}
		finalMsgs = append(finalMsgs, rawMsgMaps...)

		// 3. Hybrid Local-Cloud Physical Routing:
		// If SPCS detects S3/S4 critical semantic privacy and a local on-device LLM is configured,
		// physically hijack this turn to the local LLM so ZERO bytes of sensitive content ever reach the cloud!
		localUpstream := strings.TrimRight(r.Header.Get("X-CogniVM-Local-Upstream"), "/")
		if localUpstream == "" {
			localUpstream = strings.TrimRight(cfg.LocalLLMURL, "/")
		}
		cloudUpstream := strings.TrimRight(r.Header.Get("X-CogniVM-Upstream"), "/")
		if cloudUpstream == "" {
			cloudUpstream = strings.TrimRight(cfg.UpstreamURL, "/")
		}

		routedToLocal := false
		upstream := cloudUpstream
		routingTarget := "cloud_llm"

		if (privLevel == PrivacyS4 || privLevel == PrivacyS3) && localUpstream != "" {
			upstream = localUpstream
			routedToLocal = true
			routingTarget = "local_private_llm"
			if cfg.LocalLLMModel != "" {
				reqMap["model"] = cfg.LocalLLMModel
			}
		}

		// 4. Bidirectional Local PII Vault Tokenization (MemPrivacy-style)
		// Applied whenever forwarding to cloud LLM (skipped on local_private_llm since data never leaves device)
		piiMaskEnabled := !routedToLocal && !strings.EqualFold(r.Header.Get("X-CogniVM-PII-Mask"), "false")
		maskedCount := 0
		if piiMaskEnabled && vm.piiVault != nil {
			for i := range finalMsgs {
				maskedCount += tokenizeMessageInPlace(finalMsgs[i], vm.piiVault)
			}
		}
		w.Header().Set("X-CogniVM-PII-Masked-Count", strconv.Itoa(maskedCount))
		reqMap["messages"] = finalMsgs

		// Dry-run / local test mode when no upstream LLM URL is configured
		if upstream == "" {
			w.Header().Set("X-CogniVM-Routing-Target", "dry_run")
			modelName, _ := reqMap["model"].(string)
			if modelName == "" {
				modelName = "cognivm-dry-run"
			}
			privNotice := "No privacy risk detected."
			if ingestRes.Privacy != nil {
				privNotice = ingestRes.Privacy.UserNotice
			}
			reply := fmt.Sprintf(
				"[CogniVM Proxy Dry-Run — configure -upstream-url or X-CogniVM-Upstream to forward to a real LLM]\n"+
					"• Privacy Level: %s (%s)\n• Routed To: %s\n• Suppressed by Exposure Gate: %d\n• Injected Prefix:\n%s",
				privLevel, privNotice, ingestRes.RoutedTo, recallBundle.SuppressedByPrivacyCount, recallBundle.RenderedPrefix,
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

		if isBlockedSSRFTarget(upstream) {
			http.Error(w, `{"error":"blocked upstream URL (SSRF policy)"}`, http.StatusForbidden)
			return
		}
		w.Header().Set("X-CogniVM-Routing-Target", routingTarget)

		// Live Firewall Monitor & Daily Shield Telemetry
		defer func() {
			ms := time.Since(reqStart).Milliseconds()
			st := vm.Stats()
			fullHistoryEst := int64(st.LedgerActiveCount) * 85
			injectedEst := int64(EstimateTokens(recallBundle.RenderedPrefix))
			savedTok := fullHistoryEst - injectedEst
			if savedTok < 0 {
				savedTok = 0
			}
			action := "PASSED"
			detail := "clean"
			if routedToLocal {
				action = "HIJACKED"
				detail = "private turn routed to local LLM"
			} else if maskedCount > 0 {
				action = "MASKED"
				detail = fmt.Sprintf("masked %d secret/PII item(s)", maskedCount)
			} else if recallBundle.SuppressedByPrivacyCount > 0 {
				action = "HIDDEN"
				detail = fmt.Sprintf("suppressed %d memories (%s)", recallBundle.SuppressedByPrivacyCount, exposureCtx)
			}
			snap := engine.Shield().Record(action, detail, maskedCount, routedToLocal, recallBundle.SuppressedByPrivacyCount, savedTok)

			switch {
			case routedToLocal:
				log.Printf("🔒 HIJACKED [%s] -> 🏠 local_private_llm (%dms, 0 bytes to cloud) | 今日已拦截 %d 次密钥/隐私外泄 · 累计省下 %d Tokens",
					privLevel, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			case maskedCount > 0:
				log.Printf("🛡️ 挡枪成功！拦截 %d 项密钥/PII -> ☁️ %s (%dms) -> ✅ 本地已还原 | 今日已拦截 %d 次外泄 · 累计省下 %d Tokens",
					maskedCount, routingTarget, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			case recallBundle.SuppressedByPrivacyCount > 0:
				log.Printf("📺 HIDDEN   %d 条私密记忆已隐藏 (%s) -> ☁️ %s (%dms) | 今日累计省下 %d Tokens",
					recallBundle.SuppressedByPrivacyCount, exposureCtx, routingTarget, ms, snap.TokensSavedTotal)
			default:
				log.Printf("✅ PASSED   [%s] -> ☁️ %s (%dms) | 今日已拦截 %d 次外泄 · 累计省下 %d Tokens",
					privLevel, routingTarget, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			}
		}()

		// Forward enriched payload to selected upstream OpenAI-compatible LLM (supports SSE streaming!)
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
		if !routedToLocal {
			if auth := r.Header.Get("Authorization"); auth != "" {
				upReq.Header.Set("Authorization", auth)
			}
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

		// 5. Local Detokenization: restore <EMAIL_1>, <PHONE_1>, etc. on the way back!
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

		// Chunk-boundary-safe SSE streaming detokenization (handles "<EM" + "AIL_1>" across chunks!)
		flusher, canFlush := w.(http.Flusher)
		var streamDetok *StreamDetokenizer
		if piiMaskEnabled && vm.piiVault != nil {
			streamDetok = NewStreamDetokenizer(vm.piiVault)
		}
		buf := make([]byte, 4096)
		for {
			n, readErr := upResp.Body.Read(buf)
			if n > 0 {
				chunk := string(buf[:n])
				if streamDetok != nil {
					chunk = streamDetok.Feed(chunk)
				}
				if chunk != "" {
					_, _ = w.Write([]byte(chunk))
					if canFlush {
						flusher.Flush()
					}
				}
			}
			if readErr != nil {
				break
			}
		}
		if streamDetok != nil {
			if rem := streamDetok.Flush(); rem != "" {
				_, _ = w.Write([]byte(rem))
				if canFlush {
					flusher.Flush()
				}
			}
		}
	}
}
