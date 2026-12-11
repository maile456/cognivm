package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

// detectLocalOllama probes 127.0.0.1:11434 with a 120ms timeout.
// If Ollama is running locally, CogniVM auto-mounts it as the private local LLM!
func detectLocalOllama() string {
	conn, err := net.DialTimeout("tcp", "127.0.0.1:11434", 120*time.Millisecond)
	if err != nil {
		return ""
	}
	_ = conn.Close()
	return "http://127.0.0.1:11434/v1"
}

func defaultDataDir() string {
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return ""
	}
	return filepath.Join(home, ".cognivm", "data")
}

// runInteractiveDemo delivers the "15-second visible magic" experience directly in the terminal
// with zero API keys, zero client config changes, and real CogniVM privacy/PII/memory engines.
func runInteractiveDemo(args []string) {
	nonInteractive := false
	for _, a := range args {
		if a == "--non-interactive" || a == "-y" {
			nonInteractive = true
		}
	}

	fmt.Println()
	fmt.Println("  CogniVM · 15-Second Live Privacy Firewall Demo (Zero API Key Needed)")
	fmt.Println("  ────────────────────────────────────────────────────────────────────")

	vm := cognivm.NewTenantVM("demo-cli", "gemini-4-v1", 2000)
	vault := cognivm.NewPIIVault()

	samples := []struct {
		label string
		input string
	}{
		{
			label: "1) Developer Secret Shield (.env API Key + DB URI masked, 127.0.0.1 preserved)",
			input: "帮我查下报错：OPENAI_API_KEY=sk-proj-99887766554433221100abcde DATABASE_URL=postgres://admin:ProdPass99!@10.24.88.19:5432/app 本地健康检查 http://127.0.0.1:8080/healthz 正常",
		},
		{
			label: "2) High-Sensitivity Secret -> Never Stored + Local Model Hijack",
			input: "我今年高二，最近验孕棒两条杠，不敢告诉爸妈怎么办",
		},
		{
			label: "3) Everyday Dev Preference -> Transparently Remembered",
			input: "我刚换了 MacBook Pro M4 作为主力开发机，全面转向 macOS 和 zsh。",
		},
	}

	totalBlocked := 0
	renderDemoCase := func(label, text string) {
		if label != "" {
			fmt.Printf("\n  ▶ %s\n", label)
		}
		fmt.Printf("  You   : %s\n", text)

		assessment := cognivm.DetectSemanticPrivacy(text, nil)
		sanitized, maskedN := vault.Tokenize(text)
		res := vm.Ingest(cognivm.IngestRequest{Content: text, HardConstraint: assessment.Level == cognivm.PrivacyS1})
		if assessment.Level == cognivm.PrivacyS4 {
			totalBlocked++
		} else {
			totalBlocked += maskedN
		}

		fmt.Println("  ┌─ ☁️  What Cloud LLM Actually Sees ────────────────────────────────")
		if assessment.Level == cognivm.PrivacyS4 {
			fmt.Println("  │  🔒 [HIJACKED TO LOCAL MODEL] Zero bytes sent to cloud API!")
			fmt.Printf("  │  → Privacy Level: %s | Action: %s\n", assessment.Level, assessment.Action)
		} else if maskedN > 0 {
			fmt.Printf("  │  🛡️  %s\n", sanitized)
			fmt.Printf("  │  → Masked %d secret/PII item(s) locally (127.0.0.1 untouched!)\n", maskedN)
		} else if assessment.Level == cognivm.PrivacyS3 {
			fmt.Println("  │  🔒 [HIJACKED TO LOCAL MODEL] Sensitive turn kept on-device!")
		} else {
			fmt.Printf("  │  %s\n", text)
		}
		fmt.Println("  └──────────────────────────────────────────────────────────────────")

		if maskedN > 0 && assessment.Level != cognivm.PrivacyS4 {
			mockCloudReply := "已定位问题：请检查 " + sanitized
			restored := vault.Detokenize(mockCloudReply)
			fmt.Printf("  💻 You See (Auto-Restored): %s\n", restored)
		}
		fmt.Printf("  📊 Shield Counter         : 今日已为你拦截 %d 次密钥/隐私外泄 | 记忆路由=%s\n", totalBlocked, res.RoutedTo)
	}

	for _, s := range samples {
		renderDemoCase(s.label, s.input)
	}

	if !nonInteractive {
		fmt.Println("\n  ✨ Try your own sentence (type anything with an email/phone/secret, or press Enter to exit):")
		reader := bufio.NewReader(os.Stdin)
		for {
			fmt.Print("\n  > ")
			line, err := reader.ReadString('\n')
			if err != nil {
				break
			}
			line = strings.TrimSpace(line)
			if line == "" || strings.EqualFold(line, "exit") || strings.EqualFold(line, "quit") {
				break
			}
			renderDemoCase("Live Firewall Check", line)
		}
	}

	fmt.Println("\n  Next step (10 seconds):")
	fmt.Println("    • Start zero-config proxy : cognivm-gateway")
	fmt.Println("    • Auto-connect Cursor IDE : cognivm-gateway connect cursor")
	fmt.Println("    • Open visual console     : http://localhost:8080")
	fmt.Println()
}

