package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

// Native Zero-Dependency Go Stdio MCP Server (`cognivm mcp`):
// Single-Writer Architecture:
//   1. First probes the running local CogniVM HTTP daemon (default http://127.0.0.1:8080/healthz).
//      When live, ALL MCP tool calls forward over loopback HTTP to the single daemon process —
//      completely eliminating multi-process memory split-brain and WAL compaction races!
//   2. Only if no daemon is running does it fall back to standalone local WAL mode.

type mcpRPCReq struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      any             `json:"id,omitempty"`
	Method  string          `json:"method"`
	Params  json.RawMessage `json:"params,omitempty"`
}

type mcpRPCResp struct {
	JSONRPC string `json:"jsonrpc"`
	ID      any    `json:"id,omitempty"`
	Result  any    `json:"result,omitempty"`
	Error   any    `json:"error,omitempty"`
}

func probeLocalDaemon(serverURL string) bool {
	client := &http.Client{Timeout: 180 * time.Millisecond}
	resp, err := client.Get(strings.TrimRight(serverURL, "/") + "/healthz")
	if err != nil {
		return false
	}
	_ = resp.Body.Close()
	return resp.StatusCode == http.StatusOK
}

func runMCPStdioServer(args []string) {
	dataDir := defaultDataDir()
	tenant := "demo-user"
	serverURL := "http://127.0.0.1:8080"
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--data", "-d":
			if i+1 < len(args) {
				dataDir = args[i+1]
				i++
			}
		case "--tenant", "-t":
			if i+1 < len(args) {
				tenant = args[i+1]
				i++
			}
		case "--server", "-s":
			if i+1 < len(args) {
				serverURL = strings.TrimRight(args[i+1], "/")
				i++
			}
		}
	}

	var fallbackEngine *cognivm.MultiTenantEngine
	var fallbackVM *cognivm.TenantVM
	getFallbackVM := func() *cognivm.TenantVM {
		if fallbackVM != nil {
			return fallbackVM
		}
		fallbackEngine = cognivm.NewMultiTenantEngine("gemini-4-v1", 2000)
		if dataDir != "" {
			_, _ = fallbackEngine.EnableWAL(dataDir)
		}
		fallbackVM = fallbackEngine.GetOrCreate(tenant)
		return fallbackVM
	}
	defer func() {
		if fallbackEngine != nil {
			_ = fallbackEngine.CloseWAL()
		}
	}()

	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 0, 64*1024), 4*1024*1024)
	enc := json.NewEncoder(os.Stdout)

	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" {
			continue
		}
		var req mcpRPCReq
		if err := json.Unmarshal([]byte(line), &req); err != nil {
			continue
		}
		if req.ID == nil && strings.HasPrefix(req.Method, "notifications/") {
			continue
		}

		switch req.Method {
		case "initialize":
			_ = enc.Encode(mcpRPCResp{
				JSONRPC: "2.0",
				ID:      req.ID,
				Result: map[string]any{
					"protocolVersion": "2024-11-05",
					"capabilities":    map[string]any{"tools": map[string]any{}},
					"serverInfo":      map[string]string{"name": "cognivm-go-mcp", "version": "2.0.0"},
				},
			})

		case "tools/list":
			_ = enc.Encode(mcpRPCResp{
				JSONRPC: "2.0",
				ID:      req.ID,
				Result: map[string]any{
					"tools": []map[string]any{
						{
							"name":        "cognivm_recall",
							"description": "Recall privacy-governed L1/L2 memories, exact facts, Mistake Immunity guardrails, and zero-shot Cross-Domain Meta-Schemas.",
							"inputSchema": map[string]any{
								"type": "object",
								"properties": map[string]any{
									"query":            map[string]string{"type": "string", "description": "User query or task context"},
									"exposure_context": map[string]string{"type": "string", "description": "private_solo | public_screen | proactive_push"},
								},
								"required": []string{"query"},
							},
						},
						{
							"name":        "cognivm_ingest",
							"description": "Write a new preference, rule, or belief update through Predictive Coding Surprise Gate and SPCS v1.0 privacy gate (blocks S4).",
							"inputSchema": map[string]any{
								"type": "object",
								"properties": map[string]any{
									"content":         map[string]string{"type": "string"},
									"hard_constraint": map[string]string{"type": "boolean"},
								},
								"required": []string{"content"},
							},
						},
						{
							"name":        "cognivm_solve_constraints",
							"description": "Compile active memories into an executable Decision Contract, resolving multi-entity conflicts before generation.",
							"inputSchema": map[string]any{
								"type": "object",
								"properties": map[string]any{
									"query": map[string]string{"type": "string"},
								},
								"required": []string{"query"},
							},
						},
						{
							"name":        "cognivm_lint",
							"description": "Run the 5-rule Memory Health Linter and return a 0-100 Cognitive Health Score with detected contradictions or exposure risks.",
							"inputSchema": map[string]any{"type": "object", "properties": map[string]any{}},
						},
						{
							"name":        "cognivm_mask_secrets",
							"description": "Locally mask API keys, DB URIs, webhooks, custom confidential terms, and bucketed sensitive values while preserving 127.0.0.1.",
							"inputSchema": map[string]any{
								"type": "object",
								"properties": map[string]any{
									"text": map[string]string{"type": "string"},
								},
								"required": []string{"text"},
							},
						},
					},
				},
			})

		case "tools/call":
			var p struct {
				Name      string         `json:"name"`
				Arguments map[string]any `json:"arguments"`
			}
			_ = json.Unmarshal(req.Params, &p)
			var textOut string
			if probeLocalDaemon(serverURL) {
				textOut = handleMCPToolViaDaemon(serverURL, tenant, p.Name, p.Arguments)
			} else {
				textOut = handleMCPToolCall(getFallbackVM(), p.Name, p.Arguments)
			}
			_ = enc.Encode(mcpRPCResp{
				JSONRPC: "2.0",
				ID:      req.ID,
				Result: map[string]any{
					"content": []map[string]string{{"type": "text", "text": textOut}},
				},
			})

		default:
			_ = enc.Encode(mcpRPCResp{
				JSONRPC: "2.0",
				ID:      req.ID,
				Error:   map[string]any{"code": -32601, "message": "method not found: " + req.Method},
			})
		}
	}
}

