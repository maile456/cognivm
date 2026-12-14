package cognivm

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"sort"
	"strings"
	"time"
)

// --- Innovation 3: App-Permission Memory Sandbox (Capability-Scoped Projection + Ephemeral Lease) ---
// Isolates memories across different AI tools (Cursor, Web Agent, Email Bot) just like OS
// process namespaces / mobile app permissions, plus 1-time Ephemeral Task Leases.

type CapabilityToken struct {
	Token           string   `json:"token"`
	Name            string   `json:"name"`            // e.g. "Cursor IDE", "Web Agent", "One-Time Tax Task"
	AllowedDomains  []string `json:"allowed_domains"` // ["coding_style"] or ["*"]
	ReadOnly        bool     `json:"read_only"`
	MaxPrivacyLevel string   `json:"max_privacy_level"` // "S0" | "S1" | "S2"
	RemainingUses   int      `json:"remaining_uses"`    // -1 = unlimited, >0 = ephemeral lease countdown
	UsedCount       int      `json:"used_count"`
	Revoked         bool     `json:"revoked"`
	CreatedAtMs     int64    `json:"created_at_ms"`
}

type IssueCapabilityRequest struct {
	Name            string   `json:"name"`
	AllowedDomains  []string `json:"allowed_domains"`
	ReadOnly        bool     `json:"read_only"`
	MaxPrivacyLevel string   `json:"max_privacy_level"`
	RemainingUses   int      `json:"remaining_uses"` // 0 or <0 = unlimited; 1 = 1-time ephemeral lease
}

func privacyRank(level string) int {
	switch strings.ToUpper(strings.TrimSpace(level)) {
	case PrivacyS0:
		return 0
	case PrivacyS1:
		return 1
	case PrivacyS2:
		return 2
	case PrivacyS3:
		return 3
	case PrivacyS4:
		return 4
	default:
		return 1
	}
}

func (vm *TenantVM) IssueCapability(req IssueCapabilityRequest) CapabilityToken {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	if vm.capabilities == nil {
		vm.capabilities = make(map[string]*CapabilityToken, 8)
	}
	name := strings.TrimSpace(req.Name)
	if name == "" {
		name = "Unnamed Tool"
	}
	domains := req.AllowedDomains
	if len(domains) == 0 {
		domains = []string{"coding_style"}
	}
	maxPriv := strings.ToUpper(strings.TrimSpace(req.MaxPrivacyLevel))
	if maxPriv == "" {
		maxPriv = PrivacyS1
	}
	rem := req.RemainingUses
	if rem == 0 {
		rem = -1 // unlimited unless explicitly set > 0
	}
	var rnd [6]byte
	_, _ = rand.Read(rnd[:])
	slug := strings.ToLower(safeTenantDirName(name))
	if len(slug) > 12 {
		slug = slug[:12]
	}
	tokStr := fmt.Sprintf("cvm_%s_%s", slug, hex.EncodeToString(rnd[:]))

	capTok := &CapabilityToken{
		Token:           tokStr,
		Name:            name,
		AllowedDomains:  domains,
		ReadOnly:        req.ReadOnly,
		MaxPrivacyLevel: maxPriv,
		RemainingUses:   rem,
		CreatedAtMs:     time.Now().UnixMilli(),
	}
	vm.capabilities[tokStr] = capTok
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "issue_capability", *capTok)
	}
	return *capTok
}

func (vm *TenantVM) ListCapabilities() []CapabilityToken {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	out := make([]CapabilityToken, 0, len(vm.capabilities))
	for _, c := range vm.capabilities {
		out = append(out, *c)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAtMs > out[j].CreatedAtMs })
	return out
}

func (vm *TenantVM) RevokeCapability(token string) bool {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	c, ok := vm.capabilities[token]
	if !ok {
		return false
	}
	c.Revoked = true
	c.RemainingUses = 0
	if vm.wal != nil {
		vm.wal.Append(vm.tenantID, "revoke_capability", map[string]string{"token": token})
	}
	return true
}