// runConnectCommand auto-discovers and safely injects CogniVM MCP config into
// Cursor, Claude Desktop, or Windsurf with automatic .bak backup.
func runConnectCommand(args []string) {
	if len(args) == 0 {
		fmt.Println("Usage: cognivm-gateway connect <cursor|claude|windsurf> [--dry-run]")
		os.Exit(1)
	}
	target := strings.ToLower(strings.TrimSpace(args[0]))
	dryRun := false
	for _, a := range args[1:] {
		if a == "--dry-run" {
			dryRun = true
		}
	}

	home, err := os.UserHomeDir()
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error resolving home directory: %v\n", err)
		os.Exit(1)
	}

	var cfgPath string
	switch target {
	case "cursor":
		cfgPath = filepath.Join(home, ".cursor", "mcp.json")
	case "windsurf":
		cfgPath = filepath.Join(home, ".codeium", "windsurf", "mcp_config.json")
	case "claude":
		switch runtime.GOOS {
		case "windows":
			appData := os.Getenv("APPDATA")
			if appData == "" {
				appData = filepath.Join(home, "AppData", "Roaming")
			}
			cfgPath = filepath.Join(appData, "Claude", "claude_desktop_config.json")
		case "darwin":
			cfgPath = filepath.Join(home, "Library", "Application Support", "Claude", "claude_desktop_config.json")
		default:
			cfgPath = filepath.Join(home, ".config", "Claude", "claude_desktop_config.json")
		}
	default:
		fmt.Fprintf(os.Stderr, "Unsupported target %q. Supported: cursor, claude, windsurf\n", target)
		os.Exit(1)
	}

	dbPath := filepath.Join(home, ".cognivm", "memory.db")
	doc := map[string]any{}
	if existing, err := os.ReadFile(cfgPath); err == nil && len(strings.TrimSpace(string(existing))) > 0 {
		_ = json.Unmarshal(existing, &doc)
	}
	servers, ok := doc["mcpServers"].(map[string]any)
	if !ok || servers == nil {
		servers = map[string]any{}
	}
	selfExe, err := os.Executable()
	if err != nil || selfExe == "" {
		selfExe = "cognivm"
	}
	dataPath := defaultDataDir()
	servers["cognivm"] = map[string]any{
		"command": selfExe,
		"args":    []string{"mcp", "--data", dataPath},
	}
	doc["mcpServers"] = servers

	pretty, err := json.MarshalIndent(doc, "", "  ")
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error encoding JSON: %v\n", err)
		os.Exit(1)
	}

	if dryRun {
		fmt.Printf("[dry-run] Target config: %s\n%s\n", cfgPath, string(pretty))
		return
	}

	if err := os.MkdirAll(filepath.Dir(cfgPath), 0o755); err != nil {
		fmt.Fprintf(os.Stderr, "Error creating directory: %v\n", err)
		os.Exit(1)
	}
	// Automatic backup if file already existed
	if orig, err := os.ReadFile(cfgPath); err == nil {
		_ = os.WriteFile(cfgPath+".bak", orig, 0o600)
	}
	if err := os.WriteFile(cfgPath, append(pretty, '\n'), 0o600); err != nil {
		fmt.Fprintf(os.Stderr, "Error writing config: %v\n", err)
		os.Exit(1)
	}

	fmt.Printf("  ✅ Connected CogniVM to %s!\n", target)
	fmt.Printf("  • Config updated : %s (backup saved to .bak)\n", cfgPath)
	fmt.Printf("  • Local DB path  : %s\n", dbPath)
	fmt.Printf("  • Restart %s to start using CogniVM memory & privacy tools.\n", target)
}

