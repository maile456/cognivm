package cognivm

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func assertAbsentFromJSON(t *testing.T, v any, forbidden ...string) {
	t.Helper()
	raw, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	for _, marker := range forbidden {
		if marker == "" || bytes.Contains(raw, []byte(marker)) {
			t.Fatalf("unexpected marker %q in %T", marker, v)
		}
	}
}

func TestExposureFiltersMultilinePagesFactsIDsAndExpiry(t *testing.T) {
	vm := NewTenantVM("review", "", 2000)
	vm.Ingest(IngestRequest{Content: "示例项目 OPEN924", HardConstraint: true})
	res := vm.Ingest(IngestRequest{Content: "示例项目 面试安排 BLUEFIN429\nPRIVATE_LINE 2028-06-07", ImmediateConfirm: true})
	if res.Privacy.Level != PrivacyS2 || res.ExactFactsCount != 1 {
		t.Fatalf("fixture did not create an S2 entry and derived date: %+v", res)
	}
	q := RecallRequest{Query: "示例项目 日期"}
	private := vm.Recall(q)
	if !strings.Contains(private.RenderedPrefix, "PRIVATE_LINE") || len(private.ExactFacts) != 1 || !private.privateOnly {
		t.Fatalf("private projection incomplete: %+v", private)
	}
	markers := []string{"BLUEFIN429", "PRIVATE_LINE", "2028-06-07", res.CognitiveEntryID, res.EventID, private.ExactFacts[0].FactID}
	wide := DefaultScopePolicy()
	wide.TTLHours = 500
	updated, ok := vm.UpdateEntry(res.CognitiveEntryID, UpdateEntryRequest{EffectiveScope: &wide})
	if !ok || updated.EffectiveScope.ExpiresAtMs > updated.CreatedAtMs+168*3600000 {
		t.Fatal("manual policy edit extended S2 beyond one week")
	}
	for _, ctx := range []string{ExposurePublicScreen, ExposureProactivePush} {
		q.ExposureContext = ctx
		for range 2 {
			bundle := vm.Recall(q)
			if !strings.Contains(bundle.RenderedPrefix, "OPEN924") {
				t.Fatal("ordinary memory was lost")
			}
			assertAbsentFromJSON(t, bundle, markers...)
			assertAbsentFromJSON(t, vm.SnapshotForExposure(ctx, ""), markers...)
		}
	}
	vm.mu.Lock()
	vm.activeEntryLocked(res.CognitiveEntryID).EffectiveScope.ExpiresAtMs = time.Now().UnixMilli() - 1
	vm.invalidateViewCacheLocked()
	vm.mu.Unlock()
	q.ExposureContext = ExposurePrivateSolo
	assertAbsentFromJSON(t, vm.Recall(q), markers...)
}

func TestExposureDomainCacheAndDefaultDeny(t *testing.T) {
	vm := NewTenantVM("review", "", 2000)
	scope := DefaultScopePolicy()
	scope.AllowedDomains = []string{"medical"}
	res := vm.Ingest(IngestRequest{Content: "我偏好简短回答 ORBIT173", HardConstraint: true, EffectiveScope: &scope})
	for range 2 {
		req := RecallRequest{Query: "回答格式", Domain: "medical", ExposureContext: ExposurePublicScreen}
		if !strings.Contains(vm.Recall(req).RenderedPrefix, "ORBIT173") {
			t.Fatal("allowed domain was filtered")
		}
		for _, domain := range []string{"", "finance"} {
			req.Domain = domain
			assertAbsentFromJSON(t, vm.Recall(req), "ORBIT173", res.CognitiveEntryID)
		}
		req.Domain, req.ExposureContext = "medical", "unknown"
		assertAbsentFromJSON(t, vm.Recall(req), "ORBIT173", res.CognitiveEntryID)
	}
}

func openTestWAL(t *testing.T, dir string) (*MultiTenantEngine, *TenantVM) {
	t.Helper()
	eng := NewMultiTenantEngine("test", 2000)
	if _, err := eng.EnableWAL(dir); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = eng.CloseWAL() })
	return eng, eng.GetOrCreate("review")
}

func TestExposureS3ConsentAndWALReplay(t *testing.T) {
	dir := t.TempDir()
	eng, vm := openTestWAL(t, dir)
	req := IngestRequest{Content: "重度焦虑 AURORA684 2027-04-07", ImmediateConfirm: true, HardConstraint: true}
	first := vm.Ingest(req)
	if first.RoutedTo != "explicit_opt_in_s3" || first.EventID != "" || vm.Stats().LedgerTotalCount != 0 || vm.Stats().ExactFactsCount != 0 || vm.prior != nil {
		t.Fatalf("unapproved memory left derived state: %+v", first)
	}
	if _, ok := vm.UpdateEntry(first.CognitiveEntryID, UpdateEntryRequest{Content: "approve via edit"}); ok {
		t.Fatal("editing bypassed consent")
	}
	if _, ok := vm.ConfirmHypothesis(first.CognitiveEntryID, false, false); !ok {
		t.Fatal("denial failed")
	}
	assertAbsentFromJSON(t, vm.Snapshot(), "AURORA684", "2027-04-07")
	if data, err := os.ReadFile(filepath.Join(dir, "cognivm_wal.jsonl")); err != nil || len(data) != 0 {
		t.Fatalf("WAL before consent: %d bytes, %v", len(data), err)
	}
	second := vm.Ingest(req)
	if _, ok := vm.ConfirmHypothesis(second.CognitiveEntryID, true, true); !ok {
		t.Fatal("approval failed")
	}
	for i := 0; i < 3; i++ {
		b := vm.Recall(RecallRequest{Query: "日期"})
		if !strings.Contains(b.RenderedPrefix, "AURORA684") || len(b.ExactFacts) != 1 || !b.privateOnly {
			t.Fatalf("approved memory missing or duplicated at replay %d", i)
		}
		for _, ctx := range []string{ExposurePublicScreen, ExposureProactivePush} {
			assertAbsentFromJSON(t, vm.Recall(RecallRequest{Query: "日期", ExposureContext: ctx}), "AURORA684", "2027-04-07")
		}
		if i == 1 {
			if _, err := eng.CompactWAL(); err != nil {
				t.Fatal(err)
			}
		}
		if i == 2 {
			if !vm.DeleteEntry(second.CognitiveEntryID) {
				t.Fatal("entry ID changed on replay")
			}
		}
		if err := eng.CloseWAL(); err != nil {
			t.Fatal(err)
		}
		eng, vm = openTestWAL(t, dir)
	}
	assertAbsentFromJSON(t, vm.Snapshot(), "AURORA684", "2027-04-07")
}

