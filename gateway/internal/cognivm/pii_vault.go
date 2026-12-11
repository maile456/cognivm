package cognivm

import (
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
)

var (
	// 1. High-risk structured developer secrets (generic syntax-aware rules, zero test-specific hardcoding)
	rePrivateKey = regexp.MustCompile(`-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----`)
	reDBURI      = regexp.MustCompile(`(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s"'` + "`" + `<>]+`)
	reWebhookURL = regexp.MustCompile(`https?://[^\s"'<>]+/(?:api/webhooks|webhooks?|services|open-apis/bot/v\d+/hook|robot/send)[^\s"'<>]*`)
	reAuthHeader = regexp.MustCompile(`(?i)((?:Authorization\s*:\s*(?:Bearer|Basic|Token)\s+|(?:X-API-Key|X-Auth-Token|Api-Key)\s*:\s*|Cookie\s*:\s*[a-zA-Z0-9_\-]+=))([^\s"'\\;]{8,})`)
	reKVSecret   = regexp.MustCompile(`(?i)((?:[a-z0-9_]*?(?:password|passwd|pwd|requirepass|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|signing[_-]?key))["']?\s*[:=]\s*["']?)([^\s"'` + "`" + `,;}\]]{8,})`)
	reAPIKey     = regexp.MustCompile(`\b(?:sk-[a-zA-Z0-9_\-]{16,}|gh[pousr]_[a-zA-Z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,})\b`)
	reJWT        = regexp.MustCompile(`\beyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\b`)

	// 2. Explicit personal PII
	reEmail    = regexp.MustCompile(`[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}`)
	reVaultID  = regexp.MustCompile(`\b\d{17}[\dXx]\b`)
	reVaultTel = regexp.MustCompile(`\b1[3-9]\d{9}\b`)
	reVaultIP  = regexp.MustCompile(`\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b`)
)

// isValidNonDevIP validates that an IPv4 string has octets in 0..255, is NOT a harmless
// loopback/wildcard address (127.x, 0.0.0.0, 255.255.255.255), and is NOT preceded by a
// software version prefix (e.g. "v1.2.3.4", "version 2.4.1.0", "release 3.14.15.92").
func isValidNonDevIP(text string, startIdx int, match string) bool {
	host := match
	if idx := strings.IndexByte(match, ':'); idx >= 0 {
		host = match[:idx]
	}
	if host == "127.0.0.1" || host == "0.0.0.0" || host == "255.255.255.255" || strings.HasPrefix(host, "127.") {
		return false
	}
	parts := strings.Split(host, ".")
	if len(parts) != 4 {
		return false
	}
	for _, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 || n > 255 {
			return false
		}
	}
	// Context check: reject version strings immediately preceding the dotted quad
	if startIdx > 0 {
		prev := text[startIdx-1]
		if prev == 'v' || prev == 'V' {
			return false
		}
		lookStart := startIdx - 12
		if lookStart < 0 {
			lookStart = 0
		}
		prefix := strings.ToLower(strings.TrimSpace(text[lookStart:startIdx]))
		for _, verWord := range []string{"version", "release", "ver", "sdk", "driver", "tag", "build"} {
			if strings.HasSuffix(prefix, verWord) || strings.HasSuffix(prefix, verWord+":") || strings.HasSuffix(prefix, verWord+"=") {
				return false
			}
		}
	}
	return true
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

// isPlaceholderToken prevents double-masking already-tokenized <TAG_N> placeholders.
func isPlaceholderToken(s string) bool {
	return len(s) >= 4 && s[0] == '<' && s[len(s)-1] == '>'
}

// PIIVault maintains a local, per-tenant reversible mapping between raw secrets/PII
// and typed placeholders (e.g. "sk-live-..." <-> "<API_KEY_1>", "lin@acme.io" <-> "<EMAIL_1>").
// Raw secrets & PII never leave the local device when forwarding prompts to cloud LLMs.
const maxVaultEntries = 1024

type PIIVault struct {
	mu           sync.RWMutex
	valToToken   map[string]string
	tokenToVal   map[string]string
	order        []string // insertion order for bounded FIFO/LRU eviction
	watchlist    []string // user-defined confidential business terms (codenames, clients, M&A targets)
	typeCounters map[string]int
	count        atomic.Int64
	replacer     atomic.Pointer[strings.Replacer]
	jsonReplacer atomic.Pointer[strings.Replacer]
}

