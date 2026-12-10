package cognivm

// byteDFA is a flat, zero-allocation Aho-Corasick Deterministic Finite Automaton
// over raw UTF-8 bytes with inline ASCII case-folding (A-Z -> a-z).
// Because every state precomputes all 256 transitions, runtime matching requires
// zero fail-link chasing, zero heap allocations, and strictly O(N) time.
type byteDFA struct {
	trans   [][256]int32
	outMask []uint64
}

func newByteDFA(patterns []struct {
	pat string
	bit uint64
}) *byteDFA {
	// Start with root state 0.
	trans := make([][256]int32, 1, 256)
	outMask := make([]uint64, 1, 256)

	// 1. Insert all patterns into trie (ASCII lowercased).
	for _, p := range patterns {
		if len(p.pat) == 0 {
			continue
		}
		cur := int32(0)
		for i := 0; i < len(p.pat); i++ {
			b := p.pat[i]
			if b >= 'A' && b <= 'Z' {
				b += 32
			}
			nxt := trans[cur][b]
			if nxt == 0 {
				nxt = int32(len(trans))
				trans = append(trans, [256]int32{})
				outMask = append(outMask, 0)
				trans[cur][b] = nxt
			}
			cur = nxt
		}
		outMask[cur] |= p.bit
	}

	// 2. BFS to build failure links and complete the DFA transition table.
	fail := make([]int32, len(trans))
	queue := make([]int32, 0, len(trans))
	for b := 0; b < 256; b++ {
		if nxt := trans[0][b]; nxt != 0 {
			queue = append(queue, nxt)
		}
	}

	for head := 0; head < len(queue); head++ {
		u := queue[head]
		f := fail[u]
		outMask[u] |= outMask[f]
		for b := 0; b < 256; b++ {
			v := trans[u][b]
			if v != 0 {
				fail[v] = trans[f][b]
				queue = append(queue, v)
			} else {
				// Direct DFA shortcut: no fail-link chasing at runtime!
				trans[u][b] = trans[f][b]
			}
		}
	}

	return &byteDFA{
		trans:   trans,
		outMask: outMask,
	}
}

// MatchMask scans text in a single O(len(text)) pass with zero allocations
// and returns the bitwise OR of all matched pattern bits.
func (d *byteDFA) MatchMask(text string) uint64 {
	var state int32
	var matched uint64
	trans := d.trans
	out := d.outMask
	for i := 0; i < len(text); i++ {
		b := text[i]
		if b >= 'A' && b <= 'Z' {
			b += 32
		}
		state = trans[state][b]
		matched |= out[state]
	}
	return matched
}

// scanFastFeatures does a single zero-alloc byte pass to detect ASCII structural hints
// so expensive regexes (Email, ID card, Phone, IP, Bank) can be skipped in ~15ns on clean text.
func scanFastFeatures(text string) (hasAt bool, hasDot bool, maxDigitRun int) {
	curRun := 0
	for i := 0; i < len(text); i++ {
		b := text[i]
		if b >= '0' && b <= '9' {
			curRun++
			if curRun > maxDigitRun {
				maxDigitRun = curRun
			}
		} else {
			curRun = 0
			if b == '@' {
				hasAt = true
			} else if b == '.' {
				hasDot = true
			}
		}
	}
	return
}