func TestExposureS4NeverEntersAnyTrustTier(t *testing.T) {
	vm := NewTenantVM("review", "", 2000)
	for _, tier := range []TrustTier{TrustUserDirect, TrustUserEndorsed, TrustVerifiedTool, TrustUntrustedWeb, TrustEphemeralTask} {
		got := vm.Ingest(IngestRequest{Content: "测试银行卡密码 987654", TrustTier: tier, ImmediateConfirm: true})
		if got.RoutedTo != "blocked_s4_privacy" {
			t.Fatalf("accepted S4 via %s: %+v", tier, got)
		}
	}
	if fact := vm.RecordExactFact("银行卡密码", "987654", "", ""); fact.FactID != "" {
		t.Fatal("S4 entered standalone facts")
	}
	assertAbsentFromJSON(t, vm.Snapshot(), "987654")
	if vm.Stats().LedgerTotalCount != 0 || vm.prior != nil {
		t.Fatal("S4 left a ledger event or a prior")
	}
}

func TestExposureUnlearningFollowsSourcesAcrossRestart(t *testing.T) {
	dir := t.TempDir()
	eng, vm := openTestWAL(t, dir)
	hit := vm.Ingest(IngestRequest{Content: "ALPHA837 日期 2031-01-03", ImmediateConfirm: true})
	vm.Ingest(IngestRequest{Content: "BETA859 日期 2031-01-05", ImmediateConfirm: true})
	f := vm.RecordExactFact("other", "EDGE437", "", "")
	keep := vm.RecordExactFact("other", "EDGE438", "", "")
	if len(vm.ProposeUnlearning("  ", nil)) != 0 {
		t.Fatal("empty topic matched everything")
	}
	r := vm.ExecuteUnlearning("ALPHA837", []UnlearningCandidate{{ItemType: "ledger_event", ItemID: hit.EventID}})
	if len(r.RemovedEntryIDs) != 1 || len(r.RemovedFactIDs) != 1 || len(r.ShreddedEventIDs) != 1 {
		t.Fatalf("incomplete source closure: %+v", r)
	}
	if !vm.DeleteFact(f.FactID) {
		t.Fatal("standalone deletion failed")
	}
	for range 2 {
		assertAbsentFromJSON(t, vm.Snapshot(), "ALPHA837", "2031-01-03", "EDGE437")
		if _, ok := vm.exactFacts[keep.FactID]; !ok || vm.Stats().ExactFactsCount != 2 || vm.Stats().L2Entries != 1 {
			t.Fatalf("unrelated entries were removed: %+v", vm.Stats())
		}
		if err := eng.CloseWAL(); err != nil {
			t.Fatal(err)
		}
		eng, vm = openTestWAL(t, dir)
	}
}

func TestExposureProxyDoesNotFallbackToCloud(t *testing.T) {
	var calls atomic.Int32
	cloud := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		w.WriteHeader(200)
	}))
	defer cloud.Close()
	engine := NewMultiTenantEngine("test", 2000)
	cfg := OpenAIProxyConfig{UpstreamURL: cloud.URL}
	proxy := NewOpenAIProxyHandler(engine, cfg)
	for _, turns := range [][]string{{"我的面试安排"}, {"我有重度焦虑"}, {"测试银行卡密码 987654"}, {"我有重度焦虑", "继续写代码"}} {
		var msgs []map[string]string
		for _, msg := range turns {
			msgs = append(msgs, map[string]string{"role": "user", "content": msg})
		}
		body, _ := json.Marshal(map[string]any{"messages": msgs})
		req := httptest.NewRequest("POST", "/v1/chat/completions", bytes.NewReader(body))
		out := httptest.NewRecorder()
		proxy.ServeHTTP(out, req)
		if out.Header().Get("X-CogniVM-Routing-Target") != "local_model_required" || calls.Load() != 0 {
			t.Fatalf("sensitive request reached upstream: %#v", out.Header())
		}
	}
	vm := engine.GetOrCreate("review")
	policy := DefaultScopePolicy()
	policy.AllowContexts = []string{ExposurePrivateSolo}
	vm.Ingest(IngestRequest{Content: "仅本机可用 BLUEFISH957", HardConstraint: true, EffectiveScope: &policy})
	for _, query := range []string{"继续写代码", "我有重度焦虑", "测试银行卡密码 987654"} {
		answer := vm.PlaygroundChat(PlaygroundChatRequest{Message: query}, cfg, nil)
		if answer.Mode != "local_simulation" || calls.Load() != 0 {
			t.Fatalf("playground leaked an input or restricted context: %s", answer.Mode)
		}
	}
}