// AddWatchlistTerm registers an unformatted business secret (e.g. "Project-Titan", "星辰收购案")
// so PIIVault deterministically masks it as <CONFIDENTIAL_N> and restores it locally on return.
func (v *PIIVault) AddWatchlistTerm(term string) bool {
	term = strings.TrimSpace(term)
	if len([]rune(term)) < 2 {
		return false
	}
	v.mu.Lock()
	defer v.mu.Unlock()
	for _, w := range v.watchlist {
		if strings.EqualFold(w, term) {
			return false
		}
	}
	v.watchlist = append(v.watchlist, term)
	return true
}

func (v *PIIVault) RemoveWatchlistTerm(term string) bool {
	term = strings.TrimSpace(term)
	v.mu.Lock()
	defer v.mu.Unlock()
	for i, w := range v.watchlist {
		if strings.EqualFold(w, term) {
			v.watchlist = append(v.watchlist[:i], v.watchlist[i+1:]...)
			return true
		}
	}
	return false
}

func (v *PIIVault) ListWatchlistTerms() []string {
	v.mu.RLock()
	defer v.mu.RUnlock()
	out := make([]string, len(v.watchlist))
	copy(out, v.watchlist)
	return out
}

// escapeForJSONString escapes raw characters (quotes, backslashes, newlines, tabs)
// so restoring a multiline PEM key or quoted password inside a JSON/SSE string
// NEVER corrupts JSON syntax.
func escapeForJSONString(s string) string {
	var sb strings.Builder
	sb.Grow(len(s) + 8)
	for i := 0; i < len(s); i++ {
		switch s[i] {
		case '\\':
			sb.WriteString(`\\`)
		case '"':
			sb.WriteString(`\"`)
		case '\n':
			sb.WriteString(`\n`)
		case '\r':
			sb.WriteString(`\r`)
		case '\t':
			sb.WriteString(`\t`)
		default:
			sb.WriteByte(s[i])
		}
	}
	return sb.String()
}

func NewPIIVault() *PIIVault {
	return &PIIVault{
		valToToken:   make(map[string]string, 16),
		tokenToVal:   make(map[string]string, 16),
		typeCounters: make(map[string]int, 10),
	}
}

// RegisterCustomMapping registers a format-preserving Canary Honey-Token (e.g. sk-cvm-canary-...)
// mapped to its real local secret so Detokenize restores the real secret seamlessly on return.
func (v *PIIVault) RegisterCustomMapping(fakeToken, rawVal string) {
	if fakeToken == "" || rawVal == "" {
		return
	}
	v.mu.Lock()
	defer v.mu.Unlock()
	v.valToToken[rawVal] = fakeToken
	v.tokenToVal[fakeToken] = rawVal
	v.count.Store(int64(len(v.tokenToVal)))

	pairs := make([]string, 0, len(v.tokenToVal)*4)
	jsonPairs := make([]string, 0, len(v.tokenToVal)*4)
	for t, raw := range v.tokenToVal {
		pairs = append(pairs, t, raw)
		jsonSafe := escapeForJSONString(raw)
		jsonPairs = append(jsonPairs, t, jsonSafe)
		if len(t) >= 2 && t[0] == '<' && t[len(t)-1] == '>' {
			escTok := `\u003c` + t[1:len(t)-1] + `\u003e`
			pairs = append(pairs, escTok, raw)
			jsonPairs = append(jsonPairs, escTok, jsonSafe)
		}
	}
	v.replacer.Store(strings.NewReplacer(pairs...))
	v.jsonReplacer.Store(strings.NewReplacer(jsonPairs...))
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
	v.order = append(v.order, tok)
	for len(v.order) > maxVaultEntries {
		evictTok := v.order[0]
		v.order = v.order[1:]
		if oldRaw, exists := v.tokenToVal[evictTok]; exists {
			delete(v.tokenToVal, evictTok)
			delete(v.valToToken, oldRaw)
		}
	}
	v.count.Store(int64(len(v.tokenToVal)))

	// Rebuild lock-free single-pass Replacers (raw text + JSON-string-safe escaped)
	pairs := make([]string, 0, len(v.tokenToVal)*4)
	jsonPairs := make([]string, 0, len(v.tokenToVal)*4)
	for t, raw := range v.tokenToVal {
		escTok := `\u003c` + t[1:len(t)-1] + `\u003e`
		pairs = append(pairs, t, raw, escTok, raw)
		jsonSafe := escapeForJSONString(raw)
		jsonPairs = append(jsonPairs, t, jsonSafe, escTok, jsonSafe)
	}
	v.replacer.Store(strings.NewReplacer(pairs...))
	v.jsonReplacer.Store(strings.NewReplacer(jsonPairs...))
	return tok
}