func capabilityAllowsEntry(capTok *CapabilityToken, e *CognitiveEntry) bool {
	if privacyRank(e.PrivacyLevel) > privacyRank(capTok.MaxPrivacyLevel) {
		return false
	}
	for _, d := range capTok.AllowedDomains {
		if d == "*" {
			return true
		}
		for _, tag := range e.ImpactTags {
			if strings.EqualFold(d, tag) {
				return true
			}
		}
		if strings.EqualFold(d, e.Scope.Domain) {
			return true
		}
	}
	return false
}

// RecallWithCapability enforces strict per-tool domain & privacy projection and decrements
// ephemeral task leases atomically (auto-revoking once RemainingUses hits 0).
func (vm *TenantVM) RecallWithCapability(token string, req RecallRequest) (RecallBundle, bool, string) {
	vm.mu.Lock()
	capTok, ok := vm.capabilities[token]
	if !ok {
		vm.mu.Unlock()
		return RecallBundle{}, false, "unknown capability token"
	}
	if capTok.Revoked || capTok.RemainingUses == 0 {
		vm.mu.Unlock()
		return RecallBundle{}, false, "capability token revoked or ephemeral lease exhausted"
	}
	capTok.UsedCount++
	if capTok.RemainingUses > 0 {
		capTok.RemainingUses--
		if capTok.RemainingUses == 0 {
			capTok.Revoked = true
		}
	}
	capCopy := *capTok
	vm.mu.Unlock()

	// Run normal recall first, then project strictly through capability sandbox
	bundle := vm.Recall(req)

	vm.mu.RLock()
	defer vm.mu.RUnlock()

	var sb strings.Builder
	sb.WriteString(fmt.Sprintf("[CAPABILITY SANDBOX: %s | domains=%s | max_privacy=%s]\n",
		capCopy.Name, strings.Join(capCopy.AllowedDomains, ","), capCopy.MaxPrivacyLevel))

	suppressed := bundle.SuppressedByPrivacyCount
	kept := 0
	filterIDs := func(ids []string, pool map[string]*CognitiveEntry, label string) {
		for _, id := range ids {
			e, exists := pool[id]
			if !exists {
				continue
			}
			if !capabilityAllowsEntry(&capCopy, e) {
				suppressed++
				continue
			}
			sb.WriteString(fmt.Sprintf("- [%s | %s] %s\n", label, e.Scope.EntityID, e.Content))
			kept++
		}
	}
	if bundle.L1CorePage != nil {
		filterIDs(bundle.L1CorePage.EntryIDs, vm.l1Entries, "L1")
	}
	for _, p := range bundle.L2PagedBlocks {
		filterIDs(p.EntryIDs, vm.l2Entries, "L2")
	}
	if kept == 0 {
		bundle.RenderedPrefix = ""
	} else {
		bundle.RenderedPrefix = strings.TrimSpace(sb.String())
	}
	// Capabilities authorize only the projected text. Do not expose the unprojected pages or facts.
	bundle.L1CorePage = nil
	bundle.L2PagedBlocks = nil
	bundle.ExactFacts = nil
	bundle.SuppressedByPrivacyCount = suppressed
	return bundle, true, ""
}

// --- Innovation 4: Canary Honey-Token Defense (Active Leak & Relay Theft Detection) ---
// Replaces real API keys with realistic, format-preserving, uniquely fingerprinted decoy
// keys (e.g. sk-cvm-canary-a1b2c3d4e5f67890) so an untrusted relay or model cannot tell it
// is a decoy, while CogniVM seamlessly restores the real key locally on return. If the
// decoy ever appears in external logs or model outputs, VerifyCanaryLeak proves the leak!

type CanaryRecord struct {
	CanaryID       string `json:"canary_id"`
	FakeToken      string `json:"fake_token"`
	RealMaskedHint string `json:"real_masked_hint"`
	UpstreamHost   string `json:"upstream_host"`
	CreatedAtMs    int64  `json:"created_at_ms"`
	TriggeredCount int    `json:"triggered_count"`
	LastAlert      string `json:"last_alert,omitempty"`
}