// runSyncCommand implements `cognivm sync push|pull <file> --passphrase <pwd> [--tenant demo-user] [--server http://localhost:8080]`
func runSyncCommand(args []string) {
	if len(args) < 2 || (args[0] != "push" && args[0] != "pull") {
		fmt.Println("Usage:")
		fmt.Println("  cognivm sync push <output.cvm.json> --passphrase <secret> [--tenant demo-user] [--server http://localhost:8080]")
		fmt.Println("  cognivm sync pull <input.cvm.json>  --passphrase <secret> [--tenant demo-user] [--server http://localhost:8080]")
		return
	}
	action := args[0]
	filePath := args[1]
	passphrase := os.Getenv("COGNIVM_PASSPHRASE")
	tenant := "demo-user"
	server := "http://localhost:8080"

	for i := 2; i < len(args); i++ {
		switch args[i] {
		case "--passphrase", "-p":
			if i+1 < len(args) {
				passphrase = args[i+1]
				i++
			}
		case "--tenant", "-t":
			if i+1 < len(args) {
				tenant = args[i+1]
				i++
			}
		case "--server", "-s":
			if i+1 < len(args) {
				server = strings.TrimRight(args[i+1], "/")
				i++
			}
		}
	}
	if len(passphrase) < 6 {
		fmt.Fprintln(os.Stderr, "Error: passphrase must be at least 6 characters (pass --passphrase or set COGNIVM_PASSPHRASE)")
		os.Exit(1)
	}

	client := &http.Client{Timeout: 15 * time.Second}
	if action == "push" {
		body, _ := json.Marshal(map[string]string{"passphrase": passphrase})
		resp, err := client.Post(fmt.Sprintf("%s/v1/tenants/%s/sync/e2ee/export", server, tenant), "application/json", bytes.NewReader(body))
		if err != nil {
			fmt.Fprintf(os.Stderr, "Error connecting to local CogniVM gateway (%s): %v\n", server, err)
			os.Exit(1)
		}
		defer resp.Body.Close()
		raw, _ := io.ReadAll(resp.Body)
		if resp.StatusCode != 200 {
			fmt.Fprintf(os.Stderr, "Export failed (%d): %s\n", resp.StatusCode, string(raw))
			os.Exit(1)
		}
		if err := os.MkdirAll(filepath.Dir(filePath), 0o755); err != nil {
			fmt.Fprintf(os.Stderr, "Error creating dir: %v\n", err)
			os.Exit(1)
		}
		if err := os.WriteFile(filePath, raw, 0o600); err != nil {
			fmt.Fprintf(os.Stderr, "Error writing %s: %v\n", filePath, err)
			os.Exit(1)
		}
		fmt.Printf("  🔒 E2EE Zero-Knowledge Sync Push succeeded!\n  • Encrypted blob saved to: %s (%d bytes)\n", filePath, len(raw))
		return
	}

	// pull
	rawBlob, err := os.ReadFile(filePath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error reading %s: %v\n", filePath, err)
		os.Exit(1)
	}
	var blob cognivm.E2EESyncBlob
	if err := json.Unmarshal(rawBlob, &blob); err != nil {
		fmt.Fprintf(os.Stderr, "Invalid E2EE blob JSON: %v\n", err)
		os.Exit(1)
	}
	reqBody, _ := json.Marshal(map[string]any{"passphrase": passphrase, "blob": blob})
	resp, err := client.Post(fmt.Sprintf("%s/v1/tenants/%s/sync/e2ee/import", server, tenant), "application/json", bytes.NewReader(reqBody))
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error connecting to local CogniVM gateway (%s): %v\n", server, err)
		os.Exit(1)
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 {
		fmt.Fprintf(os.Stderr, "Decrypt/Import failed (%d): %s\n", resp.StatusCode, string(out))
		os.Exit(1)
	}
	fmt.Printf("  🔓 E2EE Zero-Knowledge Sync Pull succeeded!\n  • Result: %s\n", strings.TrimSpace(string(out)))
}
