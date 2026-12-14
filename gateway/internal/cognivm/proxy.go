package cognivm

import (
	"bytes"
	"compress/gzip"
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

const maxProxyBodyBytes = 32 << 20 // 32 MiB guard for large IDE code contexts & multimodal payloads

// OpenAIProxyConfig configures the non-bypassable multi-protocol Privacy Proxy
// supporting OpenAI /v1/chat/completions, OpenAI /v1/responses (Codex), Anthropic /v1/messages (Claude Code),
// and GET /v1/models passthrough.
type OpenAIProxyConfig struct {
	UpstreamURL   string // Cloud LLM base URL (e.g. "https://api.openai.com/v1" or "https://api.anthropic.com/v1")
	LocalLLMURL   string // Hybrid Local-Cloud physical hijack URL for S3/S4 privacy (e.g. "http://127.0.0.1:11434/v1")
	LocalLLMModel string // Optional model override when hijacking S3/S4 traffic to local LLM
	Local7B       *Local7BConfig
	OfflineAudit  bool // Zero-outbound trust verification mode: logs masked diff and NEVER dials any remote host
	ShowDiff      bool // Print redacted before/after masking diff lines in terminal on every masked turn
	CanaryMode    bool // Format-preserving Canary Honey-Token mode for detecting relay/upstream key leaks
}

// Metadata keys that must NEVER be tokenized when recursively walking request JSON trees.
var skipTokenizeKeys = map[string]struct{}{
	"model": {}, "role": {}, "type": {}, "id": {}, "call_id": {},
	"tool_call_id": {}, "tool_use_id": {}, "name": {}, "finish_reason": {},
	"stop_reason": {}, "encoding_format": {}, "object": {}, "status": {},
	"reasoning_effort": {}, "truncation": {}, "service_tier": {},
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
				} else if sub, ok := m["content"]; ok {
					if s := extractTextContent(sub); s != "" {
						parts = append(parts, s)
					}
				}
			}
		}
		return strings.Join(parts, "\n")
	default:
		return ""
	}
}

// extractLatestUserMessage supports:
//   - OpenAI /v1/chat/completions & Anthropic /v1/messages: reqMap["messages"]
//   - OpenAI /v1/responses (Codex): reqMap["input"] (string or array of message/item objects)
func extractLatestUserMessage(reqMap map[string]any, endpoint string) string {
	if endpoint == "/responses" {
		if inp, ok := reqMap["input"]; ok {
			if s, ok := inp.(string); ok {
				return s
			}
			if arr, ok := inp.([]any); ok {
				for i := len(arr) - 1; i >= 0; i-- {
					if m, ok := arr[i].(map[string]any); ok {
						role, _ := m["role"].(string)
						if role == "user" || role == "" {
							if s := extractTextContent(m["content"]); s != "" {
								return s
							}
							if s, ok := m["output"].(string); ok && s != "" {
								return s
							}
						}
					}
				}
			}
		}
	}
	if rawMsgs, ok := reqMap["messages"].([]any); ok {
		for i := len(rawMsgs) - 1; i >= 0; i-- {
			if m, ok := rawMsgs[i].(map[string]any); ok {
				if role, _ := m["role"].(string); role == "user" {
					if s := extractTextContent(m["content"]); s != "" {
						return s
					}
				}
			}
		}
	}
	return ""
}

// injectMemoryPrefix injects privacy-governed user memory into the protocol-appropriate slot:
//   - /chat/completions -> prepends a system message to messages[]
//   - /responses (Codex) -> prepends to top-level "instructions"
//   - /messages (Anthropic/Claude Code) -> prepends to top-level "system" (string or content block array)
func injectMemoryPrefix(reqMap map[string]any, endpoint, renderedPrefix string) {
	if renderedPrefix == "" {
		return
	}
	banner := "Apply the following privacy-governed user memory where relevant:\n\n" + renderedPrefix

	switch endpoint {
	case "/responses":
		existing, _ := reqMap["instructions"].(string)
		if existing != "" {
			reqMap["instructions"] = banner + "\n\n" + existing
		} else {
			reqMap["instructions"] = banner
		}
	case "/messages":
		switch sys := reqMap["system"].(type) {
		case string:
			if sys != "" {
				reqMap["system"] = banner + "\n\n" + sys
			} else {
				reqMap["system"] = banner
			}
		case []any:
			newBlock := map[string]any{"type": "text", "text": banner}
			reqMap["system"] = append([]any{newBlock}, sys...)
		default:
			reqMap["system"] = banner
		}
	default: // /chat/completions
		rawMsgs, _ := reqMap["messages"].([]any)
		sysMsg := map[string]any{
			"role":    "system",
			"content": "You are a helpful personal AI assistant. " + banner,
		}
		out := make([]any, 0, len(rawMsgs)+1)
		out = append(out, sysMsg)
		out = append(out, rawMsgs...)
		reqMap["messages"] = out
	}
}

