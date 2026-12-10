package cognivm

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

// Bidirectional Markdown / Git Vault Mirror (OpenMyMemo + Letta MemFS sovereignty
// combined with CogniVM's non-bypassable Go proxy and SPCS v1.0 privacy gate).
// Projects L1 redlines, L2 preferences, and ExactFacts to ~/.cognivm/vault/<tenant>/*.md
// so humans can inspect, edit in VS Code/Obsidian, and version with Git, then hot-sync back.

type VaultFileMeta struct {
	Name       string `json:"name"`
	Path       string `json:"path"`
	SizeBytes  int64  `json:"size_bytes"`
	ModifiedAt string `json:"modified_at"`
}

type VaultStatusReport struct {
	VaultDir   string          `json:"vault_dir"`
	Exists     bool            `json:"exists"`
	Files      []VaultFileMeta `json:"files"`
	L1Preview  string          `json:"l1_preview,omitempty"`
	L2Preview  string          `json:"l2_preview,omitempty"`
}

type VaultSyncReport struct {
	Direction    string   `json:"direction"` // export | import | both
	VaultDir     string   `json:"vault_dir"`
	FilesWritten []string `json:"files_written,omitempty"`
	Imported     int      `json:"imported"`
	BlockedS4    int      `json:"blocked_s4"`
	SkippedDup   int      `json:"skipped_dup"`
	FactsSynced  int      `json:"facts_synced"`
	SyncedAt     string   `json:"synced_at"`
}

func safeTenantDirName(tenantID string) string {
	clean := strings.Map(func(r rune) rune {
		if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '-' || r == '_' {
			return r
		}
		return '_'
	}, strings.TrimSpace(tenantID))
	if clean == "" {
		return "default"
	}
	return clean
}

func (vm *TenantVM) tenantVaultDir(baseDir string) string {
	if strings.TrimSpace(baseDir) == "" {
		home, _ := os.UserHomeDir()
		baseDir = filepath.Join(home, ".cognivm", "vault")
	}
	return filepath.Join(baseDir, safeTenantDirName(vm.tenantID))
}

func writeFileAtomic(path string, content string) error {
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, []byte(content), 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// ExportToVault writes clean, Git-friendly Markdown files for L1, L2, and ExactFacts.
// S4 critical privacy entries are never written.
func (vm *TenantVM) ExportToVault(baseDir string) (VaultSyncReport, error) {
	dir := vm.tenantVaultDir(baseDir)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return VaultSyncReport{}, err
	}
	snap := vm.Snapshot()
	nowStr := time.Now().UTC().Format(time.RFC3339)

	// 1. L1-redlines.md
	var l1b strings.Builder
	l1b.WriteString("---\n")
	l1b.WriteString(fmt.Sprintf("tenant: %s\ntier: l1_core\nupdated_at: %s\n---\n\n", snap.Stats.TenantID, nowStr))
	l1b.WriteString("# L1 Hard Constraints & Redlines\n\n")
	l1b.WriteString("> Edit or add bullet points below, then run Vault Sync to hot-reload into CogniVM.\n\n")
	for _, e := range snap.L1Entries {
		if e.PrivacyLevel == PrivacyS4 {
			continue
		}
		l1b.WriteString(fmt.Sprintf("- [%s | %s] %s\n", e.PrivacyLevel, e.Scope.EntityID, e.Content))
	}

	// 2. L2-preferences.md
	var l2b strings.Builder
	l2b.WriteString("---\n")
	l2b.WriteString(fmt.Sprintf("tenant: %s\ntier: l2_paged\nupdated_at: %s\n---\n\n", snap.Stats.TenantID, nowStr))
	l2b.WriteString("# L2 On-Demand Preferences & Context\n\n")
	for _, e := range snap.L2Entries {
		if e.PrivacyLevel == PrivacyS4 {
			continue
		}
		tags := strings.Join(e.ImpactTags, ",")
		l2b.WriteString(fmt.Sprintf("- [%s | %s | #%s] %s\n", e.PrivacyLevel, e.Scope.EntityID, tags, e.Content))
	}

	// 3. exact-facts.md
	var fb strings.Builder
	fb.WriteString("---\n")
	fb.WriteString(fmt.Sprintf("tenant: %s\ntier: exact_facts\nupdated_at: %s\n---\n\n", snap.Stats.TenantID, nowStr))
	fb.WriteString("# Lossless Exact Symbolic Facts\n\n")
	for _, f := range snap.ExactFacts {
		fb.WriteString(fmt.Sprintf("- **%s**: `%s` (%s)\n", f.Key, f.Value, f.Category))
	}

	// 4. README.md
	var rb strings.Builder
	rb.WriteString(fmt.Sprintf("# CogniVM Vault — `%s`\n\n", snap.Stats.TenantID))
	rb.WriteString("This folder is a **bidirectional Markdown mirror** of your local CogniVM memory kernel.\n")
	rb.WriteString("You can open it in Obsidian / VS Code or version it with `git init`.\n\n")
	rb.WriteString(fmt.Sprintf("- **L1 Redlines**: %d entries (`L1-redlines.md`)\n", len(snap.L1Entries)))
	rb.WriteString(fmt.Sprintf("- **L2 Preferences**: %d entries (`L2-preferences.md`)\n", len(snap.L2Entries)))
	rb.WriteString(fmt.Sprintf("- **Exact Facts**: %d entries (`exact-facts.md`)\n", len(snap.ExactFacts)))
	rb.WriteString(fmt.Sprintf("- **Last Exported**: %s\n", nowStr))

	files := map[string]string{
		"L1-redlines.md":    l1b.String(),
		"L2-preferences.md": l2b.String(),
		"exact-facts.md":    fb.String(),
		"README.md":         rb.String(),
	}
	written := make([]string, 0, len(files))
	for name, body := range files {
		full := filepath.Join(dir, name)
		if err := writeFileAtomic(full, body); err != nil {
			return VaultSyncReport{}, err
		}
		written = append(written, name)
	}

	return VaultSyncReport{
		Direction:    "export",
		VaultDir:     dir,
		FilesWritten: written,
		SyncedAt:     nowStr,
	}, nil
}

