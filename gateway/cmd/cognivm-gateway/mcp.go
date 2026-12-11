package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"strings"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

// Native Zero-Dependency Go Stdio MCP Server (`cognivm mcp`):
// Eliminates Go vs Python "split-brain" by serving MCP JSON-RPC 2.0 directly from the
// single Go binary backed by the exact same ~/.cognivm/data WAL and cognitive kernel!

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

func runMCPStdioServer(args []string) {
	dataDir := defaultDataDir()
	tenant := "demo-user"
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
		}
	}

	engine := cognivm.NewMultiTenantEngine("gemini-4-v1", 2000)
	if dataDir != "" {
		_, _ = engine.EnableWAL(dataDir)
		defer engine.CloseWAL()
	}
	vm := engine.GetOrCreate(tenant)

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
		// Notifications have no ID and expect no response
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
							"description": "Locally mask API keys, DB URIs, webhooks, and bucketed sensitive values (BP, salary) while preserving 127.0.0.1 and version numbers.",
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
			textOut := handleMCPToolCall(vm, p.Name, p.Arguments)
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
