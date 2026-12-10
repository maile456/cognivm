package cognivm

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"io"
	"time"
)

// EncryptedEvent is an immutable L3 Cold Ledger record encrypted with AES-256-GCM.
type EncryptedEvent struct {
	EventID    string
	LamportTS  uint64
	SessionID  string
	TrustTier  TrustTier
	Scope      ScopeHeader
	Status     EpistemicStatus
	ImpactMask uint64
	KeyID      string
	Nonce      []byte
	Ciphertext []byte
	Shredded   bool
	CreatedAt  int64
}

// ColdLedger stores AES-256-GCM encrypted events with per-event Crypto-Shredding.
// Concurrency is governed by the parent TenantVM lock (zero redundant nested locking).
type ColdLedger struct {
	lamport uint64
	vault   map[string][]byte
	events  []*EncryptedEvent
	byID    map[string]*EncryptedEvent
}

func NewColdLedger() *ColdLedger {
	return &ColdLedger{
		vault:  make(map[string][]byte, 32),
		events: make([]*EncryptedEvent, 0, 32),
		byID:   make(map[string]*EncryptedEvent, 32),
	}
}

func (l *ColdLedger) Append(sessionID string, tier TrustTier, scope ScopeHeader, status EpistemicStatus, impactMask uint64, content string) (*EncryptedEvent, error) {
	l.lamport++
	key := make([]byte, 32)
	if _, err := io.ReadFull(rand.Reader, key); err != nil {
		return nil, err
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err := io.ReadFull(rand.Reader, nonce); err != nil {
		return nil, err
	}
	ct := gcm.Seal(nil, nonce, []byte(content), nil)

	keyID := NewID("key")
	l.vault[keyID] = key

	ev := &EncryptedEvent{
		EventID:    NewID("evt"),
		LamportTS:  l.lamport,
		SessionID:  sessionID,
		TrustTier:  tier,
		Scope:      scope,
		Status:     status,
		ImpactMask: impactMask,
		KeyID:      keyID,
		Nonce:      nonce,
		Ciphertext: ct,
		Shredded:   false,
		CreatedAt:  time.Now().UnixMilli(),
	}
	l.events = append(l.events, ev)
	l.byID[ev.EventID] = ev
	return ev, nil
}

func (l *ColdLedger) Decrypt(eventID string) (string, bool) {
	ev, ok := l.byID[eventID]
	if !ok {
		return "", false
	}
	if ev.Shredded {
		return "<CRYPTO-SHREDDED>", true
	}
	key, exists := l.vault[ev.KeyID]
	if !exists {
		return "<CRYPTO-SHREDDED>", true
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return "", false
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return "", false
	}
	pt, err := gcm.Open(nil, ev.Nonce, ev.Ciphertext, nil)
	if err != nil {
		return "", false
	}
	return string(pt), true
}

// CryptoShred irreversibly deletes the AES-256 key, rendering ciphertext unrecoverable.
func (l *ColdLedger) CryptoShred(eventID string) bool {
	ev, ok := l.byID[eventID]
	if !ok || ev.Shredded {
		return false
	}
	delete(l.vault, ev.KeyID)
	ev.Shredded = true
	ev.Status = StatusRetracted
	return true
}

func (l *ColdLedger) ActiveEvents() []*EncryptedEvent {
	out := make([]*EncryptedEvent, 0, len(l.events))
	for _, ev := range l.events {
		if !ev.Shredded {
			out = append(out, ev)
		}
	}
	return out
}

func (l *ColdLedger) Counts() (active int, total int) {
	total = len(l.events)
	for _, ev := range l.events {
		if !ev.Shredded {
			active++
		}
	}
	return active, total
}
