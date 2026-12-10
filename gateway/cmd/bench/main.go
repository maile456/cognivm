package main

import (
	"fmt"
	"runtime"
	"sort"
	"sync"
	"sync/atomic"
	"time"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

func main() {
	numCPU := runtime.NumCPU()
	const numTenants = 10000
	const totalRecalls = 200000

	fmt.Printf("=== CogniVM Go Gateway Multi-Core Stress Benchmark (CPUs: %d) ===\n", numCPU)

	engine := cognivm.NewMultiTenantEngine("gemini-4-v1", 2000)
	tSeed := time.Now()
	for i := 0; i < numTenants; i++ {
		vm := engine.GetOrCreate(fmt.Sprintf("user_%d", i))
		vm.Ingest(cognivm.IngestRequest{Content: "我左膝半月板受过伤，不能长时间步行或爬山。", HardConstraint: true})
		vm.Ingest(cognivm.IngestRequest{Content: "对生甲壳类海鲜过敏，但熟鱼类可以吃。", ImmediateConfirm: true})
		vm.Recall(cognivm.RecallRequest{Query: "帮我规划日本自由行攻略"})
	}
	seedElapsed := time.Since(tSeed)
	var memStats runtime.MemStats
	runtime.ReadMemStats(&memStats)
	fmt.Printf("Seeded %d tenants (20,000 AES-256-GCM encrypted events + KV warm): %v\n", numTenants, seedElapsed.Round(time.Millisecond))
	fmt.Printf("Live Heap Alloc for %d tenants: %.1f MiB (%.1f KiB / tenant)\n",
		numTenants,
		float64(memStats.HeapAlloc)/(1024*1024),
		float64(memStats.HeapAlloc)/float64(numTenants)/1024.0,
	)

	// Multi-core concurrent Hot-Path Recall benchmark
	workers := numCPU * 2
	perWorker := totalRecalls / workers
	latencies := make([]float64, totalRecalls)
	var completed atomic.Int64

	tStart := time.Now()
	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(wid int) {
			defer wg.Done()
			base := wid * perWorker
			for i := 0; i < perWorker; i++ {
				tid := fmt.Sprintf("user_%d", (base+i)%numTenants)
				vm := engine.GetOrCreate(tid)
				bundle := vm.Recall(cognivm.RecallRequest{Query: "帮我规划一个日本自由行攻略"})
				latencies[base+i] = bundle.HotPathLatencyUs
				completed.Add(1)
			}
		}(w)
	}
	wg.Wait()
	elapsed := time.Since(tStart)

	sort.Float64s(latencies)
	qps := float64(completed.Load()) / elapsed.Seconds()
	p50 := latencies[int(float64(len(latencies))*0.50)]
	p95 := latencies[int(float64(len(latencies))*0.95)]
	p99 := latencies[int(float64(len(latencies))*0.99)]

	fmt.Printf("Concurrent Hot-Path Recalls: %d ops in %v across %d goroutines\n", completed.Load(), elapsed.Round(time.Millisecond), workers)
	fmt.Printf("Throughput : %.0f QPS\n", qps)
	fmt.Printf("Latency    : P50 = %.2f us | P95 = %.2f us | P99 = %.2f us\n", p50, p95, p99)
}
