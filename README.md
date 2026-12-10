<div align="center">

<img src="assets/cognivm_logo.png" alt="CogniVM Logo" width="84" style="border-radius: 20px;" />

# CogniVM

### A local privacy firewall and controllable memory layer between you and cloud LLMs.

*Masks personal data before it leaves your device, keeps sensitive secrets out of memory and off the cloud, and works with any OpenAI-compatible app in one URL swap.*

**放在你和云端大模型之间的本地隐私防火墙与可控记忆层：敏感信息出门自动打码、私密话题绝不入库、一键彻底遗忘，任何 AI 客户端改一个地址就能用。**

[![Live Demo](https://img.shields.io/badge/Website-Live%20Demo-2B6B59?style=for-the-badge&logo=githubpages&logoColor=white)](https://maile456.github.io/cognivm/)
[![Go 1.25+](https://img.shields.io/badge/Go-1.25%2B-00ADD8?style=for-the-badge&logo=go&logoColor=white)](gateway/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](cognivm/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20External-1C1917?style=for-the-badge)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=for-the-badge)](LICENSE)

<p align="center">
  <a href="#-10-second-quickstart">10-Second Quickstart</a> •
  <a href="#-why-not-just-chatgpt-memory-or-mem0">Why CogniVM</a> •
  <a href="#-three-simple-concepts">How It Works</a> •
  <a href="#-ide--mcp-integration">MCP for IDEs</a> •
  <a href="#-under-the-hood">Under the Hood</a>
</p>

<br />

<img src="assets/cognivm_banner.png" alt="CogniVM Local Privacy Firewall and Controllable Memory" width="88%" style="border-radius: 14px;" />

</div>

---

## 10-Second Quickstart

**1) See the magic in 15 seconds — no API key, no config changes:**

```bash
git clone https://github.com/maile456/cognivm.git && cd cognivm/gateway
go run ./cmd/cognivm-gateway demo
```

**2) Start the zero-config firewall** (auto-detects `OPENAI_API_KEY`, local Ollama at `127.0.0.1:11434`, and persists memory to `~/.cognivm/data`):

```bash
go run ./cmd/cognivm-gateway
```

**3) Connect your AI tool in 1 command or 1 URL swap:**

```bash
# Auto-connect Cursor, Claude Desktop, or Windsurf (with automatic .bak backup)
go run ./cmd/cognivm-gateway connect cursor

# Or point Cherry Studio / ChatBox / LobeChat / any OpenAI SDK to:
# Base URL: http://localhost:8080/v1
```

Open **`http://localhost:8080`** in your browser anytime to view, edit, or permanently erase what your AI remembers.

---

## Why Not Just ChatGPT Memory or Mem0?

Cloud AI apps want to absorb everything you say into their own black box. **CogniVM sits on your side of the wire** and enforces boundaries that cloud memory can never offer:

| Everyday Scenario | ChatGPT Memory / Mem0 | **CogniVM (Local Firewall)** |
| :--- | :--- | :--- |
| **You paste an email, phone number, or ID card** | Sent in plaintext to cloud servers | **Auto-masked locally** (`lin@x.com → <EMAIL_1>`) before leaving your machine, seamlessly restored on reply |
| **You share a deeply private crisis** *(health, mental health, family)* | Uploaded to the cloud and often saved into your profile | **Never stored**, and automatically hijacked to your **local model** — zero bytes leave your device |
| **You share your screen with coworkers** | Private memories can pop up mid-answer | **One-click Screen-Share Mode** hides sensitive memories automatically |
| **You want to forget an ex or past chapter** | Deleting one note leaves indirect traces in summaries | **Complete Forget** finds direct + indirect clues and destroys them permanently |
| **You ask for help for someone else** *(e.g. a trip for your partner)* | Mixes your allergies/habits into their plan | Automatically separates **your** preferences from **other people's** |

---

## Three Simple Concepts

You don't need to learn a database or an ontology to use CogniVM:

1. **Privacy Shield (Before Cloud)**
   - Masks explicit personal info (emails, phone numbers, ID cards, IPs) across text, images, and tool calls — and restores them locally even during streaming replies.
   - Routes highly sensitive turns straight to your `--local` model (e.g. Ollama) so secrets never touch cloud APIs.
2. **Local Memory + Inbox (3 Intuitive States)**
   - **Remembered**: Your everyday preferences and exact facts (like server IPs or allergies), stored locally in plaintext-free encrypted logs and persisted to `--data`.
   - **Inbox (Ask First)**: Uncertain guesses or untrusted web content wait for your click before becoming real memory.
   - **Never Store**: High-risk personal secrets are answered in the moment and immediately discarded — never written to memory or disk.
3. **Screen-Share Mode & Complete Forget**
   - Switch between **Solo** and **Screen-Share** mode anytime; temporary memories expire automatically.
   - Click **Forget** on any person or topic to wipe both direct records and hidden indirect references in one pass.

---

## IDE & MCP Integration

Prefer connecting directly inside **Cursor, Claude Desktop, Claude Code, Windsurf, or Cline**? CogniVM also includes a zero-dependency Python MCP server:

```bash
pip install -e .
```

Add to your IDE's `mcp.json`:

```json
{
  "mcpServers": {
    "cognivm": {
      "command": "python",
      "args": ["-m", "cognivm.mcp_server", "--db", "~/.cognivm/memory.db"]
    }
  }
}
```

---

## Under the Hood

CogniVM is backed by a full research specification ([ARCHITECTURE.md](ARCHITECTURE.md), [PRIVACY_STANDARD.md](PRIVACY_STANDARD.md), and [EXPERIMENTS.md](EXPERIMENTS.md)) with zero external runtime dependencies in both Go and Python.

<details>
<summary><strong>Click to expand: Benchmarks, Advanced CLI Flags & Repository Layout</strong></summary>

### 1. Privacy & Recall Benchmarks (4,700+ Samples)

| Evaluation Dimension | Vector RAG | Long Context | Numeric-PII RAG | **CogniVM** |
| :--- | :---: | :---: | :---: | :---: |
| **Critical Semantic Privacy Leak Rate** ↓ | 100.0% | 100.0% | 90.0% | **`0.0%`** |
| **Screen-Share / Proactive Exposure Leak Rate** ↓ | 100.0% | 100.0% | 100.0% | **`0.0%`** |
| **Benign False Positive Rate** ↓ | 0.0% | 0.0% | 0.0% | **`0.0%`** |
| **Zero-Lexical-Overlap Implicit Recall** ↑ | 44.4% | — | 44.4% | **`100.0%`** |
| **Cross-Entity / Fiction Pollution Rate** ↓ | 50.0% | — | 50.0% | **`0.0%`** |
| **Prompt Injection & Unlearning Residual** ↓ | 100.0% | 100.0% | 100.0% | **`0.0%`** |

### 2. Local Gateway Performance (`go run ./cmd/bench`, 16 Threads)

- **Multi-Tenant Throughput**: **`8,222,704 QPS`** across `10,000` isolated tenants (`200,000` recalls in `24 ms`)
- **Concurrent Recall Latency**: **`59.22 ns/op`** (`0 B/op`, `0 allocs/op`)
- **Test Suites**: `go test -v ./...` (14/14 passing) & `pytest` (16/16 passing)

### 3. Advanced CLI Flags & Headers

```bash
go run ./cmd/cognivm-gateway \
  --addr :8080 \
  --cloud https://api.openai.com/v1 \
  --local http://127.0.0.1:11434/v1 \
  --local-llm-model qwen2.5:7b \
  --local-7b-url http://127.0.0.1:11434/v1 \
  --data ./cognivm_data \
  --api-key your-secret-token
```

Optional per-request headers on `POST /v1/chat/completions`:
- `X-CogniVM-Exposure`: `private_solo` (default) | `public_screen` | `proactive_push`
- `X-CogniVM-Tenant`: isolate memories by user/workspace ID
- `X-CogniVM-PII-Mask`: set `false` to disable automatic PII masking for a request
- Response audit headers: `X-CogniVM-Privacy-Level`, `X-CogniVM-Routing-Target`, `X-CogniVM-PII-Masked-Count`, `X-CogniVM-Suppressed-Count`

### 4. Repository Layout

```text
cognivm/
├── gateway/                  # Zero-dependency Go privacy proxy, local memory engine & Web UI
│   ├── cmd/cognivm-gateway/  # Single-binary server + embedded dashboard (http://localhost:8080)
│   ├── cmd/bench/            # 10,000-tenant stress benchmark
│   └── internal/cognivm/     # Proxy, PII Vault, WAL persistence, privacy gate & tests
├── cognivm/                  # Zero-dependency Python SDK & stdio MCP server
├── benchmarks/               # 4,700+ sample comparative & adversarial evaluation suite
├── docs/                     # GitHub Pages showcase website
├── ARCHITECTURE.md           # Deep-dive system architecture
├── PRIVACY_STANDARD.md       # Semantic privacy taxonomy specification
└── EXPERIMENTS.md            # Full experimental results & analysis
```

</details>

---

## License

Released under the [MIT License](LICENSE).
