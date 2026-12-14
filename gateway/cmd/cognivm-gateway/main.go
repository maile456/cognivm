package main

import (
	"context"
	"embed"
	"encoding/json"
	"flag"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

//go:embed ui
var uiFS embed.FS

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

// A rejected HTTP/1.1 POST can arrive in two packets. On Windows, closing a
// connection with unread bytes can reset it before the client sees its 403.
// Discard small bodies without decoding them or passing them to the tenant.
func denySharedWrite(w http.ResponseWriter, r *http.Request) {
	const limit = 64 << 10
	if r.Body != nil && r.ContentLength != 0 && r.ContentLength <= limit {
		_ = http.NewResponseController(w).SetReadDeadline(time.Now().Add(time.Second))
		_, _ = io.Copy(io.Discard, io.LimitReader(r.Body, limit))
		_ = http.NewResponseController(w).SetReadDeadline(time.Time{})
	}
	writeJSON(w, http.StatusForbidden, map[string]string{"error": "shared views only support scoped snapshot and recall"})
}

func main() {
	// Zero-friction subcommands: `demo`, `connect`, `sync push|pull`, `mcp` (native Go Stdio MCP Server)
	if len(os.Args) > 1 {
		switch os.Args[1] {
		case "demo":
			runInteractiveDemo(os.Args[2:])
			return
		case "connect":
			runConnectCommand(os.Args[2:])
			return
		case "sync":
			runSyncCommand(os.Args[2:])
			return
		case "mcp":
			runMCPStdioServer(os.Args[2:])
			return
		}
	}

	addr := flag.String("addr", ":8080", "HTTP listen address")
	cloudFlag := flag.String("cloud", "", "Cloud OpenAI-compatible LLM URL (e.g. https://api.openai.com/v1)")
	localFlag := flag.String("local", "", "Local private LLM URL for sensitive turns (e.g. http://127.0.0.1:11434/v1)")
	dataFlag := flag.String("data", "", "Directory to persist local memory across restarts (default: ~/.cognivm/data)")
	vaultFlag := flag.String("vault", "", "Directory for bidirectional Markdown/Git Vault mirror (default: ~/.cognivm/vault)")
	autoVault := flag.Bool("auto-vault", false, "Enable background auto-polling sync for local Markdown Vault edits (every 5s)")
	autoDreamMins := flag.Int("auto-dream-minutes", 0, "Optional background idle Dreaming interval in minutes (0 = manual only)")
	noPersist := flag.Bool("no-persist", false, "Run purely in memory without WAL persistence")
	baseModel := flag.String("base-model", "gemini-4-v1", "Default base LLM version")
	l1Budget := flag.Int("l1-budget", 2000, "Default L1 Core Resident token budget")
	local7bURL := flag.String("local-7b-url", "", "Optional on-device 7B OpenAI-compatible URL (e.g. http://127.0.0.1:11434/v1)")
	local7bModel := flag.String("local-7b-model", "qwen2.5:7b", "On-device 7B model name")
	upstreamURL := flag.String("upstream-url", "", "Alias for -cloud: upstream OpenAI-compatible cloud LLM base URL")
	localLLMURL := flag.String("local-llm-url", "", "Alias for -local: local LLM URL for sensitive privacy turns")
	localLLMModel := flag.String("local-llm-model", "", "Optional model override when routing sensitive turns to local LLM")
	dataDir := flag.String("data-dir", "", "Alias for -data: directory for durable append-only WAL persistence")
	apiKey := flag.String("api-key", "", "Optional Bearer API key required for /v1/* endpoints")
	offlineAudit := flag.Bool("offline-audit", false, "Zero-outbound audit mode: inspect masked payload diffs with 0 bytes sent to any remote host")
	showDiff := flag.Bool("show-diff", false, "Print redacted before/after masking diff in terminal whenever secrets/PII are intercepted")
	canaryMode := flag.Bool("canary", false, "Replace real API keys with realistic fingerprinted Canary Honey-Tokens on outbound proxy traffic")
	embedModel := flag.String("embed-model", "nomic-embed-text", "Optional local Ollama embedding model for RRF hybrid search")
	flag.Parse()

	if *cloudFlag != "" && *upstreamURL == "" {
		*upstreamURL = *cloudFlag
	}
	if *localFlag != "" && *localLLMURL == "" {
		*localLLMURL = *localFlag
	}
	if *dataFlag != "" && *dataDir == "" {
		*dataDir = *dataFlag
	}

	// Zero-config environment auto-detection:
	cloudSource := "dry-run sandbox (pass --cloud or set OPENAI_API_KEY)"
	if *upstreamURL != "" {
		cloudSource = *upstreamURL
	} else if envBase := os.Getenv("OPENAI_BASE_URL"); envBase != "" {
		*upstreamURL = envBase
		cloudSource = envBase + " (auto-detected OPENAI_BASE_URL)"
	} else if os.Getenv("OPENAI_API_KEY") != "" {
		*upstreamURL = "https://api.openai.com/v1"
		cloudSource = "https://api.openai.com/v1 (auto-detected OPENAI_API_KEY)"
	}

	localSource := "none (install Ollama to auto-hijack private turns locally)"
	if *localLLMURL != "" {
		localSource = *localLLMURL
	} else if detected := detectLocalOllama(); detected != "" {
		*localLLMURL = detected
		localSource = detected + " (auto-detected Ollama)"
	}

	if !*noPersist && *dataDir == "" {
		*dataDir = defaultDataDir()
	}

	var llmCfg *cognivm.Local7BConfig
	if *local7bURL != "" {
		llmCfg = &cognivm.Local7BConfig{BaseURL: *local7bURL, Model: *local7bModel}
	}

	engine := cognivm.NewMultiTenantEngine(*baseModel, *l1Budget)
	if llmCfg != nil {
		engine.SetLocal7B(llmCfg)
	}
	if *dataDir != "" {
		replayed, err := engine.EnableWAL(*dataDir)
		if err != nil {
			log.Fatalf("failed to open WAL in %s: %v", *dataDir, err)
		}
		log.Printf("WAL persistence enabled in %s (replayed %d records)", *dataDir, replayed)
		defer engine.CloseWAL()
	}
	mux := http.NewServeMux()

	// Embedded CogniVM OS Inspector Dashboard & Static Visual Assets
	subUI, err := fs.Sub(uiFS, "ui")
	if err != nil {
		log.Fatalf("embed ui error: %v", err)
	}
	fileServer := http.FileServer(http.FS(subUI))
	mux.Handle("GET /assets/", fileServer)
	mux.HandleFunc("GET /", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		page := "ui/index.html"
		if mode := r.URL.Query().Get("view"); mode != "" && mode != cognivm.ExposurePrivateSolo {
			page = "ui/shared.html"
		}
		w.Header().Set("Cache-Control", "no-store")
		data, err := uiFS.ReadFile(page)
		if err != nil {
			http.Error(w, err.Error(), http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		_, _ = w.Write(data)
	})

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{
			"status":       "ok",
			"tenant_count": engine.TenantCount(),
		})
	})

	// Real-Time "Bullet-Dodging" Shield Dashboard Stats API
	mux.HandleFunc("GET /v1/shield/stats", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, engine.Shield().Snapshot())
	})

	// WAL Snapshot Compaction API (prevents unbounded WAL file growth)
	mux.HandleFunc("POST /v1/wal/compact", func(w http.ResponseWriter, r *http.Request) {
		written, err := engine.CompactWAL()
		if err != nil {
			writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "compacted_records": written})
	})

	// Local Zero-Telemetry Operational Diagnostics Report (for real-world 7-day / 30-day dogfooding)
	mux.HandleFunc("GET /v1/diagnostics/report", func(w http.ResponseWriter, r *http.Request) {
		tenant := r.URL.Query().Get("tenant")
		if tenant == "" {
			tenant = "demo-user"
		}
		vm := engine.GetOrCreate(tenant)
		writeJSON(w, http.StatusOK, map[string]any{
			"generated_at":    time.Now().UTC().Format(time.RFC3339),
			"telemetry":       "0 bytes sent (strictly local diagnostics)",
			"tenant_count":    engine.TenantCount(),
			"shield":          engine.Shield().Snapshot(),
			"memory_lint":     vm.RunMemoryLint(),
			"cognitive_brain": vm.CognitiveBrainStatus(),
			"assertions":      vm.RunAssertions(),
			"watchlist_count": len(vm.ListWatchlistTerms()),
		})
	})

	// Custom Business Confidential Watchlist (unformatted trade secrets / codenames / clients)
	mux.HandleFunc("GET /v1/tenants/{tenant}/watchlist", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"terms": vm.ListWatchlistTerms()})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/watchlist", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Term string `json:"term"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"added": vm.AddWatchlistTerm(req.Term), "terms": vm.ListWatchlistTerms()})
	})
	mux.HandleFunc("DELETE /v1/tenants/{tenant}/watchlist", func(w http.ResponseWriter, r *http.Request) {
		term := r.URL.Query().Get("term")
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"removed": vm.RemoveWatchlistTerm(term), "terms": vm.ListWatchlistTerms()})
	})

	// Full Inspector Snapshot & Demo Seeder
	mux.HandleFunc("GET /v1/tenants/{tenant}/snapshot", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		ctx := r.Header.Get("X-CogniVM-Exposure")
		if ctx == "" {
			ctx = r.URL.Query().Get("exposure")
		}
		writeJSON(w, http.StatusOK, vm.SnapshotForExposure(ctx, r.URL.Query().Get("domain")))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/seed-demo", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		vm.SeedDemo()
		writeJSON(w, http.StatusOK, vm.Snapshot())
	})

	// Non-Bypassable Multi-Protocol Privacy Proxy:
	// - POST /v1/chat/completions (OpenAI Chat / Cursor / Cherry Studio)
	// - POST /v1/responses        (OpenAI Responses / Codex CLI)
	// - POST /v1/messages         (Anthropic Messages / Claude Code)
	// - GET  /v1/models           (Client model list / healthcheck passthrough)
	proxyCfg := cognivm.OpenAIProxyConfig{
		UpstreamURL:   *upstreamURL,
		LocalLLMURL:   *localLLMURL,
		LocalLLMModel: *localLLMModel,
		Local7B:       llmCfg,
		OfflineAudit:  *offlineAudit,
		ShowDiff:      *showDiff,
		CanaryMode:    *canaryMode,
	}
	mux.HandleFunc("POST /v1/chat/completions", cognivm.NewMultiProtocolProxyHandler(engine, proxyCfg, "/chat/completions"))
	mux.HandleFunc("POST /v1/responses", cognivm.NewMultiProtocolProxyHandler(engine, proxyCfg, "/responses"))
	mux.HandleFunc("POST /v1/messages", cognivm.NewMultiProtocolProxyHandler(engine, proxyCfg, "/messages"))
	mux.HandleFunc("GET /v1/models", cognivm.NewModelsPassthroughHandler(proxyCfg))

	// On-Device Semantic Privacy Detection API (SPCS v1.0)
	mux.HandleFunc("POST /v1/tenants/{tenant}/privacy/detect", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Text string `json:"text"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, cognivm.DetectSemanticPrivacy(req.Text, llmCfg))
	})

	// Entry Provenance Traceability API
	mux.HandleFunc("GET /v1/tenants/{tenant}/entries/{id}/trace", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		trace, ok := vm.TraceEntry(r.PathValue("id"))
		if !ok {
			writeJSON(w, http.StatusNotFound, map[string]string{"error": "entry not found"})
			return
		}
		writeJSON(w, http.StatusOK, trace)
	})

	// Core Write / Read
	mux.HandleFunc("POST /v1/tenants/{tenant}/ingest", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.IngestRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Ingest(req))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/recall", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.RecallRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		if ctx := r.Header.Get("X-CogniVM-Exposure"); ctx != "" {
			req.ExposureContext = ctx
		}
		writeJSON(w, http.StatusOK, vm.Recall(req))
	})

	// Visual CRUD: Update & Delete Cognitive Entries
	mux.HandleFunc("PUT /v1/tenants/{tenant}/entries/{id}", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.UpdateEntryRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		updated, ok := vm.UpdateEntry(r.PathValue("id"), req)
		if !ok {
			writeJSON(w, http.StatusNotFound, map[string]string{"error": "entry not found"})
			return
		}
		writeJSON(w, http.StatusOK, updated)
	})

	mux.HandleFunc("DELETE /v1/tenants/{tenant}/entries/{id}", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		ok := vm.DeleteEntry(r.PathValue("id"))
		writeJSON(w, http.StatusOK, map[string]bool{"deleted": ok})
	})

	// Visual Grounded Confirmation & Scratchpad Declassification
	mux.HandleFunc("POST /v1/tenants/{tenant}/hypotheses/{id}/confirm", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Approve     bool `json:"approve"`
			PromoteToL1 bool `json:"promote_to_l1"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		entry, ok := vm.ConfirmHypothesis(r.PathValue("id"), req.Approve, req.PromoteToL1)
		if !ok {
			writeJSON(w, http.StatusNotFound, map[string]string{"error": "hypothesis not found"})
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "entry": entry})
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/scratchpad/{id}/endorse", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Approve bool `json:"approve"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		res, ok := vm.EndorseScratchpad(r.PathValue("id"), req.Approve)
		if !ok {
			writeJSON(w, http.StatusNotFound, map[string]string{"error": "scratchpad entry not found"})
			return
		}
		writeJSON(w, http.StatusOK, res)
	})

	// Exact Symbolic Facts CRUD
	mux.HandleFunc("POST /v1/tenants/{tenant}/facts", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Key      string `json:"key"`
			Value    string `json:"value"`
			EntityID string `json:"entity_id"`
			Category string `json:"category"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		fact := vm.RecordExactFact(req.Key, req.Value, req.EntityID, req.Category)
		if fact.FactID == "" {
			writeJSON(w, http.StatusUnprocessableEntity, map[string]string{"error": "privacy policy rejected this fact"})
			return
		}
		writeJSON(w, http.StatusOK, fact)
	})

	mux.HandleFunc("DELETE /v1/tenants/{tenant}/facts/{id}", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		ok := vm.DeleteFact(r.PathValue("id"))
		writeJSON(w, http.StatusOK, map[string]bool{"deleted": ok})
	})

	// Enhanced Memory Features: Import/Export, Graph, Consolidation, Timeline Rollback, Live Chat Playground
	mux.HandleFunc("POST /v1/tenants/{tenant}/import", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.ImportRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.ImportMemories(req))
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/export", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		format := r.URL.Query().Get("format")
		expCtx := r.URL.Query().Get("exposure")
		writeJSON(w, http.StatusOK, vm.ExportMemories(format, expCtx))
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/graph", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.BuildGraph())
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/consolidate", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Consolidate())
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/dream", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		model := *localLLMModel
		if model == "" {
			model = *local7bModel
		}
		writeJSON(w, http.StatusOK, vm.DreamConsolidate(*localLLMURL, model))
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/search/bm25", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		q := r.URL.Query().Get("q")
		ent := r.URL.Query().Get("entity")
		expCtx := r.URL.Query().Get("exposure")
		writeJSON(w, http.StatusOK, map[string]any{
			"query":   q,
			"results": vm.BM25Search(q, ent, expCtx, 8),
		})
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/search/hybrid", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		q := r.URL.Query().Get("q")
		expCtx := r.URL.Query().Get("exposure")
		writeJSON(w, http.StatusOK, vm.HybridRRFSearch(q, expCtx, *localLLMURL, *embedModel, 8))
	})

	// 4 True Memory-Paradigm Endpoints: Predictive Coding, Meta-Schema, Reconsolidation, Constraint Solver
	mux.HandleFunc("GET /v1/tenants/{tenant}/cognitive/status", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.CognitiveBrainStatus())
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/cognitive/predictive-ingest", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.IngestRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.PredictiveIngest(req))
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/cognitive/solve", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Query           string `json:"query"`
			ExposureContext string `json:"exposure_context"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.SolveConstraints(req.Query, req.ExposureContext))
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/cognitive/reconsolidate", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Message   string   `json:"message"`
			TargetIDs []string `json:"target_ids"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.ProcessImplicitFeedback(req.Message, req.TargetIDs))
	})

	// Memory Health Linter & Regression Assertions ("记忆体检 & 记忆单元测试")
	mux.HandleFunc("GET /v1/tenants/{tenant}/lint", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.RunMemoryLint())
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/lint/autofix", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.AutoFixLint())
	})
	mux.HandleFunc("GET /v1/tenants/{tenant}/assertions", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"assertions": vm.ListAssertions()})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/assertions", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.MemoryAssertion
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.AddAssertion(req))
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/assertions/seed", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"assertions": vm.SeedDefaultAssertions()})
	})
	mux.HandleFunc("DELETE /v1/tenants/{tenant}/assertions/{id}", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]bool{"deleted": vm.DeleteAssertion(r.PathValue("id"))})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/assertions/run", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.RunAssertions())
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/vault/status", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.VaultStatus(*vaultFlag))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/vault/sync", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Direction string `json:"direction"` // export | import | both
		}
		_ = json.NewDecoder(r.Body).Decode(&req)
		if req.Direction == "" {
			req.Direction = "export"
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		switch req.Direction {
		case "import":
			rep, err := vm.SyncFromVault(*vaultFlag)
			if err != nil {
				writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
				return
			}
			writeJSON(w, http.StatusOK, rep)
		case "both":
			impRep, err := vm.SyncFromVault(*vaultFlag)
			if err != nil {
				writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
				return
			}
			expRep, err := vm.ExportToVault(*vaultFlag)
			if err != nil {
				writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
				return
			}
			impRep.Direction = "both"
			impRep.FilesWritten = expRep.FilesWritten
			writeJSON(w, http.StatusOK, impRep)
		default:
			rep, err := vm.ExportToVault(*vaultFlag)
			if err != nil {
				writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
				return
			}
			writeJSON(w, http.StatusOK, rep)
		}
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/timeline/{id}/rollback", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		rec, ok := vm.RollbackTimeline(r.PathValue("id"))
		if !ok {
			writeJSON(w, http.StatusNotFound, map[string]string{"error": "timeline record not found"})
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "record": rec})
	})

	// Point-in-Time Historical Snapshot Query
	mux.HandleFunc("GET /v1/tenants/{tenant}/timeline/at", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		ts, _ := strconv.ParseInt(r.URL.Query().Get("ts"), 10, 64)
		writeJSON(w, http.StatusOK, vm.SnapshotAt(ts))
	})

	// Mistake Immunity System ("犯错免疫系统")
	mux.HandleFunc("GET /v1/tenants/{tenant}/immunity", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"rules": vm.ListImmunityRules()})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/immunity", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Trigger   string `json:"trigger"`
			Forbidden string `json:"forbidden"`
			Preferred string `json:"preferred"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.AddImmunityRule(req.Trigger, req.Forbidden, req.Preferred))
	})
	mux.HandleFunc("DELETE /v1/tenants/{tenant}/immunity/{id}", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]bool{"deleted": vm.DeleteImmunityRule(r.PathValue("id"))})
	})

	// Memory Attribution ("Memory Blame")
	mux.HandleFunc("POST /v1/tenants/{tenant}/blame", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Reply        string   `json:"reply"`
			CandidateIDs []string `json:"candidate_ids"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"attributions": vm.AttributeReply(req.Reply, req.CandidateIDs)})
	})

	// App-Permission Capability Sandbox & Ephemeral Leases
	mux.HandleFunc("GET /v1/tenants/{tenant}/capabilities", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"capabilities": vm.ListCapabilities()})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/capabilities", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.IssueCapabilityRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.IssueCapability(req))
	})
	mux.HandleFunc("DELETE /v1/tenants/{tenant}/capabilities/{token}", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]bool{"revoked": vm.RevokeCapability(r.PathValue("token"))})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/capabilities/{token}/recall", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.RecallRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		b, ok, errMsg := vm.RecallWithCapability(r.PathValue("token"), req)
		if !ok {
			writeJSON(w, http.StatusForbidden, map[string]string{"error": errMsg})
			return
		}
		writeJSON(w, http.StatusOK, b)
	})

	// Canary Honey-Token Defense
	mux.HandleFunc("GET /v1/tenants/{tenant}/canaries", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{"canaries": vm.ListCanaries()})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/canaries/tokenize", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Text         string `json:"text"`
			UpstreamHost string `json:"upstream_host"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		masked, issued := vm.TokenizeWithCanary(req.Text, req.UpstreamHost)
		writeJSON(w, http.StatusOK, map[string]any{"masked": masked, "canaries": issued})
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/canaries/verify", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			ProbeText string `json:"probe_text"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.VerifyCanaryLeak(req.ProbeText))
	})

	// E2EE Zero-Knowledge Cross-Device Sync
	mux.HandleFunc("POST /v1/tenants/{tenant}/sync/e2ee/export", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Passphrase string `json:"passphrase"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		blob, err := vm.ExportEncryptedSyncBlob(req.Passphrase)
		if err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, blob)
	})
	mux.HandleFunc("POST /v1/tenants/{tenant}/sync/e2ee/import", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Passphrase string               `json:"passphrase"`
			Blob       cognivm.E2EESyncBlob `json:"blob"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		rep, err := vm.ImportEncryptedSyncBlob(req.Passphrase, req.Blob)
		if err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, rep)
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/playground/chat", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.PlaygroundChatRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.PlaygroundChat(req, proxyCfg, engine.Shield()))
	})

	// Zero-Ripple Unlearning & Base Model Migration
	mux.HandleFunc("POST /v1/tenants/{tenant}/unlearn/propose", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Topic        string   `json:"topic"`
			RelatedTerms []string `json:"related_terms"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{
			"candidates": vm.ProposeUnlearning(req.Topic, req.RelatedTerms),
		})
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/unlearn/execute", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Topic      string                        `json:"topic"`
			Candidates []cognivm.UnlearningCandidate `json:"candidates"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.ExecuteUnlearning(req.Topic, req.Candidates))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/migrate", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			BaseModelVersion string `json:"base_model_version"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		rebuilt := vm.MigrateBaseModel(req.BaseModelVersion)
		writeJSON(w, http.StatusOK, map[string]any{
			"base_model_version": req.BaseModelVersion,
			"rebuilt_pages":      rebuilt,
		})
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/stats", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Stats())
	})

	// Localhost Security Middleware: prevents DNS Rebinding & Cross-Origin browser CSRF attacks
	// from malicious websites attempting to read/mutate http://localhost:8080/v1/*
	isLoopbackHost := func(h string) bool {
		host := h
		if parsedHost, _, err := net.SplitHostPort(h); err == nil {
			host = parsedHost
		}
		host = strings.Trim(strings.ToLower(strings.TrimSpace(host)), "[]")
		return host == "localhost" || host == "127.0.0.1" || host == "::1"
	}
	var handler http.Handler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != "" && !isLoopbackHost(r.Host) {
			writeJSON(w, http.StatusForbidden, map[string]string{"error": "forbidden: non-loopback Host header (DNS rebinding guard)"})
			return
		}
		if origin := r.Header.Get("Origin"); origin != "" {
			if u, err := url.Parse(origin); err != nil || !isLoopbackHost(u.Host) {
				writeJSON(w, http.StatusForbidden, map[string]string{"error": "forbidden: cross-origin browser access blocked"})
				return
			}
		}
		if strings.HasPrefix(r.URL.Path, "/v1/") {
			w.Header().Set("Cache-Control", "no-store")
		}
		if mode := r.Header.Get("X-CogniVM-Exposure"); mode != "" && mode != cognivm.ExposurePrivateSolo && strings.HasPrefix(r.URL.Path, "/v1/tenants/") {
			parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
			allowed := len(parts) == 4 && ((parts[3] == "snapshot" && r.Method == http.MethodGet) || (parts[3] == "recall" && r.Method == http.MethodPost))
			if !allowed {
				denySharedWrite(w, r)
				return
			}
		}
		mux.ServeHTTP(w, r)
	})
	if *apiKey != "" {
		expected := "Bearer " + *apiKey
		prev := handler
		handler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if len(r.URL.Path) >= 4 && r.URL.Path[:4] == "/v1/" {
				if r.Header.Get("Authorization") != expected && r.Header.Get("X-CogniVM-API-Key") != *apiKey {
					writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "unauthorized"})
					return
				}
			}
			prev.ServeHTTP(w, r)
		})
	}

	// Optional Background Automations: Auto-Vault Sync & Idle Auto-Dreaming
	bgCtx, bgCancel := context.WithCancel(context.Background())
	defer bgCancel()
	if *autoVault {
		go func() {
			ticker := time.NewTicker(5 * time.Second)
			defer ticker.Stop()
			for {
				select {
				case <-bgCtx.Done():
					return
				case <-ticker.C:
					vm := engine.GetOrCreate("demo-user")
					_, _ = vm.SyncFromVault(*vaultFlag)
				}
			}
		}()
	}
	if *autoDreamMins > 0 {
		go func() {
			ticker := time.NewTicker(time.Duration(*autoDreamMins) * time.Minute)
			defer ticker.Stop()
			model := *localLLMModel
			if model == "" {
				model = *local7bModel
			}
			for {
				select {
				case <-bgCtx.Done():
					return
				case <-ticker.C:
					vm := engine.GetOrCreate("demo-user")
					vm.DreamConsolidate(*localLLMURL, model)
				}
			}
		}()
	}

	srv := &http.Server{
		Addr:              *addr,
		Handler:           handler,
		ReadHeaderTimeout: 5 * time.Second,
	}

	go func() {
		proxyURL := "http://localhost" + *addr + "/v1"
		uiURL := "http://localhost" + *addr
		log.Printf("\n  🛡️  CogniVM Local Privacy Firewall & Memory Active\n"+
			"  ─────────────────────────────────────────────────────────────────────\n"+
			"  • Visual Shield Dashboard : %s\n"+
			"  • Cloud Upstream          : %s\n"+
			"  • Local Private LLM       : %s\n"+
			"  • Persistent WAL          : %s\n\n"+
			"  📋 Copy-Paste 1-Line Integration (Zero Manual Config):\n"+
			"    • Codex CLI     : OPENAI_BASE_URL=%s codex\n"+
			"    • Cursor IDE    : cognivm-gateway connect cursor  (or Base URL: %s)\n"+
			"    • Claude Code   : cognivm-gateway connect claude\n"+
			"    • Cherry Studio : Settings -> OpenAI -> API Host = %s\n"+
			"    • 10s Live Demo : cognivm-gateway demo\n",
			uiURL, cloudSource, localSource, *dataDir,
			proxyURL, proxyURL, proxyURL)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("server error: %v", err)
		}
	}()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	<-sigCh
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
}
