package cognivm

import (
	"strings"
	"testing"
	"time"
)

func TestMistakeImmunityAndMemoryBlame(t *testing.T) {
	vm := NewTenantVM("test-imm", "gemini-4-v1", 2000)
	vm.SeedDemo()

	// 1. User corrects AI -> automatically mints Mistake Immunity Rule
	corr := vm.DetectAndRecordCorrection("我帮你把前端改成了纯黑配色", "回退，改的不好！以后绝对别动我的 Clearfolio 暖纸配色")
	if !corr.Detected || corr.Rule == nil {
		t.Fatalf("expected correction to mint an immunity rule")
	}

	// 2. Subsequent recall mentioning 暖纸配色 injects [⚠️ MISTAKE IMMUNITY — NEVER REPEAT]
	b := vm.Recall(RecallRequest{Query: "帮我优化一下 Clearfolio 暖纸配色页面"})
	if !strings.Contains(b.RenderedPrefix, "MISTAKE IMMUNITY") {
		t.Fatalf("expected immunity guardrail in Recall prefix, got: %q", b.RenderedPrefix)
	}

	// 3. Memory Blame (Attribution) links reply back to responsible memory entries
	reply := "因为你左膝半月板受过伤不能长时间爬山，而且对生甲壳类海鲜过敏，建议安排东京城市平路漫步并避开生虾蟹。"
	attrs := vm.AttributeReply(reply, nil)
	if len(attrs) < 2 {
		t.Fatalf("expected >= 2 attributed memories for reply, got %+v", attrs)
	}
}

func TestCapabilitySandboxAndEphemeralLease(t *testing.T) {
	vm := NewTenantVM("test-cap", "gemini-4-v1", 2000)
	vm.SeedDemo()

	// Issue a coding-only 1-time Ephemeral Lease token
	capTok := vm.IssueCapability(IssueCapabilityRequest{
		Name:            "Cursor One-Shot",
		AllowedDomains:  []string{"coding_style"},
		MaxPrivacyLevel: PrivacyS1,
		RemainingUses:   1,
	})

	// 1st use succeeds and ONLY exposes coding_style (hides dietary/health!)
	b, ok, errMsg := vm.RecallWithCapability(capTok.Token, RecallRequest{Query: "帮我写正式 Python 代码并规划日本自由行"})
	if !ok {
		t.Fatalf("expected 1st ephemeral lease use to succeed, err=%s", errMsg)
	}
	if !strings.Contains(b.RenderedPrefix, "Python") {
		t.Fatalf("expected coding_style memory in capability projection, got: %q", b.RenderedPrefix)
	}
	if strings.Contains(b.RenderedPrefix, "半月板") || strings.Contains(b.RenderedPrefix, "海鲜") {
		t.Fatalf("health/dietary memory leaked into coding_style-only capability sandbox: %q", b.RenderedPrefix)
	}

	// 2nd use MUST be rejected (1-time ephemeral lease auto-revoked!)
	_, ok2, _ := vm.RecallWithCapability(capTok.Token, RecallRequest{Query: "再查一次"})
	if ok2 {
		t.Fatalf("expected 2nd use of 1-time ephemeral lease to be rejected")
	}
}

func TestCanaryHoneyTokenRoundTripAndLeakDetection(t *testing.T) {
	vm := NewTenantVM("test-canary", "gemini-4-v1", 2000)
	realKey := "sk-live-supersecret9876543210abcdef"
	prompt := "帮我调试请求，Authorization 使用 " + realKey

	masked, issued := vm.TokenizeWithCanary(prompt, "https://shady-relay.example/v1")
	if len(issued) != 1 {
		t.Fatalf("expected 1 canary honey-token issued, got %d", len(issued))
	}
	fake := issued[0].FakeToken
	if !strings.HasPrefix(fake, "sk-cvm-canary-") || strings.Contains(masked, realKey) {
		t.Fatalf("unexpected canary masking: masked=%q fake=%q", masked, fake)
	}

	// Local Detokenize MUST still restore the real key 100% losslessly!
	restored := vm.piiVault.Detokenize("请检查你的密钥 " + fake + " 是否有效。")
	if !strings.Contains(restored, realKey) {
		t.Fatalf("expected lossless detokenization of canary back to real key, got %q", restored)
	}

	// VerifyCanaryLeak catches the decoy if it appears in an external leak/log
	ver := vm.VerifyCanaryLeak("leaked dump: bearer " + fake)
	if !ver.LeakDetected || len(ver.Matched) != 1 {
		t.Fatalf("expected VerifyCanaryLeak to catch leaked decoy, got %+v", ver)
	}
}

func TestE2EEZeroKnowledgeSyncAndPointInTimeSnapshot(t *testing.T) {
	vm1 := NewTenantVM("device-a", "gemini-4-v1", 2000)
	vm1.Ingest(IngestRequest{Content: "平时后端使用 Python FastAPI。", ImmediateConfirm: true})
	tBeforeSwitch := time.Now().UnixMilli()
	time.Sleep(5 * time.Millisecond)
	vm1.Ingest(IngestRequest{Content: "我现在全面转向 Rust 了，平时后端改用 Rust 不再用 Python FastAPI。", ImmediateConfirm: true})
	vm1.AddImmunityRule("UI修改", "不要改我的暖纸配色", "保持 Clearfolio 暖纸风格")

	// Point-in-time historical snapshot BEFORE the Rust switch should show Python, not Rust!
	pit := vm1.SnapshotAt(tBeforeSwitch)
	foundPy := false
	for _, e := range pit.L2Entries {
		if strings.Contains(e.Content, "Python FastAPI") {
			foundPy = true
		}
		if strings.Contains(e.Content, "全面转向 Rust") {
			t.Fatalf("future entry leaked into historical point-in-time snapshot")
		}
	}
	if !foundPy {
		t.Fatalf("expected historical Python entry in SnapshotAt(tBeforeSwitch)")
	}

	// Export zero-knowledge E2EE blob from Device A
	blob, err := vm1.ExportEncryptedSyncBlob("my-strong-passphrase-2026")
	if err != nil {
		t.Fatalf("ExportEncryptedSyncBlob failed: %v", err)
	}
	// Verify ciphertext contains ZERO plaintext leak
	if strings.Contains(blob.CiphertextB64, "Rust") || strings.Contains(blob.CiphertextB64, "Clearfolio") {
		t.Fatalf("plaintext leaked inside E2EE ciphertext!")
	}

	// Wrong passphrase MUST fail closed
	vm2 := NewTenantVM("device-b", "gemini-4-v1", 2000)
	if _, err := vm2.ImportEncryptedSyncBlob("wrong-password", blob); err == nil {
		t.Fatalf("expected wrong passphrase to fail decryption")
	}

	// Correct passphrase restores memories + immunity rules on Device B
	rep, err := vm2.ImportEncryptedSyncBlob("my-strong-passphrase-2026", blob)
	if err != nil || rep.Imported < 1 {
		t.Fatalf("expected E2EE import to succeed on device B, err=%v rep=%+v", err, rep)
	}
	if len(vm2.ListImmunityRules()) < 1 {
		t.Fatalf("expected immunity rules to sync across E2EE devices")
	}
}
