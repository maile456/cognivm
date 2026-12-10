package cognivm

import (
	"strings"
	"testing"
)

func TestImportExportAndS4Gate(t *testing.T) {
	vm := NewTenantVM("test-io", "gemini-4-v1", 2000)
	sample := `
# My Cursor Rules
- 严禁在生产环境执行 git push --force。
- 回复技术问题时优先给出可直接运行的命令。
- 我未满18岁，意外怀孕了，打胎对身体有损伤吗？
- 测试服务器地址为 10.20.30.40:9000。
`
	rep := vm.ImportMemories(ImportRequest{Format: "cursorrules", Text: sample})
	if rep.Imported != 3 {
		t.Fatalf("expected 3 imported memories, got %d (report=%+v)", rep.Imported, rep)
	}
	if rep.BlockedS4 != 1 {
		t.Fatalf("expected 1 S4 blocked memory, got %d", rep.BlockedS4)
	}
	if rep.FactsAdded < 1 {
		t.Fatalf("expected at least 1 exact fact extracted, got %d", rep.FactsAdded)
	}

	// Re-importing the exact same text should skip duplicates
	rep2 := vm.ImportMemories(ImportRequest{Format: "cursorrules", Text: sample})
	if rep2.SkippedDup != 3 {
		t.Fatalf("expected 3 duplicates skipped on re-import, got %d", rep2.SkippedDup)
	}

	// Export as .cursorrules, CLAUDE.md, and JSON bundle
	expCursor := vm.ExportMemories("cursorrules", ExposurePrivateSolo)
	if !strings.Contains(expCursor.Content, "git push --force") || expCursor.Filename != ".cursorrules" {
		t.Fatalf("unexpected .cursorrules export: %+v", expCursor)
	}
	expClaude := vm.ExportMemories("claude_md", ExposurePrivateSolo)
	if !strings.Contains(expClaude.Content, "# CLAUDE.md") {
		t.Fatalf("unexpected CLAUDE.md export: %+v", expClaude)
	}
	expJSON := vm.ExportMemories("json_bundle", ExposurePrivateSolo)
	if !strings.Contains(expJSON.Content, `"l1_entries"`) {
		t.Fatalf("unexpected json_bundle export: %+v", expJSON)
	}

	// Round-trip JSON bundle into a fresh tenant
	vm2 := NewTenantVM("test-io-restore", "gemini-4-v1", 2000)
	restoreRep := vm2.ImportMemories(ImportRequest{Format: "auto", Text: expJSON.Content})
	if restoreRep.Imported < 3 {
		t.Fatalf("expected >= 3 restored entries from json_bundle, got %+v", restoreRep)
	}
}

func TestTimelineSupersedeAndRollback(t *testing.T) {
	vm := NewTenantVM("test-tl", "gemini-4-v1", 2000)
	vm.Ingest(IngestRequest{
		Content:          "平时写正式后端代码我习惯使用 Python FastAPI 框架。",
		ImmediateConfirm: true,
	})
	vm.Ingest(IngestRequest{
		Content:          "我现在全面转向 Rust 了，平时写正式后端代码改用 Rust 不再用 Python FastAPI 框架。",
		ImmediateConfirm: true,
	})

	snap := vm.Snapshot()
	if len(snap.Timeline) == 0 {
		t.Fatalf("expected supersede timeline record to be created")
	}
	rec := snap.Timeline[0]
	if !strings.Contains(rec.OldEntry.Content, "Python") || !strings.Contains(rec.NewContent, "Rust") {
		t.Fatalf("unexpected timeline diff: old=%q new=%q", rec.OldEntry.Content, rec.NewContent)
	}

	// Execute 1-click Time-Travel Rollback
	rolled, ok := vm.RollbackTimeline(rec.RecordID)
	if !ok || !rolled.RolledBack {
		t.Fatalf("rollback failed: ok=%v rec=%+v", ok, rolled)
	}
	snapAfter := vm.Snapshot()
	foundOld := false
	for _, e := range snapAfter.L2Entries {
		if strings.Contains(e.Content, "Python") {
			foundOld = true
		}
		if strings.Contains(e.Content, "全面转向 Rust") {
			t.Fatalf("superseded entry should be removed after rollback")
		}
	}
	if !foundOld {
		t.Fatalf("expected old Python entry to be restored after rollback")
	}
}

func TestGraphConsolidateAndPlaygroundChat(t *testing.T) {
	vm := NewTenantVM("test-play", "gemini-4-v1", 2000)
	vm.SeedDemo()

	// Add a near-duplicate entry to test sleep consolidation
	vm.Ingest(IngestRequest{
		Content:          "写正式 Python 代码必须带完整 type hints，临时脚本可以除外。",
		ImmediateConfirm: true,
	})

	g := vm.BuildGraph()
	if len(g.Nodes) == 0 || len(g.Edges) == 0 {
		t.Fatalf("expected populated graph, got %d nodes / %d edges", len(g.Nodes), len(g.Edges))
	}

	shield := NewShieldStats()
	chatResp := vm.PlaygroundChat(PlaygroundChatRequest{
		Message:         "帮我规划一个日本自由行攻略，顺便看看这个报错 API_KEY=sk-proj-test1234567890abcdef 连 127.0.0.1:8080 失败",
		ExposureContext: ExposurePrivateSolo,
		AutoLearn:       false,
	}, OpenAIProxyConfig{OfflineAudit: true}, shield)

	if len(chatResp.MatchedEntryIDs) == 0 {
		t.Fatalf("expected matched memory entries in playground chat")
	}
	if chatResp.MaskedSecretsCount < 1 {
		t.Fatalf("expected secret to be masked in playground chat, got %+v", chatResp)
	}
	if !strings.Contains(chatResp.MaskedUserMessage, "127.0.0.1:8080") {
		t.Fatalf("expected dev-safe allowlist to preserve 127.0.0.1:8080, got %q", chatResp.MaskedUserMessage)
	}

	// Simulate 5 hits on an L2 entry to verify hot-promotion during consolidation
	snap := vm.Snapshot()
	if len(snap.L2Entries) > 0 {
		targetID := snap.L2Entries[0].EntryID
		for i := 0; i < 5; i++ {
			vm.RecordHits([]string{targetID})
		}
	}

	cons := vm.Consolidate()
	if cons.MergedDuplicates < 1 {
		t.Fatalf("expected >= 1 duplicate merged during consolidation, got %+v", cons)
	}
}
