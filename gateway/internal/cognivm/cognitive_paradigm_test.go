package cognivm

import (
	"strings"
	"testing"
)

func TestPredictiveCodingSurpriseGatedWrite(t *testing.T) {
	vm := NewTenantVM("pred-user", "gemini-4-v1", 2000)
	// Seed prior with 4 routine Go/Python observations
	base := []string{
		"平时写后端代码我喜欢用 Go 语言和纯标准库。",
		"Go 后端接口保持简洁零外部依赖。",
		"今天继续用 Go 纯标准库写后端代码。",
		"写 Go 后端代码保持零外部依赖。",
	}
	for _, s := range base {
		vm.PredictiveIngest(IngestRequest{Content: s, ImmediateConfirm: true})
	}

	// Now feed 6 repetitive low-surprise observations -> should be suppressed!
	suppressed := 0
	for i := 0; i < 6; i++ {
		res := vm.PredictiveIngest(IngestRequest{
			Content:          "平时继续用 Go 纯标准库写后端代码，保持简洁零外部依赖。",
			ImmediateConfirm: true,
		})
		if res.Surprise.IsRedundant && res.Ingest == nil {
			suppressed++
		}
	}
	if suppressed < 4 {
		t.Fatalf("expected >= 4 redundant low-surprise writes suppressed, got %d", suppressed)
	}

	// Now feed a genuinely surprising turning point -> MUST be encoded!
	turn := vm.PredictiveIngest(IngestRequest{
		Content:          "凌晨三点突然决定去冰岛看极光并准备学潜水执照。",
		ImmediateConfirm: true,
	})
	if turn.Surprise.IsRedundant || turn.Ingest == nil {
		t.Fatalf("expected high-surprise novel observation to be encoded, got %+v", turn)
	}
	t.Logf("Predictive Coding verified: suppressed=%d/6 redundant writes, novel surprise=%.2f", suppressed, turn.Surprise.SurpriseScore)
}

func TestCrossDomainMetaSchemaZeroShotTransfer(t *testing.T) {
	vm := NewTenantVM("meta-user", "gemini-4-v1", 2000)
	// Concrete preferences in 2 distinct domains: coding_style + UI/general
	vm.Ingest(IngestRequest{
		Content:          "后端代码坚持零依赖纯标准库，简洁可控不要重型框架。",
		ImmediateConfirm: true,
	})
	vm.Ingest(IngestRequest{
		Content:          "前端界面喜欢克制极简的暖纸排版，讨厌花哨冗余和广告。",
		ImmediateConfirm: true,
	})
	vm.Ingest(IngestRequest{
		Content:          "买手机和日常软件也喜欢极简清爽无广告、数据本地可控的产品。",
		ImmediateConfirm: true,
	})

	schemas := vm.RebuildMetaSchemas()
	emergedCount := 0
	for _, s := range schemas {
		if s.Emerged {
			emergedCount++
		}
	}
	if emergedCount < 1 {
		t.Fatalf("expected >= 1 emerged cross-domain Meta-Schema, got %+v", schemas)
	}

	// Query a BRAND-NEW never-discussed domain ("办公书桌") -> Zero-Shot Meta-Schema Transfer!
	bundle := vm.Recall(RecallRequest{Query: "帮我挑一张从未聊过的实木办公书桌"})
	if !strings.Contains(bundle.RenderedPrefix, "CROSS-DOMAIN META-SCHEMA") {
		t.Fatalf("expected zero-shot cross-domain Meta-Schema transfer on unseen domain, got: %q", bundle.RenderedPrefix)
	}
}

func TestReconsolidationImplicitFeedbackAndContextSplitting(t *testing.T) {
	vm := NewTenantVM("recon-user", "gemini-4-v1", 2000)
	ing := vm.Ingest(IngestRequest{
		Content:          "我对生甲壳类海鲜过敏，日常聚餐不点生海鲜。",
		ImmediateConfirm: true,
	})
	id := ing.CognitiveEntryID

	// 1. Implicit positive adoption -> boosts SynapticWeight
	posRep := vm.ProcessImplicitFeedback("好的，就按这个方案继续吧！", []string{id})
	if posRep.SignalType != "positive_adoption" || len(posRep.Events) == 0 || posRep.Events[0].NewWeight <= 1.0 {
		t.Fatalf("expected positive adoption synaptic boost, got %+v", posRep)
	}

	// 2. Implicit exception in business dinner -> automatic Context Splitting!
	excRep := vm.ProcessImplicitFeedback("算了这次陪客户商务应酬还是点一份大虾吧。", []string{id})
	if excRep.SignalType != "implicit_exception" || len(excRep.Events) == 0 || excRep.Events[0].Action != "context_split" {
		t.Fatalf("expected implicit exception context split, got %+v", excRep)
	}
	snap := vm.Snapshot()
	foundSplit := false
	for _, e := range snap.L2Entries {
		if e.EntryID == id && e.ContextWeights["商务应酬"] == 0.35 && e.ContextWeights["default"] == 0.95 {
			foundSplit = true
		}
	}
	if !foundSplit {
		t.Fatalf("expected entry ContextWeights to contain split boundary default=0.95 & 商务应酬=0.35")
	}
}

func TestExecutableCognitiveConstraintSolver(t *testing.T) {
	vm := NewTenantVM("solver-user", "gemini-4-v1", 2000)
	vm.SeedDemo()

	contract := vm.SolveConstraints("周末带女朋友一起去日本旅游吃饭怎么安排", ExposurePrivateSolo)
	if len(contract.HardVetoes) == 0 {
		t.Fatalf("expected hard vetoes in decision contract")
	}
	if len(contract.Conflicts) == 0 {
		t.Fatalf("expected cross-entity conflict detection (user:self allergy/knee vs person:girlfriend seafood/hiking), got %+v", contract)
	}
	if !strings.Contains(contract.RenderedContract, "RESOLVED CONFLICTS") {
		t.Fatalf("expected resolved conflicts section in rendered contract, got: %s", contract.RenderedContract)
	}
}
