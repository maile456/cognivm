package cognivm

import (
	"fmt"
	"regexp"
	"strings"
	"sync"
	"sync/atomic"
)

var (
	// Developer high-risk secrets (highest priority — masked BEFORE generic PII)
	rePrivateKey = regexp.MustCompile(`-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----`)
	reDBURI      = regexp.MustCompile(`(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s"'` + "`" + `<>]+`)
	reAPIKey     = regexp.MustCompile(`\b(?:sk-[a-zA-Z0-9_\-]{16,}|gh[pousr]_[a-zA-Z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,})\b`)
	reJWT        = regexp.MustCompile(`\beyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\b`)

	// Explicit personal PII
	reEmail    = regexp.MustCompile(`[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}`)
	reVaultID  = regexp.MustCompile(`\b\d{17}[\dXx]\b`)
	reVaultTel = regexp.MustCompile(`\b1[3-9]\d{9}\b`)
	reVaultIP  = regexp.MustCompile(`\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b`)
)

// isDevSafeIP returns true for harmless local/loopback/wildcard IPs used in code & debugging,
// ensuring CogniVM NEVER breaks developer workflows when pasting logs or code snippets.
func isDevSafeIP(ip string) bool {
	host := ip
	if idx := strings.IndexByte(ip, ':'); idx >= 0 {
		host = ip[:idx]
	}
	return host == "127.0.0.1" || host == "0.0.0.0" || host == "255.255.255.255" || strings.HasPrefix(host, "127.")
}

// isDevSafeEmail returns true for RFC 2606 / placeholder test emails commonly found in code.
func isDevSafeEmail(email string) bool {
	low := strings.ToLower(email)
	return strings.HasSuffix(low, "@example.com") ||
		strings.HasSuffix(low, "@example.org") ||
		strings.HasSuffix(low, "@example.net") ||
		strings.HasSuffix(low, "@localhost") ||
		strings.HasSuffix(low, "@test.local")
}

// PIIVault maintains a local, per-tenant reversible mapping between raw secrets/PII
// and typed placeholders (e.g. "sk-live-..." <-> "<API_KEY_1>", "lin@corp.com" <-> "<EMAIL_1>").
// Raw secrets & PII never leave the local device when forwarding prompts to cloud LLMs.
// Uses single-pass byte pre-filtering for Tokenize and a lock-free atomic strings.Replacer for Detokenize.
type PIIVault struct {
	mu           sync.RWMutex
	valToToken   map[string]string
	tokenToVal   map[string]string
	typeCounters map[string]int
	count        atomic.Int64
	replacer     atomic.Pointer[strings.Replacer]
}

func NewPIIVault() *PIIVault {
	return &PIIVault{
		valToToken:   make(map[string]string, 16),
		tokenToVal:   make(map[string]string, 16),
		typeCounters: make(map[string]int, 8),
	}
}

func (v *PIIVault) intern(piiType, rawVal string) string {
	v.mu.RLock()
	tok, ok := v.valToToken[rawVal]
	v.mu.RUnlock()
	if ok {
		return tok
	}

	v.mu.Lock()
	defer v.mu.Unlock()
	if tok, ok = v.valToToken[rawVal]; ok {
		return tok
	}
	v.typeCounters[piiType]++
	tok = fmt.Sprintf("<%s_%d>", piiType, v.typeCounters[piiType])
	v.valToToken[rawVal] = tok
	v.tokenToVal[tok] = rawVal
	v.count.Store(int64(len(v.tokenToVal)))

	// Rebuild lock-free single-pass Replacer covering both raw <TAG_N> and JSON-escaped \u003cTAG_N\u003e.
	pairs := make([]string, 0, len(v.tokenToVal)*4)
	for t, raw := range v.tokenToVal {
		pairs = append(pairs, t, raw)
		pairs = append(pairs, `\u003c`+t[1:len(t)-1]+`\u003e`, raw)
	}
	v.replacer.Store(strings.NewReplacer(pairs...))
	return tok
}

// Tokenize replaces developer secrets (API keys, DB URIs, JWTs, private keys) and explicit PII
// (emails, phones, ID cards, non-loopback IPs) with typed placeholders while preserving
// harmless dev placeholders (127.0.0.1, 0.0.0.0, @example.com) to avoid breaking code debugging.
func (v *PIIVault) Tokenize(text string) (string, int) {
	if text == "" {
		return text, 0
	}
	hasAt, hasDot, maxDigitRun := scanFastFeatures(text)
	hasPEM := strings.Contains(text, "PRIVATE KEY-----")
	hasURI := strings.Contains(text, "://")
	hasKeyHint := strings.Contains(text, "sk-") || strings.Contains(text, "ghp_") ||
		strings.Contains(text, "gho_") || strings.Contains(text, "AKIA") || strings.Contains(text, "AIza")
	hasJWT := strings.Contains(text, "eyJ")

	needEmail := hasAt && hasDot
	needID := maxDigitRun >= 17
	needTel := maxDigitRun >= 11
	needIP := hasDot && maxDigitRun >= 1

	if !hasPEM && !hasURI && !hasKeyHint && !hasJWT && !needEmail && !needID && !needTel && !needIP {
		return text, 0
	}

	count := 0
	out := text
	if hasPEM {
		out = rePrivateKey.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("PRIVATE_KEY", match)
		})
	}
	if hasURI {
		out = reDBURI.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("DB_URI", match)
		})
	}
	if hasKeyHint {
		out = reAPIKey.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("API_KEY", match)
		})
	}
	if hasJWT {
		out = reJWT.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("JWT", match)
		})
	}
	if needEmail {
		out = reEmail.ReplaceAllStringFunc(out, func(match string) string {
			if isDevSafeEmail(match) {
				return match
			}
			count++
			return v.intern("EMAIL", match)
		})
	}
	if needID {
		out = reVaultID.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("ID_CARD", match)
		})
	}
	if needTel {
		out = reVaultTel.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("PHONE", match)
		})
	}
	if needIP {
		out = reVaultIP.ReplaceAllStringFunc(out, func(match string) string {
			if isDevSafeIP(match) {
				return match
			}
			count++
			return v.intern("IP", match)
		})
	}
	return out, count
}

