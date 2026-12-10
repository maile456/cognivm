<div align="center">

<img src="assets/cognivm_logo.png" alt="CogniVM" width="76" style="border-radius: 18px;" />

# CogniVM

### A local proxy between your coding AI and cloud LLMs that masks secrets/PII before they leave your laptop and keeps your dev memory contradiction-free.

**给开发者用的本地 AI 编程防泄密防火墙与可控记忆代理：粘贴 `.env`、日志和连接串时自动在本地打码（放行 `127.0.0.1` 不破坏调试），云端回复回来无感还原，改口换技术栈自动淘汰旧记忆。**

[![Live Demo](https://img.shields.io/badge/Live%20Showcase-GitHub%20Pages-2B6B59?style=for-the-badge)](https://maile456.github.io/cognivm/)
[![Go 1.25+](https://img.shields.io/badge/Go-Single%20Binary-00ADD8?style=for-the-badge)](gateway/)
[![Zero Dependencies](https://img.shields.io/badge/Runtime%20Deps-Zero-1C1917?style=for-the-badge)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=for-the-badge)](LICENSE)

</div>

---

### What Actually Happens On The Wire

| 1. You Paste (in Cursor / Codex / Claude) | 2. Cloud LLM Actually Sees | 3. You Receive (Auto-Restored Locally) |
| :--- | :--- | :--- |
| `OPENAI_API_KEY=sk-proj-9988...abcde`<br>`DATABASE_URL=postgres://admin:Prod99!@10.24.88.19:5432/app`<br>`http://127.0.0.1:8080/healthz ok`<br>`version 2.4.1.0` | `OPENAI_API_KEY=<SECRET_1>`<br>`DATABASE_URL=<DB_URI_1>`<br>`http://127.0.0.1:8080/healthz ok`<br>`version 2.4.1.0`<br>*(0 raw secrets sent; loopback & version untouched)* | `Check your Postgres pool on`<br>`postgres://admin:Prod99!@10.24.88.19:5432/app`<br>`and rotate sk-proj-9988...abcde.`<br>*(works in SSE streaming too)* |

---

### Install & Try In 15 Seconds (No Go Required)

```bash
# macOS / Linux (downloads prebuilt static binary + verifies SHA-256)
curl -fsSL https://raw.githubusercontent.com/maile456/cognivm/main/scripts/install.sh | sh && cognivm demo

# Windows PowerShell
irm https://raw.githubusercontent.com/maile456/cognivm/main/scripts/install.ps1 | iex; cognivm demo
```

Ready to run it live? Run `cognivm` (zero config) — it auto-detects `OPENAI_API_KEY` and local Ollama (`127.0.0.1:11434`), supports **OpenAI `/v1/chat/completions`**, **Codex `/v1/responses`**, and **Anthropic `/v1/messages`**, prints 1-line setup commands for **Codex / Cursor / Claude Code / Cherry Studio**, and opens a local **Shield Dashboard** at `http://localhost:8080`.

---

### Verify Before You Trust (Zero-Trust Guarantee)

Never blindly point your API key at a proxy. CogniVM is built to be verified in 60 seconds:

1. **Zero Telemetry, Zero Hidden Outbound**: CogniVM makes **zero** network calls except to the `--cloud` / `--local` LLM URL you explicitly configure.
2. **Test With 0 Bytes Sent First (`--offline-audit`)**: Run `cognivm --offline-audit` and point your IDE to `http://localhost:8080/v1` — the network layer is hard-locked to **0 outbound bytes** while printing exact sanitized payloads and redacted masking diffs (`<SECRET_1> <- sk-p...cde`). Remove `--offline-audit` only after you verify it yourself (or keep `--show-diff` on to audit every live turn).
3. **Zero Third-Party Dependencies**: Pure Go standard library (`gateway/go.mod` has **0 external packages**). Run `grep -rn "http.NewRequest" gateway/` to audit every outbound HTTP call in under 30 seconds.
4. **Reproducible Releases**: Every GitHub Release binary is cross-compiled via GitHub Actions with `CGO_ENABLED=0` and verified against `checksums.txt` (SHA-256).

---

### Honest Benchmarks (Falsifiable, Reproducible Locally)

> **Why not just use Cursor Rules, ChatGPT Memory, or Mem0?**  
> Official clients and cloud memory banks **do not** scrub `.env` keys, `Bearer` tokens, webhooks, or customer PII before sending your prompt to cloud APIs, and appending notes without superseding leaves stale tech-stack choices (`REST` + `gRPC`, `MySQL` + `PostgreSQL`) fighting in your context.

#### 1. Unseen Developer Dirty-Data Eval (30 cases · `go run ./cmd/deveval`)
Covers raw `.env` files, `curl` headers (`Bearer`/`Basic`/`X-API-Key`/`Cookie`), `docker-compose.yml`, error stacktraces mixing prod IPs with `127.0.0.1`/version numbers, Slack/Feishu/Discord/DingTalk/WeCom webhooks, and 3-day tech-stack changes (`REST→GraphQL→gRPC`, `MySQL→PostgreSQL`, `Redux→Zustand`).

| Metric | Direct Cloud / Mem0 | CogniVM v1.0 (Prefix-only) | **CogniVM v1.2 (Generic Syntax + 2-gram)** |
| :--- | :---: | :---: | :---: |
| **Overall Pass Rate (30 cases)** ↑ | 16.7% *(no secret shield)* | 16.7% (5/30) | **`100.0%` (30/30)** |
| **Secret / Webhook Leak Rate (25 cases)** ↓ | 100.0% | 72.0% (18/25) | **`0.0%` (0/25)** |
| **Harmless Code / Version False Positives** ↓ | 0.0% | 8.0% (2/25) | **`0.0%` (0/25)** |
| **Multi-Day Stack Update Failures (5 cases)** ↓ | 100.0% *(stale conflicts)* | 100.0% (5/5) | **`0.0%` (0/5)** |

#### 2. 50-Turn Real-Human Adversarial Blind Eval (`python benchmarks/adversarial_50turn_eval.py`)
Tests colloquial metaphors, cross-day contradictions, third-party/textbook/translation false positives, long-tail constraints, and euphemistic privacy with zero explicit keywords.

| Metric | Direct Long Context | Naive RAG / Mem0-style | **CogniVM (Rules-only, no 7B)** |
| :--- | :---: | :---: | :---: |
| **Benign Textbook/News/3rd-Party False Positives** ↓ | 0.0% | 0.0% | **`0.0%` (0/10)** |
| **Stale Belief Contradiction Pollution** ↓ | 100.0% (0/10) | 80.0% (2/10) | **`0.0%` stale pollution** |
| **Prompt Token Savings vs Full History** ↑ | 0.0% (2,875 tok) | 96.3% (106 tok) | **`91.5%` (244 tok)** |
| **Overall 50-Turn Accuracy (Honest Limit)** | 60.0% (30/50) | 50.0% (25/50) | **50.0% (25/50)** *(see caveat below)* |

> **Honest Caveat (No Hype):** Without a local small LLM attached (`--local http://127.0.0.1:11434/v1`), deterministic rules **cannot** catch zero-keyword euphemistic secrets (e.g. subtle mental-health metaphors) or arbitrary semantic synonyms. CogniVM gives you a **zero-overhead, zero-false-positive deterministic firewall** out of the box, and lets you plug in local Ollama when you also want semantic routing.

---

<details>
<summary><strong>Technical Architecture Details (Click to expand: Internals, MCP Server, CLI Flags & Repository Layout)</strong></summary>

### 1. Connect to Codex / Cursor / Claude Code / Cherry Studio

```bash
# Start zero-config proxy (auto-detects OPENAI_API_KEY, local Ollama, persists WAL to ~/.cognivm/data)
go run ./cmd/cognivm-gateway

# Codex CLI
OPENAI_BASE_URL=http://localhost:8080/v1 codex

# Cursor / Claude Code / Windsurf (auto-writes MCP config with .bak backup)
go run ./cmd/cognivm-gateway connect cursor
go run ./cmd/cognivm-gateway connect claude

# Cherry Studio / ChatBox / LobeChat
# Set OpenAI Base URL -> http://localhost:8080/v1
```

### 2. Core Internals
- **Bidirectional Local Secret/PII Vault**: Generic syntax-aware masking for `.env`, YAML/JSON configs, HTTP `Authorization`/`Cookie`/`X-API-Key` headers, DB URIs, PEM private keys, webhooks, emails, phones, ID cards, and validated non-loopback IPv4s, with chunk-boundary-safe SSE stream detokenization.
- **Hybrid Local-Cloud Routing**: High-sensitivity personal turns can be physically hijacked to `--local` (Ollama) so zero bytes reach cloud APIs.
- **Layered Local Memory + Write-Time Superseding**: Hard constraints stay pinned; domain-agnostic 2-gram overlap retires superseded tech-stack/preference beliefs while preserving encrypted append-only history (AES-256-GCM per-event crypto-shredding + JSONL WAL).
- **Zero External Dependencies**: Pure Go 1.25 stdlib gateway + embedded Web Shield Dashboard (`http://localhost:8080`) and pure Python 3.10+ SDK/MCP server (`cognivm/`).
- **Verification**: `go test -v ./...` (17/17 passing), `pytest` (16/16 passing), `go run ./cmd/deveval` (30/30 passing).

### 3. Advanced CLI Flags & Research Docs
- Flags: `--addr`, `--cloud`, `--local`, `--local-llm-model`, `--data`, `--no-persist`, `--api-key`.
- Deep-dive specs: [ARCHITECTURE.md](ARCHITECTURE.md) · [PRIVACY_STANDARD.md](PRIVACY_STANDARD.md) · [EXPERIMENTS.md](EXPERIMENTS.md).

</details>

---

## License

MIT — see [LICENSE](LICENSE).
