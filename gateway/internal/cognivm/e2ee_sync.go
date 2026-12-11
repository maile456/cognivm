package cognivm

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strings"
	"time"
)

// --- Innovation 5: E2EE Zero-Knowledge Cross-Device Sync ---
// Encrypts the entire tenant memory bundle (L1, L2, ExactFacts, ImmunityRules) locally
// using PBKDF2-HMAC-SHA256 (100,000 iterations) + AES-256-GCM authenticated encryption.
// The resulting opaque blob can be safely stored in any untrusted cloud (GitHub private repo,
// WebDAV, S3, iCloud) with zero plaintext leakage of contents, tags, or filenames.

type E2EESyncBlob struct {
	Version        string `json:"version"`
	KDF            string `json:"kdf"`
	Iterations     int    `json:"iterations"`
	SaltHex        string `json:"salt_hex"`
	NonceHex       string `json:"nonce_hex"`
	CiphertextB64  string `json:"ciphertext_b64"`
	ChecksumSHA256 string `json:"checksum_sha256"`
	CreatedAt      string `json:"created_at"`
}

type e2eePayload struct {
	Version       string           `json:"version"`
	TenantID      string           `json:"tenant_id"`
	L1Entries     []CognitiveEntry `json:"l1_entries"`
	L2Entries     []CognitiveEntry `json:"l2_entries"`
	ExactFacts    []ExactFact      `json:"exact_facts"`
	ImmunityRules []ImmunityRule   `json:"immunity_rules"`
}

// pbkdf2SHA256 implements RFC 2898 PBKDF2-HMAC-SHA256 using only Go stdlib (zero external deps).
func pbkdf2SHA256(password, salt []byte, iter, keyLen int) []byte {
	hashLen := sha256.Size
	numBlocks := (keyLen + hashLen - 1) / hashLen
	dk := make([]byte, 0, numBlocks*hashLen)
	var blockBuf [4]byte
	for block := 1; block <= numBlocks; block++ {
		mac := hmac.New(sha256.New, password)
		mac.Write(salt)
		binary.BigEndian.PutUint32(blockBuf[:], uint32(block))
		mac.Write(blockBuf[:])
		u := mac.Sum(nil)
		t := make([]byte, len(u))
		copy(t, u)
		for i := 1; i < iter; i++ {
			mac.Reset()
			mac.Write(u)
			u = mac.Sum(nil)
			for j := range t {
				t[j] ^= u[j]
			}
		}
		dk = append(dk, t...)
	}
	return dk[:keyLen]
}

const e2eeIterations = 100000

