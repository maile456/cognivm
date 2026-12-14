package cognivm

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"sync/atomic"
	"time"
)

var idCounter uint64

func NewID(prefix string) string {
	n := atomic.AddUint64(&idCounter, 1)
	var b [4]byte
	_, _ = rand.Read(b[:])
	return fmt.Sprintf("%s_%d_%d_%s", prefix, time.Now().UnixMilli(), n, hex.EncodeToString(b[:]))
}

// EstimateTokens computes a fast allocation-free token estimate for CJK + Latin text.
func EstimateTokens(text string) int {
	if len(text) == 0 {
		return 0
	}
	cjk := 0
	other := 0
	for _, r := range text {
		if r >= 0x4E00 && r <= 0x9FFF {
			cjk++
		} else {
			other++
		}
	}
	est := int(float64(cjk)*1.3 + float64(other)/3.8)
	if est < 1 {
		return 1
	}
	return est
}

type TrustTier string

const (
	TrustUserDirect    TrustTier = "user_direct"
	TrustUserEndorsed  TrustTier = "user_endorsed"
	TrustVerifiedTool  TrustTier = "verified_tool"
	TrustUntrustedWeb  TrustTier = "untrusted_web"
	TrustEphemeralTask TrustTier = "ephemeral_task"
)

type Modality string

const (
	ModalityReal         Modality = "real"
	ModalityHypothetical Modality = "hypothetical"
	ModalityFictional    Modality = "fictional"
	ModalityThirdParty   Modality = "third_party"
)

type EpistemicStatus string

const (
	StatusAssumed   EpistemicStatus = "assumed"
	StatusTentative EpistemicStatus = "tentative"
	StatusConfirmed EpistemicStatus = "confirmed"
	StatusRetracted EpistemicStatus = "retracted"
)

type MemoryTier string

const (
	TierL1Core  MemoryTier = "l1_core"
	TierL2Paged MemoryTier = "l2_paged"
	TierL3Cold  MemoryTier = "l3_cold"
)

type ScopeHeader struct {
	EntityID string   `json:"entity_id"`
	Modality Modality `json:"modality"`
	Domain   string   `json:"domain"`
}

type ExactFact struct {
	OwnerEntryID  string `json:"owner_entry_id,omitempty"`
	FactID        string `json:"fact_id"`
	Key           string `json:"key"`
	Value         string `json:"value"`
	EntityID      string `json:"entity_id"`
	Category      string `json:"category"`
	SourceEventID string `json:"source_event_id"`
	UpdatedAtMs   int64  `json:"updated_at_ms"`
	Retracted     bool   `json:"retracted"`
}

type ScratchpadEntry struct {
	EntryID    string   `json:"entry_id"`
	SessionID  string   `json:"session_id"`
	Source     string   `json:"source"`
	Content    string   `json:"content"`
	ImpactMask uint64   `json:"impact_mask"`
	ImpactTags []string `json:"impact_tags"`
	CreatedAt  int64    `json:"created_at_ms"`
	Endorsed   bool     `json:"endorsed"`
}

type EntryRevision struct {
	Content  string `json:"content"`
	EditedAt int64  `json:"edited_at_ms"`
	Reason   string `json:"reason"`
}

type SupersedeRecord struct {
	RecordID    string         `json:"record_id"`
	TimestampMs int64          `json:"timestamp_ms"`
	EntityID    string         `json:"entity_id"`
	OldEntry    CognitiveEntry `json:"old_entry"`
	OldTier     MemoryTier     `json:"old_tier"`
	NewEntryID  string         `json:"new_entry_id"`
	NewContent  string         `json:"new_content"`
	Reason      string         `json:"reason"`
	RolledBack  bool           `json:"rolled_back"`
}

type CognitiveEntry struct {
	EntryID            string               `json:"entry_id"`
	Content            string               `json:"content"`
	Scope              ScopeHeader          `json:"scope"`
	ImpactMask         uint64               `json:"impact_mask"`
	ImpactTags         []string             `json:"impact_tags"`
	Status             EpistemicStatus      `json:"status"`
	PrivacyLevel       string               `json:"privacy_level"`
	PrivacyDomains     []string             `json:"privacy_domains,omitempty"`
	PrivacyRationale   string               `json:"privacy_rationale,omitempty"`
	EffectiveScope     EffectiveScopePolicy `json:"effective_scope"`
	SourceEventIDs     []string             `json:"source_event_ids"`
	ReinforcementCount int                  `json:"reinforcement_count"`
	AccessCount        int                  `json:"access_count"`
	SynapticWeight     float64              `json:"synaptic_weight"`
	ContextWeights     map[string]float64   `json:"context_weights,omitempty"`
	SurpriseScore      float64              `json:"surprise_score,omitempty"`
	Revisions          []EntryRevision      `json:"revisions,omitempty"`
	Priority           float64              `json:"priority"`
	TokenCount         int                  `json:"token_count"`
	LastAccessedMs     int64                `json:"last_accessed_ms"`
	CreatedAtMs        int64                `json:"created_at_ms"`
}

