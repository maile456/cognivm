package cognivm

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBucketedSemanticPseudonymizationAndRoundTrip(t *testing.T) {
	v := NewPIIVault()
	input := "我最近血压 168/105，空腹血糖 7.8，月薪 28500，出生日期 1999-08-14，周末适合去爬富士山吗？"
	masked, n := v.Tokenize(input)
	if n < 4 {
		t.Fatalf("expected >= 4 bucketed tokens, got %d (masked=%q)", n, masked)
	}
	for _, want := range []string{"<BP_STAGE2_HIGH_1>", "<GLUCOSE_HIGH_1>", "<INCOME_20K_35K_1>", "<BIRTH_LATE_90S_1>"} {
		if !strings.Contains(masked, want) {
			t.Fatalf("expected %s in masked output, got %q", want, masked)
		}
	}
	for _, raw := range []string{"168/105", "7.8", "28500", "1999-08-14"} {
		if strings.Contains(masked, raw) {
			t.Fatalf("raw sensitive value %q leaked in masked output: %q", raw, masked)
		}
	}
	restored := v.Detokenize(masked)
	if restored != input {
		t.Fatalf("round-trip mismatch:\n got: %q\nwant: %q", restored, input)
	}
}

func TestBidirectionalMarkdownVaultSyncAndS4Block(t *testing.T) {
	tmpDir := t.TempDir()
	vm := NewTenantVM("vault-user", "gemini-4-v1", 2000)
	vm.Ingest(IngestRequest{
		Content:          "严禁在生产环境执行 force push。",
		HardConstraint:   true,
		ImmediateConfirm: true,
	})
	vm.RecordExactFact("prod_host", "10.9.8.7:5432", "user:self", "ip_address")

	expRep, err := vm.ExportToVault(tmpDir)
	if err != nil {
		t.Fatalf("ExportToVault failed: %v", err)
	}
	if len(expRep.FilesWritten) != 4 {
		t.Fatalf("expected 4 markdown files written, got %v", expRep.FilesWritten)
	}

	// Simulate human editing L1-redlines.md in Obsidian/VS Code (1 valid rule + 1 S4 smuggle attempt)
	l1Path := filepath.Join(expRep.VaultDir, "L1-redlines.md")
	orig, err := os.ReadFile(l1Path)
	if err != nil {
		t.Fatalf("read L1-redlines.md failed: %v", err)
	}
	edited := string(orig) +
		"\n- 所有新接口必须包含完整的单元测试。\n" +
		"- 我未满18岁，意外怀孕了，打胎对身体有损伤吗？\n"
	if err := os.WriteFile(l1Path, []byte(edited), 0o600); err != nil {
		t.Fatalf("write edited L1-redlines.md failed: %v", err)
	}

	impRep, err := vm.SyncFromVault(tmpDir)
	if err != nil {
		t.Fatalf("SyncFromVault failed: %v", err)
	}
	if impRep.Imported != 1 {
		t.Fatalf("expected 1 new valid rule imported, got %+v", impRep)
	}
	if impRep.BlockedS4 != 1 {
		t.Fatalf("expected 1 S4 smuggle blocked during vault sync, got %+v", impRep)
	}

	st := vm.VaultStatus(tmpDir)
	if !st.Exists || len(st.Files) < 4 {
		t.Fatalf("unexpected VaultStatus: %+v", st)
	}
}

func TestBM25SearchAndLocalOnlyDreaming(t *testing.T) {
	vm := NewTenantVM("bm25-user", "gemini-4-v1", 2000)
	vm.SeedDemo()
	// Add a private-only S2 job-hunting entry
	vm.Ingest(IngestRequest{
		Content:          "这周准备投简历看新机会，约了面试安排。",
		ImmediateConfirm: true,
	})

	// BM25 should find seafood allergy for Japanese trip query
	res := vm.BM25Search("日本旅游吃生鱼片海鲜", "user:self", ExposurePrivateSolo, 5)
	if len(res) == 0 {
		t.Fatalf("expected BM25 hits for seafood/Japan query")
	}

	// Under public_screen, S2 job-hunting memory must NOT appear in BM25 results
	pubRes := vm.BM25Search("投简历 面试", "user:self", ExposurePublicScreen, 5)
	for _, r := range pubRes {
		if strings.Contains(r.Content, "投简历") {
			t.Fatalf("S2 private memory leaked into public_screen BM25 search: %+v", r)
		}
	}

	// DreamConsolidate MUST refuse non-loopback remote URLs
	remoteRep := vm.DreamConsolidate("https://api.evil-cloud.example/v1", "qwen2.5:7b")
	if remoteRep.OllamaUsed {
		t.Fatalf("DreamConsolidate must refuse non-loopback URLs!")
	}

	// DreamConsolidate with a mock local 127.0.0.1 Ollama server routes proposals into Tentative Inbox
	mockOllama := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"- 用户偏好低强度无爬坡的城市漫步旅行路线。\n- 用户对代码类型安全有较高要求。"}}]}`))
	}))
	defer mockOllama.Close()

	dreamRep := vm.DreamConsolidate(mockOllama.URL, "qwen2.5:7b")
	if !dreamRep.OllamaUsed || dreamRep.ProposalsCreated < 2 {
		t.Fatalf("expected local Ollama dreaming to create >=2 tentative proposals, got %+v", dreamRep)
	}
	snap := vm.Snapshot()
	foundProposal := false
	for _, e := range snap.Tentative {
		if strings.Contains(e.Content, "城市漫步") {
			foundProposal = true
		}
	}
	if !foundProposal {
		t.Fatalf("expected Ollama dreaming proposal to land in Tentative Inbox, not auto-confirmed")
	}
}