// ExportEncryptedSyncBlob produces a zero-knowledge AES-256-GCM ciphertext blob.
func (vm *TenantVM) ExportEncryptedSyncBlob(passphrase string) (E2EESyncBlob, error) {
	if len(strings.TrimSpace(passphrase)) < 6 {
		return E2EESyncBlob{}, errors.New("passphrase must be at least 6 characters")
	}
	snap := vm.Snapshot()
	payload := e2eePayload{
		Version:       "cognivm-e2ee-v1",
		TenantID:      snap.Stats.TenantID,
		L1Entries:     snap.L1Entries,
		L2Entries:     snap.L2Entries,
		ExactFacts:    snap.ExactFacts,
		ImmunityRules: vm.ListImmunityRules(),
	}
	plaintext, err := json.Marshal(payload)
	if err != nil {
		return E2EESyncBlob{}, err
	}

	salt := make([]byte, 16)
	if _, err := rand.Read(salt); err != nil {
		return E2EESyncBlob{}, err
	}
	key := pbkdf2SHA256([]byte(passphrase), salt, e2eeIterations, 32)
	block, err := aes.NewCipher(key)
	if err != nil {
		return E2EESyncBlob{}, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return E2EESyncBlob{}, err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err := rand.Read(nonce); err != nil {
		return E2EESyncBlob{}, err
	}
	ciphertext := gcm.Seal(nil, nonce, plaintext, []byte("cognivm-e2ee-v1"))
	sum := sha256.Sum256(ciphertext)

	return E2EESyncBlob{
		Version:        "cognivm-e2ee-v1",
		KDF:            "PBKDF2-HMAC-SHA256",
		Iterations:     e2eeIterations,
		SaltHex:        hex.EncodeToString(salt),
		NonceHex:       hex.EncodeToString(nonce),
		CiphertextB64:  base64.StdEncoding.EncodeToString(ciphertext),
		ChecksumSHA256: hex.EncodeToString(sum[:]),
		CreatedAt:      time.Now().UTC().Format(time.RFC3339),
	}, nil
}

// ImportEncryptedSyncBlob decrypts an E2EE blob locally with the user's passphrase
// (failing closed on wrong passphrase or tampered ciphertext) and merges into TenantVM.
func (vm *TenantVM) ImportEncryptedSyncBlob(passphrase string, blob E2EESyncBlob) (ImportReport, error) {
	salt, err := hex.DecodeString(blob.SaltHex)
	if err != nil || len(salt) != 16 {
		return ImportReport{}, errors.New("invalid salt")
	}
	nonce, err := hex.DecodeString(blob.NonceHex)
	if err != nil {
		return ImportReport{}, errors.New("invalid nonce")
	}
	ciphertext, err := base64.StdEncoding.DecodeString(blob.CiphertextB64)
	if err != nil {
		return ImportReport{}, errors.New("invalid ciphertext base64")
	}
	if blob.ChecksumSHA256 != "" {
		sum := sha256.Sum256(ciphertext)
		if hex.EncodeToString(sum[:]) != blob.ChecksumSHA256 {
			return ImportReport{}, errors.New("ciphertext checksum mismatch (tampered blob)")
		}
	}

	iter := blob.Iterations
	if iter < 10000 {
		iter = e2eeIterations
	}
	key := pbkdf2SHA256([]byte(passphrase), salt, iter, 32)
	block, err := aes.NewCipher(key)
	if err != nil {
		return ImportReport{}, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return ImportReport{}, err
	}
	plaintext, err := gcm.Open(nil, nonce, ciphertext, []byte("cognivm-e2ee-v1"))
	if err != nil {
		return ImportReport{}, errors.New("decryption failed: wrong passphrase or tampered ciphertext")
	}

	var payload e2eePayload
	if err := json.Unmarshal(plaintext, &payload); err != nil {
		return ImportReport{}, err
	}

	// Merge via standard SPCS-gated import path
	bundleJSON, _ := json.Marshal(ExportBundle{
		Version:    payload.Version,
		TenantID:   payload.TenantID,
		L1Entries:  payload.L1Entries,
		L2Entries:  payload.L2Entries,
		ExactFacts: payload.ExactFacts,
	})
	rep := vm.ImportMemories(ImportRequest{Format: "json_bundle", Text: string(bundleJSON)})
	for _, r := range payload.ImmunityRules {
		vm.AddImmunityRule(r.Trigger, r.Forbidden, r.Preferred)
	}
	return rep, nil
}

// --- Point-in-Time Historical Snapshot Query (Bi-Temporal Time-Travel View) ---
// Reconstructs the exact set of active memories that were valid at historical timestamp `tsMs`.

type PointInTimeSnapshot struct {
	AsOfMs    int64            `json:"as_of_ms"`
	AsOfISO   string           `json:"as_of_iso"`
	L1Entries []CognitiveEntry `json:"l1_entries"`
	L2Entries []CognitiveEntry `json:"l2_entries"`
}

func (vm *TenantVM) SnapshotAt(tsMs int64) PointInTimeSnapshot {
	if tsMs <= 0 {
		tsMs = time.Now().UnixMilli()
	}
	vm.mu.RLock()
	defer vm.mu.RUnlock()

	l1Map := make(map[string]CognitiveEntry, len(vm.l1Entries))
	l2Map := make(map[string]CognitiveEntry, len(vm.l2Entries))

	// Start with current entries created at or before tsMs
	for id, e := range vm.l1Entries {
		if e.CreatedAtMs <= tsMs {
			l1Map[id] = *e
		}
	}
	for id, e := range vm.l2Entries {
		if e.CreatedAtMs <= tsMs {
			l2Map[id] = *e
		}
	}

	// Reverse any supersedes/edits that happened AFTER tsMs!
	for i := len(vm.supersededHistory) - 1; i >= 0; i-- {
		rec := vm.supersededHistory[i]
		if rec.TimestampMs <= tsMs {
			continue
		}
		// Remove the newer entry if it replaced the old one
		if rec.NewEntryID != "" && rec.NewEntryID != rec.OldEntry.EntryID {
			delete(l1Map, rec.NewEntryID)
			delete(l2Map, rec.NewEntryID)
		}
		// Restore the older entry if it existed at or before tsMs
		if rec.OldEntry.CreatedAtMs <= tsMs {
			if rec.OldTier == TierL1Core {
				l1Map[rec.OldEntry.EntryID] = rec.OldEntry
			} else {
				l2Map[rec.OldEntry.EntryID] = rec.OldEntry
			}
		}
	}

	l1Out := make([]CognitiveEntry, 0, len(l1Map))
	for _, e := range l1Map {
		l1Out = append(l1Out, e)
	}
	l2Out := make([]CognitiveEntry, 0, len(l2Map))
	for _, e := range l2Map {
		l2Out = append(l2Out, e)
	}
	return PointInTimeSnapshot{
		AsOfMs:    tsMs,
		AsOfISO:   time.UnixMilli(tsMs).UTC().Format(time.RFC3339),
		L1Entries: l1Out,
		L2Entries: l2Out,
	}
}