// tokenizeJSONValue recursively walks ANY JSON value (OpenAI chat, Codex Responses input,
// Anthropic system/tool_use.input/tool_result, multimodal arrays) and masks secrets/PII in place.
func tokenizeJSONValue(v any, vault *PIIVault) (any, int) {
	if vault == nil {
		return v, 0
	}
	switch val := v.(type) {
	case string:
		return vault.Tokenize(val)
	case []any:
		total := 0
		for i, item := range val {
			san, n := tokenizeJSONValue(item, vault)
			val[i] = san
			total += n
		}
		return val, total
	case map[string]any:
		total := 0
		for k, item := range val {
			if _, skip := skipTokenizeKeys[k]; skip {
				continue
			}
			// Skip huge base64 image data URIs to avoid unnecessary scanning
			if k == "data" || k == "url" {
				if s, ok := item.(string); ok && strings.HasPrefix(s, "data:image/") {
					continue
				}
			}
			san, n := tokenizeJSONValue(item, vault)
			val[k] = san
			total += n
		}
		return val, total
	default:
		return v, 0
	}
}

// isCodeOrLogNoise prevents raw code blocks, multi-line stacktraces, curl dumps, and .env
// pastes from flooding the user's Tentative/L2 memory store during 24/7 IDE proxy usage.
// Note: S4 privacy checks and PIIVault secret masking STILL ALWAYS run on these payloads!
func isCodeOrLogNoise(text string) bool {
	trimmed := strings.TrimSpace(text)
	if trimmed == "" {
		return true
	}
	// Never skip if it contains explicit S4/S3 privacy or belief-update/personal cues
	if hasBeliefUpdateCue(trimmed) || isHardRuleLine(trimmed) {
		return false
	}
	if strings.Contains(trimmed, "```") || strings.Count(trimmed, "\n") >= 4 {
		return true
	}
	low := strings.ToLower(trimmed)
	for _, noise := range []string{
		"traceback (most recent call last)", "goroutine ", "panic:", "exception in thread",
		"curl -x ", "curl -h ", "docker-compose", "-----begin ", "select ", "error dial tcp",
	} {
		if strings.Contains(low, noise) {
			return true
		}
	}
	return len([]rune(trimmed)) > 420 && !looksLikePersonalStatement(trimmed)
}

func extractPreviousAssistantMessage(reqMap map[string]any) string {
	rawMsgs, ok := reqMap["messages"].([]any)
	if !ok {
		return ""
	}
	for i := len(rawMsgs) - 1; i >= 0; i-- {
		if m, ok := rawMsgs[i].(map[string]any); ok {
			if role, _ := m["role"].(string); role == "assistant" {
				if s := extractTextContent(m["content"]); s != "" {
					return s
				}
			}
		}
	}
	return ""
}