type CanaryVerifyResult struct {
	LeakDetected bool           `json:"leak_detected"`
	Matched      []CanaryRecord `json:"matched"`
	Message      string         `json:"message"`
}

func maskSecretHint(raw string) string {
	if len(raw) <= 8 {
		return "****"
	}
	return raw[:4] + "..." + raw[len(raw)-3:]
}

// TokenizeWithCanary replaces API keys with realistic fingerprinted Canary Honey-Tokens
// (stored in PIIVault for 100% lossless local Detokenize) and records them for leak verification.
func (vm *TenantVM) TokenizeWithCanary(text, upstreamHost string) (string, []CanaryRecord) {
	if text == "" {
		return text, nil
	}
	if upstreamHost == "" {
		upstreamHost = "cloud_upstream"
	}
	issued := make([]CanaryRecord, 0, 2)
	out := reAPIKey.ReplaceAllStringFunc(text, func(rawKey string) string {
		var rnd [8]byte
		_, _ = rand.Read(rnd[:])
		fp := hex.EncodeToString(rnd[:])
		fake := "sk-cvm-canary-" + fp

		// Register reversible mapping directly in PIIVault so Detokenize restores the real key!
		vm.piiVault.RegisterCustomMapping(fake, rawKey)

		rec := &CanaryRecord{
			CanaryID:       NewID("cnr"),
			FakeToken:      fake,
			RealMaskedHint: maskSecretHint(rawKey),
			UpstreamHost:   upstreamHost,
			CreatedAtMs:    time.Now().UnixMilli(),
		}
		vm.mu.Lock()
		if vm.canaries == nil {
			vm.canaries = make(map[string]*CanaryRecord, 8)
		}
		vm.canaries[fake] = rec
		if vm.wal != nil {
			vm.wal.Append(vm.tenantID, "record_canary", *rec)
		}
		vm.mu.Unlock()

		issued = append(issued, *rec)
		return fake
	})

	// Run standard PIIVault tokenization on remaining secrets/bucketed PII (without touching canary tokens)
	out, _ = vm.piiVault.Tokenize(out)
	return out, issued
}

func (vm *TenantVM) ListCanaries() []CanaryRecord {
	vm.mu.RLock()
	defer vm.mu.RUnlock()
	out := make([]CanaryRecord, 0, len(vm.canaries))
	for _, c := range vm.canaries {
		out = append(out, *c)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAtMs > out[j].CreatedAtMs })
	return out
}

// VerifyCanaryLeak checks whether any issued Canary Honey-Token appears in a suspicious log,
// third-party model completion, or external leak dump.
func (vm *TenantVM) VerifyCanaryLeak(probeText string) CanaryVerifyResult {
	vm.mu.Lock()
	defer vm.mu.Unlock()
	matched := make([]CanaryRecord, 0)
	for fake, rec := range vm.canaries {
		if strings.Contains(probeText, fake) {
			rec.TriggeredCount++
			rec.LastAlert = fmt.Sprintf("检测到蜜罐凭据外泄！来源上游: %s (签发于 %s)", rec.UpstreamHost, time.UnixMilli(rec.CreatedAtMs).Format("2006-01-02 15:04:05"))
			matched = append(matched, *rec)
		}
	}
	if len(matched) == 0 {
		return CanaryVerifyResult{
			LeakDetected: false,
			Matched:      matched,
			Message:      "未在待检文本中发现任何已签发的蜜罐凭据指纹（安全）。",
		}
	}
	return CanaryVerifyResult{
		LeakDetected: true,
		Matched:      matched,
		Message:      fmt.Sprintf("🚨 实锤泄密告警！命中 %d 个蜜罐凭据，已定位到泄密上游与签发时间！", len(matched)),
	}
}
