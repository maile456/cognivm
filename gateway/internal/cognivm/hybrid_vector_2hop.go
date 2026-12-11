package cognivm

import (
	"bytes"
	"encoding/json"
	"io"
	"math"
	"net/http"
	"sort"
	"strings"
	"time"
)

// --- Route 2: Zero-Dependency Local RRF Hybrid Vector Search + 2-Hop Entity Graph Recall ---
// Combines local BM25 + optional loopback-only Ollama Dense Embeddings via Reciprocal Rank
// Fusion (RRF), plus 2-Hop cross-entity domain association (e.g. "周末约会吃什么" links
// user:self's seafood allergy AND person:girlfriend's love of seafood!).

type HybridSearchResult struct {
	EntryID     string   `json:"entry_id"`
	Tier        string   `json:"tier"`
	EntityID    string   `json:"entity_id"`
	Content     string   `json:"content"`
	ImpactTags  []string `json:"impact_tags"`
	RRFScore    float64  `json:"rrf_score"`
	Sources     []string `json:"sources"` // "bm25", "vector", "2hop_graph"
}

type HybridSearchResponse struct {
	Query        string               `json:"query"`
	VectorUsed   bool                 `json:"vector_used"`
	TwoHopUsed   bool                 `json:"two_hop_used"`
	JointContext string               `json:"joint_context,omitempty"`
	Results      []HybridSearchResult `json:"results"`
}

func cosineSimilarity(a, b []float64) float64 {
	if len(a) == 0 || len(a) != len(b) {
		return 0
	}
	var dot, na, nb float64
	for i := range a {
		dot += a[i] * b[i]
		na += a[i] * a[i]
		nb += b[i] * b[i]
	}
	if na == 0 || nb == 0 {
		return 0
	}
	return dot / (math.Sqrt(na) * math.Sqrt(nb))
}

// fetchLocalEmbedding calls a strictly loopback-only OpenAI-compatible /embeddings endpoint (e.g. Ollama).
func fetchLocalEmbedding(baseURL, model, text string) ([]float64, bool) {
	if strings.TrimSpace(baseURL) == "" || !isLoopbackURL(baseURL) {
		return nil, false
	}
	if model == "" {
		model = "nomic-embed-text"
	}
	payload := map[string]any{
		"model": model,
		"input": text,
	}
	body, _ := json.Marshal(payload)
	endpoint := strings.TrimRight(baseURL, "/") + "/embeddings"
	req, err := http.NewRequest(http.MethodPost, endpoint, bytes.NewReader(body))
	if err != nil {
		return nil, false
	}
	req.Header.Set("Content-Type", "application/json")
	client := &http.Client{Timeout: 8 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nil, false
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, false
	}
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 2<<20))
	var parsed struct {
		Data []struct {
			Embedding []float64 `json:"embedding"`
		} `json:"data"`
	}
	if json.Unmarshal(raw, &parsed) != nil || len(parsed.Data) == 0 || len(parsed.Data[0].Embedding) == 0 {
		return nil, false
	}
	return parsed.Data[0].Embedding, true
}

func isJointActivityQuery(query string) bool {
	low := strings.ToLower(query)
	for _, cue := range []string{
		"约会", "一起", "两个人", "聚餐", "带女朋友", "和女朋友", "陪女朋友", "和家人",
		"date night", "together", "with my girlfriend", "with girlfriend", "both of us",
	} {
		if strings.Contains(low, cue) {
			return true
		}
	}
	return false
}

