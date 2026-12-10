package cognivm

import (
	"fmt"
	"regexp"
	"strings"
	"sync"
)

var (
	reEmail    = regexp.MustCompile(`[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}`)
	reVaultID  = regexp.MustCompile(`\b\d{17}[\dXx]\b`)
	reVaultTel = regexp.MustCompile(`\b1[3-9]\d{9}\b`)
	reVaultIP  = regexp.MustCompile(`\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b`)
)

// PIIVault maintains a local, per-tenant reversible mapping between raw PII values
// and typed placeholders (e.g. "lin@example.com" <-> "<EMAIL_1>").
// Raw PII never leaves the local device when forwarding prompts to cloud LLMs.
type PIIVault struct {
	mu           sync.RWMutex
	valToToken   map[string]string
	tokenToVal   map[string]string
	typeCounters map[string]int
}

func NewPIIVault() *PIIVault {
	return &PIIVault{
		valToToken:   make(map[string]string, 16),
		tokenToVal:   make(map[string]string, 16),
		typeCounters: make(map[string]int, 6),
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
	return tok
}

// Tokenize replaces explicit PII in text with typed placeholders and returns
// (sanitizedText, countOfReplacements).
func (v *PIIVault) Tokenize(text string) (string, int) {
	if text == "" {
		return text, 0
	}
	count := 0
	rules := []struct {
		label string
		re    *regexp.Regexp
	}{
		{"EMAIL", reEmail},
		{"ID_CARD", reVaultID},
		{"PHONE", reVaultTel},
		{"IP", reVaultIP},
	}

	out := text
	for _, r := range rules {
		out = r.re.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern(r.label, match)
		})
	}
	return out, count
}

// Detokenize restores typed placeholders (both raw <TAG_N> and JSON-escaped \u003cTAG_N\u003e)
// back to their original local PII values.
func (v *PIIVault) Detokenize(text string) string {
	if text == "" || (!strings.Contains(text, "<") && !strings.Contains(text, `\u003c`)) {
		return text
	}
	v.mu.RLock()
	defer v.mu.RUnlock()
	out := text
	for tok, raw := range v.tokenToVal {
		if strings.Contains(out, tok) {
			out = strings.ReplaceAll(out, tok, raw)
		}
		escaped := `\u003c` + tok[1:len(tok)-1] + `\u003e`
		if strings.Contains(out, escaped) {
			out = strings.ReplaceAll(out, escaped, raw)
		}
	}
	return out
}

// Count returns the number of unique PII values stored in this local vault.
func (v *PIIVault) Count() int {
	v.mu.RLock()
	defer v.mu.RUnlock()
	return len(v.tokenToVal)
}
