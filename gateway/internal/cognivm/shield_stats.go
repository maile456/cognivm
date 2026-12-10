package cognivm

import (
	"sync"
	"sync/atomic"
	"time"
)

// ShieldEvent records a single real-time privacy or secret interception event for the dashboard.
type ShieldEvent struct {
	TimestampMs int64  `json:"timestamp_ms"`
	Action      string `json:"action"` // "MASKED" | "HIJACKED" | "HIDDEN"
	Detail      string `json:"detail"`
	Count       int    `json:"count"`
	TokensSaved int64  `json:"tokens_saved"`
}

// ShieldSnapshot is the JSON payload served by GET /v1/shield/stats.
type ShieldSnapshot struct {
	SecretsBlockedToday  int64         `json:"secrets_blocked_today"`
	PrivateTurnsHijacked int64         `json:"private_turns_hijacked"`
	MemoriesSuppressed   int64         `json:"memories_suppressed"`
	TokensSavedTotal     int64         `json:"tokens_saved_total"`
	TotalRequestsGuarded int64         `json:"total_requests_guarded"`
	RecentEvents         []ShieldEvent `json:"recent_events"`
}

// ShieldStats tracks lock-free daily "bullet-dodging" counters so developers see
// immediate, tangible proof of every secret blocked and every token saved.
type ShieldStats struct {
	secretsBlocked  atomic.Int64
	turnsHijacked   atomic.Int64
	memSuppressed   atomic.Int64
	tokensSaved     atomic.Int64
	requestsGuarded atomic.Int64

	mu     sync.Mutex
	recent []ShieldEvent
}

func NewShieldStats() *ShieldStats {
	return &ShieldStats{recent: make([]ShieldEvent, 0, 20)}
}

func (s *ShieldStats) Record(action, detail string, blockedCount int, hijacked bool, suppressed int, tokensSaved int64) ShieldSnapshot {
	s.requestsGuarded.Add(1)
	if blockedCount > 0 {
		s.secretsBlocked.Add(int64(blockedCount))
	}
	if hijacked {
		s.turnsHijacked.Add(1)
	}
	if suppressed > 0 {
		s.memSuppressed.Add(int64(suppressed))
	}
	if tokensSaved > 0 {
		s.tokensSaved.Add(tokensSaved)
	}

	if blockedCount > 0 || hijacked || suppressed > 0 {
		ev := ShieldEvent{
			TimestampMs: time.Now().UnixMilli(),
			Action:      action,
			Detail:      detail,
			Count:       blockedCount,
			TokensSaved: tokensSaved,
		}
		s.mu.Lock()
		if len(s.recent) >= 20 {
			s.recent = append(s.recent[1:], ev)
		} else {
			s.recent = append(s.recent, ev)
		}
		s.mu.Unlock()
	}

	return s.Snapshot()
}

func (s *ShieldStats) Snapshot() ShieldSnapshot {
	s.mu.Lock()
	cp := make([]ShieldEvent, len(s.recent))
	copy(cp, s.recent)
	s.mu.Unlock()

	return ShieldSnapshot{
		SecretsBlockedToday:  s.secretsBlocked.Load(),
		PrivateTurnsHijacked: s.turnsHijacked.Load(),
		MemoriesSuppressed:   s.memSuppressed.Load(),
		TokensSavedTotal:     s.tokensSaved.Load(),
		TotalRequestsGuarded: s.requestsGuarded.Load(),
		RecentEvents:         cp,
	}
}
