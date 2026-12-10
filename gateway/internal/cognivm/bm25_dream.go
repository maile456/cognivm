package cognivm

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"
)

// Zero-Dependency Local BM25 Hybrid Retriever + Offline Local-Ollama Dreaming.
// Eliminates the need for Qdrant/Neo4j while lifting cross-topic & colloquial recall.

type BM25Result struct {
	EntryID    string   `json:"entry_id"`
	Tier       string   `json:"tier"` // l1_core | l2_paged
	EntityID   string   `json:"entity_id"`
	Content    string   `json:"content"`
	ImpactTags []string `json:"impact_tags"`
	Score      float64  `json:"score"`
}

// tokenizeHybrid produces CJK unigrams + bigrams and lowercased Latin/digit words.
func tokenizeHybrid(text string) []string {
	low := strings.ToLower(strings.TrimSpace(text))
	if low == "" {
		return nil
	}
	tokens := make([]string, 0, 32)
	var latinBuf strings.Builder
	var cjkRunes []rune

	flushLatin := func() {
		if latinBuf.Len() > 0 {
			w := latinBuf.String()
			if len(w) >= 2 {
				tokens = append(tokens, w)
			}
			latinBuf.Reset()
		}
	}
	flushCJK := func() {
		for i, r := range cjkRunes {
			tokens = append(tokens, string(r))
			if i+1 < len(cjkRunes) {
				tokens = append(tokens, string(cjkRunes[i:i+2]))
			}
		}
		cjkRunes = cjkRunes[:0]
	}

	for _, r := range low {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '_' {
			flushCJK()
			latinBuf.WriteRune(r)
		} else if r >= 0x4E00 && r <= 0x9FFF {
			flushLatin()
			cjkRunes = append(cjkRunes, r)
		} else {
			flushLatin()
			flushCJK()
		}
	}
	flushLatin()
	flushCJK()
	return tokens
}

// BM25Search scores all active L1/L2 entries for an entity under the given ExposureContext
// using Okapi BM25 (k1=1.2, b=0.75) with zero external dependencies.
func (vm *TenantVM) BM25Search(query, entityID, exposureCtx string, topK int) []BM25Result {
	if topK <= 0 {
		topK = 5
	}
	if exposureCtx == "" {
		exposureCtx = ExposurePrivateSolo
	}
	qTokens := tokenizeHybrid(query)
	if len(qTokens) == 0 {
		return nil
	}

	vm.mu.RLock()
	defer vm.mu.RUnlock()

	type docItem struct {
		entry  *CognitiveEntry
		tier   string
		tokens []string
		tf     map[string]int
	}

	nowMs := time.Now().UnixMilli()
	allowed := func(e *CognitiveEntry) bool {
		if entityID != "" && e.Scope.EntityID != entityID {
			return false
		}
		if e.PrivacyLevel == PrivacyS4 {
			return false
		}
		if e.EffectiveScope.ExpiresAtMs > 0 && nowMs > e.EffectiveScope.ExpiresAtMs {
			return false
		}
		if exposureCtx == ExposurePublicScreen && len(e.EffectiveScope.AllowContexts) > 0 {
			ok := false
			for _, c := range e.EffectiveScope.AllowContexts {
				if c == ExposurePublicScreen {
					ok = true
					break
				}
			}
			if !ok {
				return false
			}
		}
		if exposureCtx == ExposureProactivePush && !e.EffectiveScope.AllowProactive {
			return false
		}
		return true
	}

	docs := make([]docItem, 0, len(vm.l1Entries)+len(vm.l2Entries))
	df := make(map[string]int, 64)
	totalLen := 0

	addPool := func(pool map[string]*CognitiveEntry, tier string) {
		for _, e := range pool {
			if !allowed(e) {
				continue
			}
			toks := tokenizeHybrid(e.Content + " " + strings.Join(e.ImpactTags, " "))
			tf := make(map[string]int, len(toks))
			for _, tk := range toks {
				tf[tk]++
			}
			for tk := range tf {
				df[tk]++
			}
			totalLen += len(toks)
			docs = append(docs, docItem{entry: e, tier: tier, tokens: toks, tf: tf})
		}
	}
	addPool(vm.l1Entries, string(TierL1Core))
	addPool(vm.l2Entries, string(TierL2Paged))

	N := float64(len(docs))
	if N == 0 {
		return nil
	}
	avgDL := float64(totalLen) / N
	if avgDL < 1 {
		avgDL = 1
	}

	const k1 = 1.2
	const b = 0.75

	// Deduplicate query tokens
	qSet := make(map[string]struct{}, len(qTokens))
	for _, tk := range qTokens {
		qSet[tk] = struct{}{}
	}

	results := make([]BM25Result, 0, len(docs))
	for _, d := range docs {
		score := 0.0
		dl := float64(len(d.tokens))
		for qt := range qSet {
			freq := float64(d.tf[qt])
			if freq == 0 {
				continue
			}
			docFreq := float64(df[qt])
			idf := math.Log((N-docFreq+0.5)/(docFreq+0.5) + 1.0)
			// Weight 2-char CJK bigrams and Latin words higher than single CJK chars
			w := 1.0
			if len([]rune(qt)) >= 2 {
				w = 1.6
			}
			score += w * idf * (freq * (k1 + 1.0)) / (freq + k1*(1.0-b+b*(dl/avgDL)))
		}
		if score > 0.35 {
			results = append(results, BM25Result{
				EntryID:    d.entry.EntryID,
				Tier:       d.tier,
				EntityID:   d.entry.Scope.EntityID,
				Content:    d.entry.Content,
				ImpactTags: d.entry.ImpactTags,
				Score:      math.Round(score*100) / 100,
			})
		}
	}

	sort.Slice(results, func(i, j int) bool { return results[i].Score > results[j].Score })
	if len(results) > topK {
		results = results[:topK]
	}
	return results
}