var (
	reVaultMetaPrefix = regexp.MustCompile(`^\[([^\]]+)\]\s*(.+)$`)
	reVaultFactLine   = regexp.MustCompile(`^\*\*([^*]+)\*\*\s*[:：]\s*` + "`" + `([^` + "`" + `]+)` + "`" + `(?:\s*\(([^)]+)\))?`)
)

func stripFrontmatter(md string) string {
	lines := strings.Split(strings.ReplaceAll(md, "\r\n", "\n"), "\n")
	if len(lines) > 0 && strings.TrimSpace(lines[0]) == "---" {
		for i := 1; i < len(lines); i++ {
			if strings.TrimSpace(lines[i]) == "---" {
				return strings.Join(lines[i+1:], "\n")
			}
		}
	}
	return md
}

func parseVaultBullet(raw string) (entityID, content string) {
	entityID = "user:self"
	cleaned := cleanRuleLine(raw)
	if cleaned == "" || strings.HasPrefix(cleaned, ">") {
		return entityID, ""
	}
	if m := reVaultMetaPrefix.FindStringSubmatch(cleaned); len(m) == 3 {
		metaParts := strings.Split(m[1], "|")
		if len(metaParts) >= 2 {
			ent := strings.TrimSpace(metaParts[1])
			if ent != "" {
				entityID = ent
			}
		}
		return entityID, strings.TrimSpace(m[2])
	}
	return entityID, cleaned
}

// SyncFromVault reads edited Markdown files from the local vault and hot-loads new/updated
// bullets into TenantVM through the SPCS v1.0 privacy gate (blocking S4!).
func (vm *TenantVM) SyncFromVault(baseDir string) (VaultSyncReport, error) {
	dir := vm.tenantVaultDir(baseDir)
	rep := VaultSyncReport{
		Direction: "import",
		VaultDir:  dir,
		SyncedAt:  time.Now().UTC().Format(time.RFC3339),
	}

	importMD := func(filename string, hardConstraint bool) {
		data, err := os.ReadFile(filepath.Join(dir, filename))
		if err != nil {
			return
		}
		body := stripFrontmatter(string(data))
		for _, line := range strings.Split(body, "\n") {
			ent, text := parseVaultBullet(line)
			if len([]rune(text)) < 4 {
				continue
			}
			if vm.hasDuplicateContent(text, ent) {
				rep.SkippedDup++
				continue
			}
			res := vm.Ingest(IngestRequest{
				Content:          text,
				EntityID:         ent,
				HardConstraint:   hardConstraint && ent == "user:self",
				ImmediateConfirm: true,
				Priority:         1.8,
				Source:           "vault:" + filename,
			})
			if res.RoutedTo == "blocked_s4_privacy" {
				rep.BlockedS4++
			} else {
				rep.Imported++
			}
		}
	}

	importMD("L1-redlines.md", true)
	importMD("L2-preferences.md", false)

	// Parse exact-facts.md
	if data, err := os.ReadFile(filepath.Join(dir, "exact-facts.md")); err == nil {
		body := stripFrontmatter(string(data))
		existingFacts := make(map[string]bool)
		snap := vm.Snapshot()
		for _, f := range snap.ExactFacts {
			existingFacts[f.Key+"="+f.Value] = true
		}
		for _, line := range strings.Split(body, "\n") {
			cleaned := cleanRuleLine(line)
			if m := reVaultFactLine.FindStringSubmatch(cleaned); len(m) >= 3 {
				k := strings.TrimSpace(m[1])
				v := strings.TrimSpace(m[2])
				cat := "general"
				if len(m) >= 4 && strings.TrimSpace(m[3]) != "" {
					cat = strings.TrimSpace(m[3])
				}
				if !existingFacts[k+"="+v] {
					vm.RecordExactFact(k, v, "user:self", cat)
					existingFacts[k+"="+v] = true
					rep.FactsSynced++
				}
			}
		}
	}

	return rep, nil
}

// VaultStatus inspects the tenant's local Markdown vault directory and previews files.
func (vm *TenantVM) VaultStatus(baseDir string) VaultStatusReport {
	dir := vm.tenantVaultDir(baseDir)
	rep := VaultStatusReport{
		VaultDir: dir,
		Files:    make([]VaultFileMeta, 0),
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return rep
	}
	rep.Exists = true
	for _, de := range entries {
		if de.IsDir() || !strings.HasSuffix(de.Name(), ".md") {
			continue
		}
		info, err := de.Info()
		if err != nil {
			continue
		}
		full := filepath.Join(dir, de.Name())
		rep.Files = append(rep.Files, VaultFileMeta{
			Name:       de.Name(),
			Path:       full,
			SizeBytes:  info.Size(),
			ModifiedAt: info.ModTime().UTC().Format(time.RFC3339),
		})
	}
	if b, err := os.ReadFile(filepath.Join(dir, "L1-redlines.md")); err == nil {
		rep.L1Preview = string(b)
	}
	if b, err := os.ReadFile(filepath.Join(dir, "L2-preferences.md")); err == nil {
		rep.L2Preview = string(b)
	}
	return rep
}
