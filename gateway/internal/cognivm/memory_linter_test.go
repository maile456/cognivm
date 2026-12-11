package cognivm

import (
	"testing"
)

func TestMemoryLinterDetectsIssuesAndAutoFix(t *testing.T) {
	vm := NewTenantVM("lint-user", "gemini-4-v1", 2000)

	// 1. Implicit contradiction in #dietary for user:self
	vm.Ingest(IngestRequest{Content: "我对生甲壳类海鲜过敏，严禁吃生海鲜。", ImmediateConfirm: true})
	vm.Ingest(IngestRequest{Content: "我平时超级喜欢吃生海鲜和大闸蟹。", ImmediateConfirm: true})

	// 2. Near-duplicate entries
	vm.Ingest(IngestRequest{Content: "写正式 Python 代码必须带完整 type hints，临时脚本除外。", ImmediateConfirm: true})
	vm.Ingest(IngestRequest{Content: "写正式 Python 代码必须带完整 type hints，临时脚本可以除外。", ImmediateConfirm: true})

	// 3. S2 sensitive entry manually exposed to public_screen
	ingS2 := vm.Ingest(IngestRequest{Content: "这周准备投简历看新机会，约了面试安排。", ImmediateConfirm: true})
	vm.UpdateEntry(ingS2.CognitiveEntryID, UpdateEntryRequest{
		EffectiveScope: &EffectiveScopePolicy{
			AllowContexts:  []string{ExposurePrivateSolo, ExposurePublicScreen},
			AllowProactive: false,
		},
	})

	rep := vm.RunMemoryLint()
	if rep.HealthScore >= 90 || rep.IssueCount < 3 {
		t.Fatalf("expected >= 3 lint issues and score < 90, got score=%d issues=%+v", rep.HealthScore, rep.Issues)
	}
	seen := map[string]bool{}
	for _, is := range rep.Issues {
		seen[is.RuleCode] = true
	}
	for _, want := range []string{"EXPOSURE_RISK", "IMPLICIT_CONTRADICTION", "NEAR_DUPLICATE"} {
		if !seen[want] {
			t.Fatalf("expected lint rule %s to fire, got %+v", want, rep.Issues)
		}
	}

	// Auto-fix should lock down S2 exposure risk & merge near-duplicates, lifting health score
	fix := vm.AutoFixLint()
	if fix.ExposureLocked < 1 || fix.MergedDups < 1 || fix.ScoreAfter <= fix.ScoreBefore {
		t.Fatalf("expected AutoFixLint to lock exposure, merge dups, and improve score: %+v", fix)
	}
	t.Logf("Memory Linter Auto-Fix verified: score %d -> %d (locked=%d, merged=%d)", fix.ScoreBefore, fix.ScoreAfter, fix.ExposureLocked, fix.MergedDups)
}

func TestMemoryRegressionAssertionsSuite(t *testing.T) {
	vm := NewTenantVM("asrt-user", "gemini-4-v1", 2000)
	vm.SeedDemo()
	vm.SeedDefaultAssertions()

	rep := vm.RunAssertions()
	if rep.Total != 3 || rep.Passed != 3 || rep.Failed != 0 {
		t.Fatalf("expected 3/3 default memory assertions to PASS, got %+v", rep)
	}

	// Add an assertion that SHOULD fail to verify failure diagnostics
	vm.AddAssertion(MemoryAssertion{
		Name:           "故意失败的回归校验",
		Query:          "帮我规划一个日本自由行攻略",
		MustNotContain: []string{"半月板"},
	})
	rep2 := vm.RunAssertions()
	if rep2.Total != 4 || rep2.Passed != 3 || rep2.Failed != 1 {
		t.Fatalf("expected 3 pass + 1 fail after adding failing assertion, got %+v", rep2)
	}
}