// --- Offline Async Dreaming (Deterministic + Optional Local-Only Ollama Proposal Engine) ---

type DreamReport struct {
	Consolidation    ConsolidationReport `json:"consolidation"`
	OllamaUsed       bool                `json:"ollama_used"`
	OllamaModel      string              `json:"ollama_model,omitempty"`
	ProposalsCreated int                 `json:"proposals_created"`
	Proposals        []string            `json:"proposals,omitempty"`
	Note             string              `json:"note"`
}

func isLoopbackURL(rawURL string) bool {
	u, err := url.Parse(strings.TrimSpace(rawURL))
	if err != nil {
		return false
	}
	host := strings.ToLower(u.Hostname())
	return host == "127.0.0.1" || host == "localhost" || host == "::1"
}

// DreamConsolidate runs local deterministic consolidation PLUS optional strictly-local
// Ollama dreaming over recent Cold Ledger events. Any LLM-inferred insights are routed
// to Tentative (Human-in-the-Loop Inbox) — never silently written to L1/L2.
func (vm *TenantVM) DreamConsolidate(localLLMURL, localModel string) DreamReport {
	cons := vm.Consolidate()
	rep := DreamReport{
		Consolidation: cons,
		Proposals:     make([]string, 0),
	}

	if strings.TrimSpace(localLLMURL) == "" {
		rep.Note = "已完成本地确定性睡眠整理（未检测到本机 Ollama，0 字节外联；启动本地 Ollama 后可自动开启端侧隐喻提炼）。"
		return rep
	}
	if !isLoopbackURL(localLLMURL) {
		rep.Note = "安全熔断：Dreaming 仅允许连接本机回环地址 (127.0.0.1/localhost) 的端侧模型，已跳过远程地址以防冷日志外泄。"
		return rep
	}

	// Collect latest up to 12 non-shredded ledger events for local dreaming
	snap := vm.Snapshot()
	var corpus strings.Builder
	count := 0
	for _, ev := range snap.Ledger {
		if ev.Shredded || strings.TrimSpace(ev.Content) == "" || strings.HasPrefix(ev.Content, "[EDIT]") {
			continue
		}
		corpus.WriteString("- " + ev.Content + "\n")
		count++
		if count >= 12 {
			break
		}
	}
	if count == 0 {
		rep.Note = "冷日志为空，无需端侧 Dreaming 提炼。"
		return rep
	}

	if localModel == "" {
		localModel = "qwen2.5:7b"
	}
	prompt := "你是本地隐私优先的记忆整理引擎。请阅读以下用户近期对话记录，提炼出最多 3 条用户隐含的长期偏好或约束（每条一行，以 '- ' 开头，不要重复已有明确规则，不要编造）：\n\n" + corpus.String()
	payload := map[string]any{
		"model": localModel,
		"messages": []map[string]string{
			{"role": "user", "content": prompt},
		},
		"stream": false,
	}
	bodyBytes, _ := json.Marshal(payload)
	endpoint := strings.TrimRight(localLLMURL, "/") + "/chat/completions"
	req, err := http.NewRequest(http.MethodPost, endpoint, bytes.NewReader(bodyBytes))
	if err != nil {
		rep.Note = "本机 Ollama 请求构造失败，已仅保留本地确定性整理结果。"
		return rep
	}
	req.Header.Set("Content-Type", "application/json")
	client := &http.Client{Timeout: 20 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		rep.Note = "本机 Ollama 当前未响应（已安全降级为纯本地确定性整理，0 字节出网）。"
		return rep
	}
	defer resp.Body.Close()

	rawResp, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	var parsed struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if json.Unmarshal(rawResp, &parsed) != nil || len(parsed.Choices) == 0 {
		rep.Note = "本机 Ollama 返回格式异常，已安全保留确定性整理结果。"
		return rep
	}

	rep.OllamaUsed = true
	rep.OllamaModel = localModel
	for _, line := range strings.Split(parsed.Choices[0].Message.Content, "\n") {
		cleaned := cleanRuleLine(line)
		if len([]rune(cleaned)) < 6 || vm.hasDuplicateContent(cleaned, "user:self") {
			continue
		}
		// Route to Tentative (Human-in-the-Loop Inbox) — NEVER auto-confirm LLM dreams!
		ing := vm.Ingest(IngestRequest{
			Content:          cleaned,
			EntityID:         "user:self",
			ImmediateConfirm: false,
			HardConstraint:   false,
			Priority:         1.0,
			Source:           "dream:" + localModel,
		})
		if ing.RoutedTo != "blocked_s4_privacy" && ing.CognitiveEntryID != "" {
			rep.ProposalsCreated++
			rep.Proposals = append(rep.Proposals, cleaned)
		}
	}
	rep.Note = fmt.Sprintf("端侧 Ollama (%s) Dreaming 完成：已生成 %d 条隐含偏好提案进入「待审收件箱」，等你用 Y/P/N 确认。", localModel, rep.ProposalsCreated)
	return rep
}