func daemonJSONCall(method, url string, payload any) ([]byte, error) {
	var bodyReader io.Reader
	if payload != nil {
		b, _ := json.Marshal(payload)
		bodyReader = bytes.NewReader(b)
	}
	req, err := http.NewRequest(method, url, bodyReader)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	client := &http.Client{Timeout: 10 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	return io.ReadAll(io.LimitReader(resp.Body, 4<<20))
}

func handleMCPToolViaDaemon(serverURL, tenant, name string, args map[string]any) string {
	strArg := func(k string) string {
		if v, ok := args[k].(string); ok {
			return v
		}
		return ""
	}
	boolArg := func(k string) bool {
		if v, ok := args[k].(bool); ok {
			return v
		}
		return false
	}
	base := fmt.Sprintf("%s/v1/tenants/%s", serverURL, tenant)
	switch name {
	case "cognivm_recall":
		raw, err := daemonJSONCall(http.MethodPost, base+"/recall", map[string]any{
			"query":            strArg("query"),
			"exposure_context": strArg("exposure_context"),
		})
		if err != nil {
			return "daemon error: " + err.Error()
		}
		var b cognivm.RecallBundle
		if json.Unmarshal(raw, &b) == nil && b.RenderedPrefix != "" {
			return b.RenderedPrefix
		}
		return "(No relevant memory recalled or suppressed by privacy/modality gate)"
	case "cognivm_ingest":
		raw, err := daemonJSONCall(http.MethodPost, base+"/cognitive/predictive-ingest", map[string]any{
			"content":           strArg("content"),
			"hard_constraint":   boolArg("hard_constraint"),
			"immediate_confirm": true,
		})
		if err != nil {
			return "daemon error: " + err.Error()
		}
		return string(raw)
	case "cognivm_solve_constraints":
		raw, err := daemonJSONCall(http.MethodPost, base+"/cognitive/solve", map[string]any{
			"query": strArg("query"),
		})
		if err != nil {
			return "daemon error: " + err.Error()
		}
		var c cognivm.DecisionContract
		if json.Unmarshal(raw, &c) == nil && c.RenderedContract != "" {
			return c.RenderedContract
		}
		return string(raw)
	case "cognivm_lint":
		raw, err := daemonJSONCall(http.MethodGet, base+"/lint", nil)
		if err != nil {
			return "daemon error: " + err.Error()
		}
		return string(raw)
	case "cognivm_mask_secrets":
		v := cognivm.NewPIIVault()
		masked, n := v.Tokenize(strArg("text"))
		return fmt.Sprintf("[Masked %d item(s)]\n%s", n, masked)
	default:
		return "unknown tool: " + name
	}
}

func handleMCPToolCall(vm *cognivm.TenantVM, name string, args map[string]any) string {
	strArg := func(k string) string {
		if v, ok := args[k].(string); ok {
			return v
		}
		return ""
	}
	boolArg := func(k string) bool {
		if v, ok := args[k].(bool); ok {
			return v
		}
		return false
	}

	switch name {
	case "cognivm_recall":
		b := vm.Recall(cognivm.RecallRequest{
			Query:           strArg("query"),
			ExposureContext: strArg("exposure_context"),
		})
		if b.RenderedPrefix == "" {
			return "(No relevant memory recalled or suppressed by privacy/modality gate)"
		}
		return b.RenderedPrefix
	case "cognivm_ingest":
		res := vm.PredictiveIngest(cognivm.IngestRequest{
			Content:          strArg("content"),
			HardConstraint:   boolArg("hard_constraint"),
			ImmediateConfirm: true,
		})
		b, _ := json.MarshalIndent(res, "", "  ")
		return string(b)
	case "cognivm_solve_constraints":
		c := vm.SolveConstraints(strArg("query"), cognivm.ExposurePrivateSolo)
		return c.RenderedContract
	case "cognivm_lint":
		rep := vm.RunMemoryLint()
		b, _ := json.MarshalIndent(rep, "", "  ")
		return string(b)
	case "cognivm_mask_secrets":
		v := cognivm.NewPIIVault()
		masked, n := v.Tokenize(strArg("text"))
		return fmt.Sprintf("[Masked %d item(s)]\n%s", n, masked)
	default:
		return "unknown tool: " + name
	}
}