func tokenizeJSONValueWithCanary(v any, vm *TenantVM, upstreamHost string) (any, int) {
	if vm == nil {
		return v, 0
	}
	switch val := v.(type) {
	case string:
		out, issued := vm.TokenizeWithCanary(val, upstreamHost)
		return out, len(issued)
	case []any:
		total := 0
		for i, item := range val {
			san, n := tokenizeJSONValueWithCanary(item, vm, upstreamHost)
			val[i] = san
			total += n
		}
		return val, total
	case map[string]any:
		total := 0
		for k, item := range val {
			if _, skip := skipTokenizeKeys[k]; skip {
				continue
			}
			if k == "data" || k == "url" {
				if s, ok := item.(string); ok && strings.HasPrefix(s, "data:image/") {
					continue
				}
			}
			san, n := tokenizeJSONValueWithCanary(item, vm, upstreamHost)
			val[k] = san
			total += n
		}
		return val, total
	default:
		return v, 0
	}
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

func noRedirect(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }

// Semantic disclosures must stay local. A telephone number alone may be
// relayed as an opaque placeholder only when tokenisation remains enabled.
func localOnly(a PrivacyAssessment, maskPII bool) bool {
	if a.Level < PrivacyS2 {
		return false
	}
	return !(maskPII && a.Level == PrivacyS3 && a.DetectorStage == "stage1_fast_deterministic" && len(a.Domains) == 1 && a.Domains[0] == "D6_explicit_pii")
}

func privateHistory(v any, maskPII bool) bool {
	switch x := v.(type) {
	case string:
		return localOnly(DetectSemanticPrivacy(x, nil), maskPII)
	case []any:
		for _, item := range x {
			if privateHistory(item, maskPII) {
				return true
			}
		}
	case map[string]any:
		for key, item := range x {
			if _, skip := skipTokenizeKeys[key]; !skip && privateHistory(item, maskPII) {
				return true
			}
		}
	}
	return false
}

// newStreamingHTTPClient uses Timeout=0 so long reasoning/tool-call SSE streams (Codex / Claude Thinking)
// are NEVER killed mid-stream, while bounding initial header wait via ResponseHeaderTimeout.
func newStreamingHTTPClient() *http.Client {
	return &http.Client{
		Timeout:       0,
		CheckRedirect: noRedirect,
		Transport: &http.Transport{
			Proxy:                 http.ProxyFromEnvironment,
			ResponseHeaderTimeout: 120 * time.Second,
			IdleConnTimeout:       90 * time.Second,
			DisableCompression:    false,
		},
	}
}

// forwardAuthAndProtocolHeaders forwards OpenAI, Anthropic, and custom auth headers cleanly.
func forwardAuthAndProtocolHeaders(dst, src http.Header, routedToLocal bool) {
	dst.Set("Content-Type", "application/json")
	// Request uncompressed or gzip explicitly; we transparently decompress gzip below.
	dst.Set("Accept-Encoding", "gzip")
	if !routedToLocal {
		for _, h := range []string{
			"Authorization",
			"x-api-key",
			"anthropic-version",
			"anthropic-beta",
			"OpenAI-Organization",
			"OpenAI-Project",
		} {
			if val := src.Get(h); val != "" {
				dst.Set(h, val)
			}
		}
	} else {
		if v := src.Get("anthropic-version"); v != "" {
			dst.Set("anthropic-version", v)
		}
	}
}

// copyResponseHeaders copies upstream headers while stripping hop-by-hop & framing headers
// that become invalid after gzip decompression or local detokenization.
func copyResponseHeaders(dst, src http.Header) {
	for k, vals := range src {
		kl := strings.ToLower(k)
		if kl == "content-length" || kl == "content-encoding" || kl == "transfer-encoding" || kl == "connection" {
			continue
		}
		for _, v := range vals {
			dst.Add(k, v)
		}
	}
}

// NewOpenAIProxyHandler returns an http.HandlerFunc for POST /v1/chat/completions.
func NewOpenAIProxyHandler(engine *MultiTenantEngine, cfg OpenAIProxyConfig) http.HandlerFunc {
	return NewMultiProtocolProxyHandler(engine, cfg, "/chat/completions")
}

// NewMultiProtocolProxyHandler handles OpenAI /v1/chat/completions, OpenAI /v1/responses (Codex),
// and Anthropic /v1/messages (Claude Code) with unified recursive secret/PII masking,
// gzip decompression, and JSON-safe SSE cross-chunk detokenization.
func NewMultiProtocolProxyHandler(engine *MultiTenantEngine, cfg OpenAIProxyConfig, endpoint string) http.HandlerFunc {
	httpClient := newStreamingHTTPClient()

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

		latestUserMsg := extractLatestUserMessage(reqMap, endpoint)
		vm := engine.GetOrCreate(tenantID)
		var ingestRes IngestResponse
		var recallBundle RecallBundle

		capToken := strings.TrimSpace(r.Header.Get("X-CogniVM-Cap"))

		if latestUserMsg != "" {
			// Always evaluate SPCS v1.0 privacy first (even on code/log pastes!)
			privAssess := DetectSemanticPrivacy(latestUserMsg, cfg.Local7B)
			if privAssess.Level < PrivacyS2 {
				prev := extractPreviousAssistantMessage(reqMap)
				if corr := vm.DetectAndRecordCorrection(prev, latestUserMsg); corr.Detected && corr.Rule != nil {
					w.Header().Set("X-CogniVM-Immunity-Captured", corr.Rule.RuleID)
				}
			}
			if privAssess.Level == PrivacyS4 {
				ingestRes = IngestResponse{RoutedTo: "blocked_s4_privacy", Privacy: &privAssess}
			} else if isCodeOrLogNoise(latestUserMsg) {
				// Prevent raw code/stacktraces from polluting memory while still running recall & secret masking!
				ingestRes = IngestResponse{RoutedTo: "skipped_code_noise", Privacy: &privAssess}
			} else {
				pred := vm.PredictiveIngest(IngestRequest{
					Content:   latestUserMsg,
					SessionID: "proxy:" + strings.TrimPrefix(endpoint, "/"),
					TrustTier: TrustUserDirect,
				})
				if pred.Ingest != nil {
					ingestRes = *pred.Ingest
				} else {
					ingestRes = IngestResponse{RoutedTo: "suppressed_low_surprise", Privacy: &privAssess}
				}
			}
			if capToken != "" {
				b, ok, errMsg := vm.RecallWithCapability(capToken, RecallRequest{
					Query:           latestUserMsg,
					ExposureContext: exposureCtx,
				})
				if !ok {
					http.Error(w, fmt.Sprintf(`{"error":%q}`, errMsg), http.StatusForbidden)
					return
				}
				recallBundle = b
				w.Header().Set("X-CogniVM-Capability-Enforced", "true")
			} else {
				recallBundle = vm.Recall(RecallRequest{
					Query:           latestUserMsg,
					ExposureContext: exposureCtx,
				})
			}
		}

		privLevel := PrivacyS0
		if ingestRes.Privacy != nil {
			privLevel = ingestRes.Privacy.Level
			w.Header().Set("X-CogniVM-Privacy-Level", ingestRes.Privacy.Level)
			w.Header().Set("X-CogniVM-Privacy-Action", ingestRes.Privacy.Action)
		}
		w.Header().Set("X-CogniVM-Routed-To", ingestRes.RoutedTo)
		w.Header().Set("X-CogniVM-Suppressed-Count", strconv.Itoa(recallBundle.SuppressedByPrivacyCount))

		// Inject privacy-governed memory into the protocol-appropriate slot
		injectMemoryPrefix(reqMap, endpoint, recallBundle.RenderedPrefix)

		// Hybrid Local-Cloud Physical Routing for S3/S4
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

		maskPII := !strings.EqualFold(r.Header.Get("X-CogniVM-PII-Mask"), "false")
		mustStayLocal := privateHistory(reqMap, maskPII) || (ingestRes.Privacy != nil && localOnly(*ingestRes.Privacy, maskPII)) || recallBundle.privateOnly
		if mustStayLocal && !isLoopbackURL(localUpstream) {
			// Do not enter tokenisation, logs or proxy caches with a high-risk request.
			w.Header().Set("X-CogniVM-Routing-Target", "local_model_required")
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			_ = json.NewEncoder(w).Encode(map[string]any{"object": "chat.completion", "choices": []any{map[string]any{"index": 0, "finish_reason": "stop", "message": map[string]string{"role": "assistant", "content": "当前请求含受限内容，未发送到云端。请配置本机模型后重试。"}}}})
			return
		}
		if (mustStayLocal || privLevel == PrivacyS3) && isLoopbackURL(localUpstream) {
			upstream = localUpstream
			routedToLocal = true
			routingTarget = "local_private_llm"
			if cfg.LocalLLMModel != "" {
				reqMap["model"] = cfg.LocalLLMModel
			}
		}

		// Recursive Secret/PII Vault Tokenization across the ENTIRE request payload
		piiMaskEnabled := !routedToLocal && !strings.EqualFold(r.Header.Get("X-CogniVM-PII-Mask"), "false")
		canaryEnabled := cfg.CanaryMode || strings.EqualFold(r.Header.Get("X-CogniVM-Canary"), "true")
		maskedCount := 0
		canaryCount := 0
		if piiMaskEnabled && vm.piiVault != nil {
			if canaryEnabled {
				_, canaryCount = tokenizeJSONValueWithCanary(reqMap, vm, upstream)
			}
			_, maskedCount = tokenizeJSONValue(reqMap, vm.piiVault)
			maskedCount += canaryCount
		}
		w.Header().Set("X-CogniVM-PII-Masked-Count", strconv.Itoa(maskedCount))
		if canaryCount > 0 {
			w.Header().Set("X-CogniVM-Canary-Count", strconv.Itoa(canaryCount))
		}

		if (cfg.ShowDiff || cfg.OfflineAudit) && maskedCount > 0 && vm.piiVault != nil {
			log.Printf("🔍 MASK DIFF [%s] (%d item(s)): %s", endpoint, maskedCount, strings.Join(vm.piiVault.SafeDiffPreview(), " | "))
		}

		// Offline Audit Mode: hard network kill-switch (0 bytes sent to ANY upstream!)
		// Lets skeptical developers inspect the exact sanitized outbound payload before trusting live mode.
		if cfg.OfflineAudit {
			w.Header().Set("X-CogniVM-Routing-Target", "offline_audit_0_bytes_sent")
			var previewBuf bytes.Buffer
			previewEnc := json.NewEncoder(&previewBuf)
			previewEnc.SetEscapeHTML(false)
			previewEnc.SetIndent("", "  ")
			_ = previewEnc.Encode(reqMap)
			sanitizedPreview := strings.TrimSpace(previewBuf.String())
			log.Printf("🧪 OFFLINE-AUDIT [%s] 0 bytes sent (would dial: %s) | masked=%d | level=%s", endpoint, upstream+endpoint, maskedCount, privLevel)
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			respEnc := json.NewEncoder(w)
			respEnc.SetEscapeHTML(false)
			_ = respEnc.Encode(map[string]any{
				"id":      NewID("audit"),
				"object":  "chat.completion",
				"created": time.Now().Unix(),
				"model":   "cognivm-offline-audit",
				"choices": []map[string]any{
					{
						"index":         0,
						"finish_reason": "stop",
						"message": map[string]string{
							"role": "assistant",
							"content": fmt.Sprintf(
								"[CogniVM --offline-audit | 0 BYTES SENT OVER NETWORK]\n• Would forward to: %s%s\n• Privacy Level: %s (%s)\n• Masked Secrets/PII: %d\n• Sanitized Outbound Payload:\n%s",
								upstream, endpoint, privLevel, ingestRes.RoutedTo, maskedCount, sanitizedPreview,
							),
						},
					},
				},
			})
			return
		}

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
				"[CogniVM Proxy Dry-Run (%s) — configure --cloud or X-CogniVM-Upstream to forward to a real LLM]\n"+
					"• Privacy Level: %s (%s)\n• Routed To: %s\n• Suppressed by Exposure Gate: %d\n• Injected Prefix:\n%s",
				endpoint, privLevel, privNotice, ingestRes.RoutedTo, recallBundle.SuppressedByPrivacyCount, recallBundle.RenderedPrefix,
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
				detail = fmt.Sprintf("masked %d secret/PII item(s) on %s", maskedCount, endpoint)
			} else if recallBundle.SuppressedByPrivacyCount > 0 {
				action = "HIDDEN"
				detail = fmt.Sprintf("suppressed %d memories (%s)", recallBundle.SuppressedByPrivacyCount, exposureCtx)
			}
			snap := engine.Shield().Record(action, detail, maskedCount, routedToLocal, recallBundle.SuppressedByPrivacyCount, savedTok)

			switch {
			case routedToLocal:
				log.Printf("🔒 HIJACKED [%s %s] -> 🏠 local_private_llm (%dms, 0 bytes to cloud) | 今日已拦截 %d 次外泄 · 累计省下 %d Tokens",
					endpoint, privLevel, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			case maskedCount > 0:
				log.Printf("🛡️ 挡枪成功！[%s] 拦截 %d 项密钥/PII -> ☁️ %s (%dms) -> ✅ 本地已还原 | 今日已拦截 %d 次外泄 · 累计省下 %d Tokens",
					endpoint, maskedCount, routingTarget, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			case recallBundle.SuppressedByPrivacyCount > 0:
				log.Printf("📺 HIDDEN   [%s] %d 条私密记忆已隐藏 (%s) -> ☁️ %s (%dms) | 今日累计省下 %d Tokens",
					endpoint, recallBundle.SuppressedByPrivacyCount, exposureCtx, routingTarget, ms, snap.TokensSavedTotal)
			default:
				log.Printf("✅ PASSED   [%s %s] -> ☁️ %s (%dms) | 今日已拦截 %d 次外泄 · 累计省下 %d Tokens",
					endpoint, privLevel, routingTarget, ms, snap.SecretsBlockedToday+snap.PrivateTurnsHijacked, snap.TokensSavedTotal)
			}
		}()

		forwardBytes, err := json.Marshal(reqMap)
		if err != nil {
			http.Error(w, `{"error":"failed to marshal upstream request"}`, http.StatusInternalServerError)
			return
		}

		upReq, err := http.NewRequestWithContext(r.Context(), http.MethodPost, upstream+endpoint, bytes.NewReader(forwardBytes))
		if err != nil {
			http.Error(w, `{"error":"invalid upstream URL"}`, http.StatusBadGateway)
			return
		}
		forwardAuthAndProtocolHeaders(upReq.Header, r.Header, routedToLocal)

		upResp, err := httpClient.Do(upReq)
		if err != nil {
			http.Error(w, fmt.Sprintf(`{"error":"upstream request failed: %s"}`, err.Error()), http.StatusBadGateway)
			return
		}
		defer upResp.Body.Close()

		// Transparently decompress gzip responses BEFORE detokenization!
		var bodyReader io.Reader = upResp.Body
		if strings.EqualFold(strings.TrimSpace(upResp.Header.Get("Content-Encoding")), "gzip") {
			gz, gzErr := gzip.NewReader(upResp.Body)
			if gzErr == nil {
				defer gz.Close()
				bodyReader = gz
			}
		}

		copyResponseHeaders(w.Header(), upResp.Header)
		w.WriteHeader(upResp.StatusCode)

		// Local JSON-Safe Detokenization (preserves valid JSON even for multiline PEM keys & quoted passwords!)
		isSSE := strings.Contains(strings.ToLower(upResp.Header.Get("Content-Type")), "text/event-stream")
		if !isSSE {
			respBytes, _ := io.ReadAll(bodyReader)
			if piiMaskEnabled && vm.piiVault != nil && vm.piiVault.Count() > 0 {
				restored := vm.piiVault.DetokenizeJSON(string(respBytes))
				_, _ = w.Write([]byte(restored))
			} else {
				_, _ = w.Write(respBytes)
			}
			return
		}

		// Chunk-boundary-safe, JSON-safe SSE streaming detokenization
		flusher, canFlush := w.(http.Flusher)
		var streamDetok *StreamDetokenizer
		if piiMaskEnabled && vm.piiVault != nil {
			streamDetok = NewJSONStreamDetokenizer(vm.piiVault)
		}
		buf := make([]byte, 4096)
		for {
			n, readErr := bodyReader.Read(buf)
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

// NewModelsPassthroughHandler proxies GET /v1/models so Cherry Studio, Cursor, and OpenAI SDKs
// pass connection healthchecks seamlessly.
func NewModelsPassthroughHandler(cfg OpenAIProxyConfig) http.HandlerFunc {
	httpClient := newStreamingHTTPClient()
	return func(w http.ResponseWriter, r *http.Request) {
		upstream := strings.TrimRight(r.Header.Get("X-CogniVM-Upstream"), "/")
		if upstream == "" {
			upstream = strings.TrimRight(cfg.UpstreamURL, "/")
		}
		if upstream == "" {
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			_, _ = w.Write([]byte(`{"object":"list","data":[{"id":"cognivm-dry-run","object":"model"}]}`))
			return
		}
		if isBlockedSSRFTarget(upstream) {
			http.Error(w, `{"error":"blocked upstream URL (SSRF policy)"}`, http.StatusForbidden)
			return
		}
		upReq, err := http.NewRequestWithContext(r.Context(), http.MethodGet, upstream+"/models", nil)
		if err != nil {
			http.Error(w, `{"error":"invalid upstream URL"}`, http.StatusBadGateway)
			return
		}
		forwardAuthAndProtocolHeaders(upReq.Header, r.Header, false)
		upResp, err := httpClient.Do(upReq)
		if err != nil {
			http.Error(w, fmt.Sprintf(`{"error":"upstream models failed: %s"}`, err.Error()), http.StatusBadGateway)
			return
		}
		defer upResp.Body.Close()

		var bodyReader io.Reader = upResp.Body
		if strings.EqualFold(strings.TrimSpace(upResp.Header.Get("Content-Encoding")), "gzip") {
			if gz, gzErr := gzip.NewReader(upResp.Body); gzErr == nil {
				defer gz.Close()
				bodyReader = gz
			}
		}
		copyResponseHeaders(w.Header(), upResp.Header)
		w.WriteHeader(upResp.StatusCode)
		_, _ = io.Copy(w, bodyReader)
	}
}
