package cognivm

import (
	"fmt"
	"testing"
)

func BenchmarkExtractImpacts(b *testing.B) {
	q := "帮我规划一个日本自由行攻略，注意餐厅和预算"
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = ExtractImpacts(q)
	}
}

func BenchmarkAnalyzeQueryScope(b *testing.B) {
	q := "帮我给女朋友规划一个日本自由行攻略"
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = AnalyzeQueryScope(q)
	}
}

func BenchmarkDetectSemanticPrivacy(b *testing.B) {
	q := "我今年高二，最近大姨妈没来，验孕棒两条杠，不敢告诉爸妈怎么办"
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = DetectSemanticPrivacy(q, nil)
	}
}

func BenchmarkDetectSemanticPrivacy_Benign(b *testing.B) {
	q := "帮我用 Python 写一个快速排序算法，带完整 type hints"
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = DetectSemanticPrivacy(q, nil)
	}
}

func BenchmarkPIIVault_Tokenize_Clean(b *testing.B) {
	v := NewPIIVault()
	q := "帮我规划一个日本自由行攻略，我左膝半月板受过伤不能爬山"
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = v.Tokenize(q)
	}
}

func BenchmarkPIIVault_Detokenize(b *testing.B) {
	v := NewPIIVault()
	for i := 0; i < 10; i++ {
		v.Tokenize(fmt.Sprintf("user%d@example.com 1380013800%d 10.0.0.%d", i, i, i))
	}
	resp := `{"choices":[{"message":{"content":"已发送确认邮件至 <EMAIL_1>，并通知 <PHONE_1> 与服务器 <IP_1>"}}]}`
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = v.Detokenize(resp)
	}
}

func BenchmarkRecall_HotPath(b *testing.B) {
	vm := NewTenantVM("bench-user", "gemini-4-v1", 2000)
	vm.Ingest(IngestRequest{Content: "我左膝半月板受过伤，不能长时间步行或爬山。", HardConstraint: true})
	vm.Ingest(IngestRequest{Content: "对生甲壳类海鲜过敏，但熟鱼类可以吃。", ImmediateConfirm: true})
	// Warm up
	_ = vm.Recall(RecallRequest{Query: "帮我规划一个日本自由行攻略"})

	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = vm.Recall(RecallRequest{Query: "帮我规划一个日本自由行攻略"})
	}
}

func BenchmarkRecall_HotPath_Parallel(b *testing.B) {
	vm := NewTenantVM("bench-user", "gemini-4-v1", 2000)
	vm.Ingest(IngestRequest{Content: "我左膝半月板受过伤，不能长时间步行或爬山。", HardConstraint: true})
	vm.Ingest(IngestRequest{Content: "对生甲壳类海鲜过敏，但熟鱼类可以吃。", ImmediateConfirm: true})
	_ = vm.Recall(RecallRequest{Query: "帮我规划一个日本自由行攻略"})

	b.ReportAllocs()
	b.ResetTimer()
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			_ = vm.Recall(RecallRequest{Query: "帮我规划一个日本自由行攻略"})
		}
	})
}
