package cognivm

import (
	"fmt"
	"regexp"
	"strings"
	"sync"
	"sync/atomic"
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

// Tokenize replaces explicit PII in text with typed placeholders and returns
// (sanitizedText, countOfReplacements).
// Clean text without '@', dots, or digit runs exits in ~15ns with zero allocations.
func (v *PIIVault) Tokenize(text string) (string, int) {
	if text == "" {
		return text, 0
	}
	hasAt, hasDot, maxDigitRun := scanFastFeatures(text)
	needEmail := hasAt && hasDot
	needID := maxDigitRun >= 17
	needTel := maxDigitRun >= 11
	needIP := hasDot && maxDigitRun >= 1

	if !needEmail && !needID && !needTel && !needIP {
		return text, 0
	}

	count := 0
	out := text
	if needEmail {
		out = reEmail.ReplaceAllStringFunc(out, func(match string) string {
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
			count++
			return v.intern("IP", match)
		})
	}
	return out, count
}

// Detokenize restores typed placeholders (both raw <TAG_N> and JSON-escaped \u003cTAG_N\u003e)
// back to their original local PII values in a single lock-free O(N) pass.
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

// Count returns the number of unique PII values stored in this local vault (lock-free).
func (v *PIIVault) Count() int {
	return int(v.count.Load())
}

// PurgeMatching removes any stored PII mapping whose raw value contains any of the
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

	// Check if the tail ends with a potentially incomplete placeholder (<... or \u003c...)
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
		// Also guard partial escape prefix like trailing `\`, `\u`, `\u0`, `\u00`, `\u003`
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
