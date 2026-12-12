<div align="center">

<img src="assets/cognivm_logo.png" alt="CogniVM" width="76" style="border-radius: 18px;" />

# CogniVM

### A local proxy between your coding AI and cloud LLMs that masks secrets/PII before they leave your laptop and keeps your dev memory contradiction-free.

**给开发者用的本地 AI 编程防泄密防火墙与可控记忆代理：粘贴 `.env`、日志和连接串时自动在本地打码（放行 `127.0.0.1` 不破坏调试），云端回复回来无感还原，改口换技术栈自动淘汰旧记忆。**

[![Release v2.1.0](https://img.shields.io/badge/Release-v2.1.0-09090B?style=for-the-badge)](https://github.com/maile456/cognivm/releases/tag/v2.1.0)
[![Live Demo](https://img.shields.io/badge/Live%20Showcase-GitHub%20Pages-2B6B59?style=for-the-badge)](https://maile456.github.io/cognivm/)
[![Go 1.25+](https://img.shields.io/badge/Go-Single%20Binary-00ADD8?style=for-the-badge)](gateway/)
[![Zero Dependencies](https://img.shields.io/badge/Runtime%20Deps-Zero-1C1917?style=for-the-badge)](gateway/go.mod)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=for-the-badge)](LICENSE)

</div>

## Research branch · Which call examples survive the next edit?

[中文研究说明](README.zh-CN.md) · [Reproduce](research/ARTIFACT.md) · [Trace-derived tables](research/results/TABLES.md) · [Assumptions and proof](TRUE_INNOVATION.md) · [Six challenges](research/REVIEW.md)

A local coding agent wants to show a cloud reviewer a definition and one test that calls it for each requested API. Editing a single test file can invalidate several examples at once. The research SDK groups APIs backed by just one common file, marks APIs backed by multiple files, then optimizes which definitions fit. This lets the optimizer forget processed file names while retaining the exact worst-case count. It runs separately from the production proxy.

```sh
python -m pip install -r research/requirements.txt
python -X utf8 reproduce.py
```

In 1,188 CogniVM queries, W counts pairs guaranteed after losing one test file, N counts current pairs, and Next measures pairs surviving the actual next commit touching the package where available. Go W covers 423 external standard library queries. Higher is better. Counts are sums across overlapping requests.

| Selector / 选择器 | W | N | Next | Go W |
|---|---:|---:|---:|---:|
| v1.5.0 L2 | 2096 | 4149 | 2226 | 740 |
| FTS5 BM25 | 2459 | 5102 | 2782 | 774 |
| TF-IDF | 2349 | 4890 | 2632 | 773 |
| Pair greedy | 3117 | 5534 | 2943 | 816 |
| HiGHS | 3153 | 5630 | 3007 | 816 |
| nominal | 2305 | 5684 | 3031 | 651 |
| single | 2665 | 5658 | 3051 | 672 |
| named | 3153 | 5630 | 3007 | 816 |
| enumerate | 3153 | 5630 | 3007 | 816 |
| **full** | **3153** | 5630 | 3007 | **816** |

Nominal drops the worst-case objective. Single restricts witness options. Named keeps file names. Enumerate tries definition subsets. The two exact ablations and HiGHS matched full. Across all cases, full beat pair greedy 36 times on W with 1,575 ties. The external W results tied on every query. On actual successor commits, nominal retained more pairs than full. Implementation changes or edits to multiple test files fall outside the guarantee. Static direct calls may never execute. No model success rate or confidentiality guarantee was measured.

The v2.1.0 product overview below describes the pre-existing gateway. Its historical demonstrations and scores are separate from the study above.

---

### What Actually Happens On The Wire

| 1. You Paste (in Cursor / Codex / Claude) | 2. Cloud LLM Actually Sees | 3. You Receive (Auto-Restored Locally) |
| :--- | :--- | :--- |
| `OPENAI_API_KEY=sk-proj-9988...abcde`<br>`DATABASE_URL=postgres://admin:Prod99!@10.24.88.19:5432/app`<br>`BP 168/105 · Salary 28500`<br>`http://127.0.0.1:8080/healthz ok` | `OPENAI_API_KEY=<SECRET_1>` *(or Canary decoy)*<br>`DATABASE_URL=<DB_URI_1>`<br>`BP <BP_STAGE2_HIGH_1> · Salary <INCOME_20K_35K_1>`<br>`http://127.0.0.1:8080/healthz ok`<br>*(0 raw secrets sent; clinical/range utility & loopback preserved)* | `Check your Postgres pool on`<br>`postgres://admin:Prod99!@10.24.88.19:5432/app`<br>`and rotate sk-proj-9988...abcde.`<br>*(works in gzip & cross-chunk SSE streams)* |

---

### What's New in v2.1.0 — Beyond a Static "Filing Cabinet"

| Pillar | What CogniVM v2.1.0 Does |
| :--- | :--- |
| **Active Privacy & Forensics** | **Bucketed Semantic Pseudonymization** (`168/105` → `<BP_STAGE2_HIGH_1>`, `28500` → `<INCOME_20K_35K_1>`) preserves cloud reasoning without leaking exact values; **Custom Business Confidential Watchlist** (`<CONFIDENTIAL_N>`) masks unformatted project codenames/clients; **`--canary` Honey-Tokens** catch untrusted relays; **Localhost CSRF/DNS-Rebinding guard** + **Scoped Capability Sandboxes (`X-CogniVM-Cap`)**. |
| **4 Cognitive Memory Paradigms** | **Predictive Coding Surprise Gate** suppresses **93.8%** of redundant routine writes (with proxy code/stacktrace noise filtering); **Cross-Domain Meta-Schema** enables **100%** zero-shot transfer to unseen domains; **Implicit Reconsolidation** splits rules by context (`default:0.95 \| 商务应酬:0.35`); **Executable Constraint Solver** resolves multi-entity conflicts into a Decision Contract before calling the LLM. |
| **Memory Engineering & QA** | **Mistake Immunity** auto-captures your corrections so AI stops repeating mistakes; **Memory Blame (`git blame`)** attributes every reply to exact memory entries; **Memory Linter (0–100 score + 1-click Auto-Fix)** & **Regression Assertions** unit-test your AI's memory. |
| **Unified Single-Binary OS** | **One Go binary = Proxy + Native Single-Writer Stdio MCP (`cognivm mcp`) + Clearfolio Web OS (`http://localhost:8080`)** with Simple/Pro UI mode, Warm Paper / Espresso dark theme, 5-Axis Radar, Interactive Pan/Zoom Graph, 1-click Guided Tour, Bidirectional Markdown/Git Vault (`~/.cognivm/vault`), WAL Compaction, and PBKDF2 + AES-256-GCM E2EE Sync (`cognivm sync push/pull`). |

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
- **Unified Single-Binary Architecture**: The Go 1.25 stdlib binary (`gateway/`) is the **single production engine** (Multi-Protocol Proxy + Native Single-Writer Stdio MCP `cognivm mcp` + Clearfolio Cognitive OS UI at `http://localhost:8080` — zero Python or external DB required). The `cognivm/` Python directory serves purely as a lightweight SDK and offline evaluation benchmark suite.
- **Verification**: `go test -v ./...` (**45/45 passing**), `go run ./cmd/ablation` (reproducible v2.1 ablation table), `go run ./cmd/deveval` (30/30 passing), `pytest` (16/16 passing).

### 3. Advanced CLI Flags, Sync CLI & Research Docs
- Flags: `--addr`, `--cloud`, `--local`, `--local-llm-model`, `--embed-model`, `--data`, `--vault`, `--auto-vault`, `--auto-dream-minutes`, `--canary`, `--offline-audit`, `--show-diff`, `--no-persist`, `--api-key`.
- Zero-Knowledge Sync CLI: `cognivm sync push backup.cvm.json --passphrase <secret>` / `cognivm sync pull backup.cvm.json --passphrase <secret>`.
- Deep-dive specs: [ARCHITECTURE.md](ARCHITECTURE.md) · [PRIVACY_STANDARD.md](PRIVACY_STANDARD.md) · [EXPERIMENTS.md](EXPERIMENTS.md).

</details>

---

## License

MIT — see [LICENSE](LICENSE).