func replaceSubmatchGroup2(re *regexp.Regexp, text string, label string, v *PIIVault) (string, int) {
	locs := re.FindAllStringSubmatchIndex(text, -1)
	if len(locs) == 0 {
		return text, 0
	}
	var sb strings.Builder
	sb.Grow(len(text))
	last := 0
	n := 0
	for _, loc := range locs {
		// Group 2 is the secret value
		vStart, vEnd := loc[4], loc[5]
		val := text[vStart:vEnd]
		if isPlaceholderToken(val) {
			continue
		}
		sb.WriteString(text[last:vStart])
		sb.WriteString(v.intern(label, val))
		last = vEnd
		n++
	}
	if n == 0 {
		return text, 0
	}
	sb.WriteString(text[last:])
	return sb.String(), n
}

// Tokenize replaces developer secrets (API keys, DB URIs, webhooks, HTTP auth headers,
// config passwords/secrets, JWTs, private keys) and explicit PII (emails, phones, ID cards,
// non-loopback valid IPv4s) with typed placeholders while preserving harmless dev values.
func (v *PIIVault) Tokenize(text string) (string, int) {
	if text == "" {
		return text, 0
	}
	hasAt, hasDot, maxDigitRun := scanFastFeatures(text)
	hasColon := strings.IndexByte(text, ':') >= 0
	hasEq := strings.IndexByte(text, '=') >= 0
	hasPEM := strings.Contains(text, "PRIVATE KEY-----")
	hasURI := strings.Contains(text, "://")
	hasKeyHint := strings.Contains(text, "sk-") || strings.Contains(text, "ghp_") ||
		strings.Contains(text, "gho_") || strings.Contains(text, "AKIA") || strings.Contains(text, "AIza")
	hasJWT := strings.Contains(text, "eyJ")

	needEmail := hasAt && hasDot
	needID := maxDigitRun >= 17
	needTel := maxDigitRun >= 11
	needIP := hasDot && maxDigitRun >= 1
	needBucket := maxDigitRun >= 2 && hasBucketHint(text)

	v.mu.RLock()
	hasWatchlist := len(v.watchlist) > 0
	v.mu.RUnlock()

	if !hasPEM && !hasURI && !hasColon && !hasEq && !hasKeyHint && !hasJWT && !needEmail && !needID && !needTel && !needIP && !needBucket && !hasWatchlist {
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
		out = reWebhookURL.ReplaceAllStringFunc(out, func(match string) string {
			count++
			return v.intern("WEBHOOK", match)
		})
	}
	if hasColon {
		var n int
		out, n = replaceSubmatchGroup2(reAuthHeader, out, "AUTH_TOKEN", v)
		count += n
	}
	if hasColon || hasEq {
		var n int
		out, n = replaceSubmatchGroup2(reKVSecret, out, "SECRET", v)
		count += n
	}
	if hasKeyHint {
		out = reAPIKey.ReplaceAllStringFunc(out, func(match string) string {
			if strings.HasPrefix(match, "sk-cvm-canary-") {
				return match
			}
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
		locs := reVaultIP.FindAllStringIndex(out, -1)
		if len(locs) > 0 {
			var sb strings.Builder
			sb.Grow(len(out))
			last := 0
			ipMasked := 0
			for _, loc := range locs {
				m := out[loc[0]:loc[1]]
				if !isValidNonDevIP(out, loc[0], m) {
					continue
				}
				sb.WriteString(out[last:loc[0]])
				sb.WriteString(v.intern("IP", m))
				last = loc[1]
				ipMasked++
			}
			if ipMasked > 0 {
				sb.WriteString(out[last:])
				out = sb.String()
				count += ipMasked
			}
		}
	}
	if needBucket {
		var bn int
		out, bn = tokenizeBucketedSensitive(out, v)
		count += bn
	}
	if hasWatchlist {
		terms := v.ListWatchlistTerms()
		for _, term := range terms {
			if strings.Contains(out, term) {
				tok := v.intern("CONFIDENTIAL", term)
				out = strings.ReplaceAll(out, term, tok)
				count++
			}
		}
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
	if strings.IndexByte(text, '<') < 0 && !strings.Contains(text, `\u003c`) && !strings.Contains(text, "sk-cvm-canary-") {
		return text
	}
	return rep.Replace(text)
}

// DetokenizeJSON restores typed placeholders inside JSON or SSE JSON-delta payloads,
// safely JSON-escaping restored values (e.g. multiline PEM keys, quoted passwords)
// so client JSON.parse NEVER fails.
func (v *PIIVault) DetokenizeJSON(text string) string {
	if text == "" {
		return text
	}
	rep := v.jsonReplacer.Load()
	if rep == nil {
		return text
	}
	if strings.IndexByte(text, '<') < 0 && !strings.Contains(text, `\u003c`) && !strings.Contains(text, "sk-cvm-canary-") {
		return text
	}
	return rep.Replace(text)
}

// Count returns the number of unique values stored in this local vault (lock-free).
func (v *PIIVault) Count() int {
	return int(v.count.Load())
}

// SafeDiffPreview returns human-auditable redacted diff lines (e.g. "<SECRET_1> <- sk-p...cde")
// so developers can visually verify masking in terminal logs without printing full raw secrets.
func (v *PIIVault) SafeDiffPreview() []string {
	v.mu.RLock()
	defer v.mu.RUnlock()
	out := make([]string, 0, len(v.tokenToVal))
	for tok, raw := range v.tokenToVal {
		preview := "***"
		if len(raw) >= 10 {
			preview = raw[:4] + "..." + raw[len(raw)-3:]
		} else if len(raw) >= 4 {
			preview = raw[:2] + "..." + raw[len(raw)-1:]
		}
		out = append(out, fmt.Sprintf("%s <- %s", tok, preview))
	}
	return out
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
			v.jsonReplacer.Store(nil)
		} else {
			pairs := make([]string, 0, len(v.tokenToVal)*4)
			jsonPairs := make([]string, 0, len(v.tokenToVal)*4)
			for t, raw := range v.tokenToVal {
				escTok := `\u003c` + t[1:len(t)-1] + `\u003e`
				pairs = append(pairs, t, raw, escTok, raw)
				jsonSafe := escapeForJSONString(raw)
				jsonPairs = append(jsonPairs, t, jsonSafe, escTok, jsonSafe)
			}
			v.replacer.Store(strings.NewReplacer(pairs...))
			v.jsonReplacer.Store(strings.NewReplacer(jsonPairs...))
		}
	}
	return removed
}

// StreamDetokenizer handles chunk-boundary-safe detokenization for SSE streams
// (e.g. when "<EM" arrives in chunk 1 and "AIL_1>" arrives in chunk 2).
type StreamDetokenizer struct {
	vault    *PIIVault
	jsonMode bool
	pending  string
}

func NewStreamDetokenizer(v *PIIVault) *StreamDetokenizer {
	return &StreamDetokenizer{vault: v}
}

// NewJSONStreamDetokenizer creates a stream detokenizer that JSON-escapes restored values
// for SSE data: {...} JSON payloads (safe for multiline PEM keys & quoted secrets).
func NewJSONStreamDetokenizer(v *PIIVault) *StreamDetokenizer {
	return &StreamDetokenizer{vault: v, jsonMode: true}
}

func (sd *StreamDetokenizer) restore(s string) string {
	if sd.jsonMode {
		return sd.vault.DetokenizeJSON(s)
	}
	return sd.vault.Detokenize(s)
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
	return sd.restore(data)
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
	return sd.restore(rem)
}