type CompiledKVPage struct {
	PageID           string     `json:"page_id"`
	Tier             MemoryTier `json:"tier"`
	BaseModelVersion string     `json:"base_model_version"`
	PrefixHash       string     `json:"prefix_hash"`
	TokenCount       int        `json:"token_count"`
	RenderedText     string     `json:"rendered_text"`
	EntryIDs         []string   `json:"entry_ids"`
	CompiledAtMs     int64      `json:"compiled_at_ms"`
	Dirty            bool       `json:"dirty"`
}

type IngestRequest struct {
	EffectiveScope   *EffectiveScopePolicy `json:"effective_scope,omitempty"`
	Content          string                `json:"content"`
	SessionID        string                `json:"session_id"`
	TrustTier        TrustTier             `json:"trust_tier"`
	EntityID         string                `json:"entity_id"`
	Modality         Modality              `json:"modality"`
	Domain           string                `json:"domain"`
	HardConstraint   bool                  `json:"hard_constraint"`
	ImmediateConfirm bool                  `json:"immediate_confirm"`
	Priority         float64               `json:"priority"`
	Source           string                `json:"source"`
}

type IngestResponse struct {
	RoutedTo          string             `json:"routed_to"`
	EventID           string             `json:"event_id,omitempty"`
	CognitiveEntryID  string             `json:"cognitive_entry_id,omitempty"`
	ScratchpadEntryID string             `json:"scratchpad_entry_id,omitempty"`
	ExactFactsCount   int                `json:"exact_facts_count"`
	Privacy           *PrivacyAssessment `json:"privacy,omitempty"`
}

type RecallRequest struct {
	Domain           string   `json:"domain,omitempty"`
	Query            string   `json:"query"`
	EntityOverride   string   `json:"entity_override,omitempty"`
	ModalityOverride Modality `json:"modality_override,omitempty"`
	ExposureContext  string   `json:"exposure_context,omitempty"` // private_solo | public_screen | proactive_push
}

type RecallBundle struct {
	privateOnly              bool
	Query                    string           `json:"query"`
	DetectedEntity           string           `json:"detected_entity"`
	DetectedModality         Modality         `json:"detected_modality"`
	ExposureContext          string           `json:"exposure_context"`
	SuppressedByPrivacyCount int              `json:"suppressed_by_privacy_count"`
	DetectedImpactTags       []string         `json:"detected_impact_tags"`
	L1CorePage               *CompiledKVPage  `json:"l1_core_page,omitempty"`
	L2PagedBlocks            []CompiledKVPage `json:"l2_paged_blocks,omitempty"`
	ExactFacts               []ExactFact      `json:"exact_facts,omitempty"`
	RenderedPrefix           string           `json:"rendered_prefix"`
	KVCacheHits              int              `json:"kv_cache_hits"`
	KVCacheMisses            int              `json:"kv_cache_misses"`
	HotPathLatencyUs         float64          `json:"hot_path_latency_us"`
}

type UnlearningCandidate struct {
	ItemType   string  `json:"item_type"`
	ItemID     string  `json:"item_id"`
	Snippet    string  `json:"snippet"`
	Relation   string  `json:"relation"`
	Confidence float64 `json:"confidence"`
}

type UnlearningReport struct {
	QueryTopic        string   `json:"query_topic"`
	ShreddedEventIDs  []string `json:"shredded_event_ids"`
	RemovedEntryIDs   []string `json:"removed_entry_ids"`
	RemovedFactIDs    []string `json:"removed_fact_ids"`
	RecompiledPageIDs []string `json:"recompiled_page_ids"`
	ElapsedUs         float64  `json:"elapsed_us"`
}

type TenantStats struct {
	TenantID          string `json:"tenant_id"`
	BaseModelVersion  string `json:"base_model_version"`
	L1Entries         int    `json:"l1_entries"`
	L1Tokens          int    `json:"l1_tokens"`
	L1TokenBudget     int    `json:"l1_token_budget"`
	L2Entries         int    `json:"l2_entries"`
	L1Evictions       int    `json:"l1_evictions"`
	TentativeCount    int    `json:"tentative_count"`
	ExactFactsCount   int    `json:"exact_facts_count"`
	LedgerActiveCount int    `json:"ledger_active_count"`
	LedgerTotalCount  int    `json:"ledger_total_count"`
	KVCompilations    int    `json:"kv_compilations"`
}