// Detokenize restores typed placeholders (both raw <TAG_N> and JSON-escaped \u003cTAG_N\u003e)
// back to their original local PII/secret values in a single lock-free O(N) pass.
func (v *PIIVault) Detokenize(text string) string {
	if text == "" {
		return text
	}
	rep := v.replacer.Load()
	if rep == nil {
		return text
	}
	if strings.IndexByte(text, '<') < 0 && !strings.Contains(text, `\u003c`) {
		return text
	}
	return rep.Replace(text)
}

// Count returns the number of unique values stored in this local vault (lock-free).
func (v *PIIVault) Count() int {
	return int(v.count.Load())
}

// PurgeMatching removes any stored mapping whose raw value contains any of the
// given case-insensitive terms (used during Zero-Ripple Unlearning).
func (v *PIIVault) PurgeMatching(terms []string) int {
	if len(terms) == 0 || v.count.Load() == 0 {
		return 0
	}
	lowerTerms := make([]string, 0, len(terms))
	for _, t := range terms {
		if s := strings.ToLower(strings.TrimSpace(t)); s != "" {
			lowerTerms = append(lowerTerms, s)
		}
	}
	if len(lowerTerms) == 0 {
		return 0
	}

	v.mu.Lock()
	defer v.mu.Unlock()
	removed := 0
	for raw, tok := range v.valToToken {
		rawL := strings.ToLower(raw)
		for _, lt := range lowerTerms {
			if strings.Contains(rawL, lt) {
				delete(v.valToToken, raw)
				delete(v.tokenToVal, tok)
				removed++
				break
			}
		}
	}
	if removed > 0 {
		v.count.Store(int64(len(v.tokenToVal)))
		if len(v.tokenToVal) == 0 {
			v.replacer.Store(nil)
		} else {
			pairs := make([]string, 0, len(v.tokenToVal)*4)
			for t, raw := range v.tokenToVal {
				pairs = append(pairs, t, raw)
				pairs = append(pairs, `\u003c`+t[1:len(t)-1]+`\u003e`, raw)
			}
			v.replacer.Store(strings.NewReplacer(pairs...))
		}
	}
	return removed
}

// StreamDetokenizer handles chunk-boundary-safe detokenization for SSE streams
// (e.g. when "<EM" arrives in chunk 1 and "AIL_1>" arrives in chunk 2).
type StreamDetokenizer struct {
	vault   *PIIVault
	pending string
}

func NewStreamDetokenizer(v *PIIVault) *StreamDetokenizer {
	return &StreamDetokenizer{vault: v}
}

// Feed processes an incoming stream chunk and returns the safe detokenized output ready to flush.
func (sd *StreamDetokenizer) Feed(chunk string) string {
	if sd.vault == nil || sd.vault.Count() == 0 {
		return chunk
	}
	data := sd.pending + chunk
	sd.pending = ""

	const maxTokenLen = 32
	tailStart := len(data) - maxTokenLen
	if tailStart < 0 {
		tailStart = 0
	}
	tail := data[tailStart:]

	holdIdx := -1
	if idx := strings.LastIndexByte(tail, '<'); idx >= 0 {
		if strings.IndexByte(tail[idx:], '>') < 0 {
			holdIdx = tailStart + idx
		}
	}
	if idx := strings.LastIndex(tail, `\u003c`); idx >= 0 {
		if !strings.Contains(tail[idx:], `\u003e`) {
			cand := tailStart + idx
			if holdIdx < 0 || cand > holdIdx {
				holdIdx = cand
			}
		}
	} else {
		for _, pfx := range []string{`\u003`, `\u00`, `\u0`, `\u`, `\`} {
			if strings.HasSuffix(data, pfx) {
				cand := len(data) - len(pfx)
				if holdIdx < 0 || cand < holdIdx {
					holdIdx = cand
				}
				break
			}
		}
	}

	if holdIdx >= 0 {
		sd.pending = data[holdIdx:]
		data = data[:holdIdx]
	}
	if data == "" {
		return ""
	}
	return sd.vault.Detokenize(data)
}

// Flush emits any remaining buffered bytes at EOF.
func (sd *StreamDetokenizer) Flush() string {
	if sd.pending == "" {
		return ""
	}
	rem := sd.pending
	sd.pending = ""
	if sd.vault == nil || sd.vault.Count() == 0 {
		return rem
	}
	return sd.vault.Detokenize(rem)
}