// HybridRRFSearch executes BM25 + optional local Ollama Vector RRF Fusion + 2-Hop Entity Graph Recall.
func (vm *TenantVM) HybridRRFSearch(query, exposureCtx, localEmbedURL, embedModel string, topK int) HybridSearchResponse {
	if topK <= 0 {
		topK = 6
	}
	if exposureCtx == "" {
		exposureCtx = ExposurePrivateSolo
	}

	resp := HybridSearchResponse{
		Query:   query,
		Results: make([]HybridSearchResult, 0, topK),
	}

	// 1. Local BM25 across all entities (respecting exposureCtx & TTL)
	bm25Hits := vm.BM25Search(query, "", exposureCtx, topK*2)

	type agg struct {
		item   HybridSearchResult
		srcSet map[string]bool
	}
	byID := make(map[string]*agg, topK*2)
	addRank := func(id, tier, entity, content string, tags []string, rank int, source string) {
		a, ok := byID[id]
		if !ok {
			a = &agg{
				item: HybridSearchResult{
					EntryID:    id,
					Tier:       tier,
					EntityID:   entity,
					Content:    content,
					ImpactTags: tags,
				},
				srcSet: make(map[string]bool),
			}
			byID[id] = a
		}
		// Reciprocal Rank Fusion: 1 / (60 + rank)
		a.item.RRFScore += 1.0 / float64(60+rank)
		a.srcSet[source] = true
	}

	for i, h := range bm25Hits {
		addRank(h.EntryID, h.Tier, h.EntityID, h.Content, h.ImpactTags, i+1, "bm25")
	}

	// 2. Optional Loopback-Only Dense Vector Search via Ollama /embeddings
	if qVec, ok := fetchLocalEmbedding(localEmbedURL, embedModel, query); ok {
		resp.VectorUsed = true
		snap := vm.Snapshot()
		type vecHit struct {
			entry CognitiveEntry
			tier  string
			sim   float64
		}
		vhits := make([]vecHit, 0, len(snap.L1Entries)+len(snap.L2Entries))
		scorePool := func(list []CognitiveEntry, tier string) {
			for _, e := range list {
				if e.PrivacyLevel == PrivacyS4 {
					continue
				}
				if exposureCtx == ExposurePublicScreen && len(e.EffectiveScope.AllowContexts) > 0 {
					allow := false
					for _, c := range e.EffectiveScope.AllowContexts {
						if c == ExposurePublicScreen {
							allow = true
							break
						}
					}
					if !allow {
						continue
					}
				}
				vm.mu.RLock()
				vec := vm.embeddings[e.EntryID]
				vm.mu.RUnlock()
				if len(vec) == 0 {
					if computed, ok := fetchLocalEmbedding(localEmbedURL, embedModel, e.Content); ok {
						vec = computed
						vm.mu.Lock()
						if vm.embeddings == nil {
							vm.embeddings = make(map[string][]float64, 32)
						}
						vm.embeddings[e.EntryID] = vec
						vm.mu.Unlock()
					}
				}
				if sim := cosineSimilarity(qVec, vec); sim > 0.25 {
					vhits = append(vhits, vecHit{entry: e, tier: tier, sim: sim})
				}
			}
		}
		scorePool(snap.L1Entries, string(TierL1Core))
		scorePool(snap.L2Entries, string(TierL2Paged))
		sort.Slice(vhits, func(i, j int) bool { return vhits[i].sim > vhits[j].sim })
		for i, vh := range vhits {
			if i >= topK*2 {
				break
			}
			addRank(vh.entry.EntryID, vh.tier, vh.entry.Scope.EntityID, vh.entry.Content, vh.entry.ImpactTags, i+1, "vector")
		}
	}

	// 3. 2-Hop Entity-Graph Associative Recall:
	// On joint-activity queries ("周末约会吃什么", "一起聚餐"), traverse shared impact domains
	// (e.g. #dietary / #physical_exertion) across BOTH user:self AND related entities (e.g. person:girlfriend)!
	_, qTags := ExtractImpacts(query)
	if isJointActivityQuery(query) {
		tagSet := make(map[string]bool, len(qTags))
		for _, t := range qTags {
			if t != "general" {
				tagSet[t] = true
			}
		}
		if len(tagSet) == 0 {
			tagSet["dietary"] = true
			tagSet["physical_exertion"] = true
		}
		snap := vm.Snapshot()
		hopRank := 1
		var jointLines []string
		checkHop := func(list []CognitiveEntry, tier string) {
			for _, e := range list {
				if e.PrivacyLevel == PrivacyS4 {
					continue
				}
				matchedTag := false
				for _, et := range e.ImpactTags {
					if tagSet[et] {
						matchedTag = true
						break
					}
				}
				if matchedTag {
					addRank(e.EntryID, tier, e.Scope.EntityID, e.Content, e.ImpactTags, hopRank, "2hop_graph")
					hopRank++
					resp.TwoHopUsed = true
					jointLines = append(jointLines, "["+e.Scope.EntityID+"] "+e.Content)
				}
			}
		}
		checkHop(snap.L1Entries, string(TierL1Core))
		checkHop(snap.L2Entries, string(TierL2Paged))
		if len(jointLines) > 0 {
			resp.JointContext = strings.Join(jointLines, " | ")
		}
	}

	for _, a := range byID {
		srcs := make([]string, 0, len(a.srcSet))
		for s := range a.srcSet {
			srcs = append(srcs, s)
		}
		sort.Strings(srcs)
		a.item.Sources = srcs
		a.item.RRFScore = math.Round(a.item.RRFScore*10000) / 10000
		resp.Results = append(resp.Results, a.item)
	}
	sort.Slice(resp.Results, func(i, j int) bool { return resp.Results[i].RRFScore > resp.Results[j].RRFScore })
	if len(resp.Results) > topK {
		resp.Results = resp.Results[:topK]
	}
	return resp
}
