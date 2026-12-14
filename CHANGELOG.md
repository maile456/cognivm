# Changelog

## Unreleased · Python memory desk

- Install the desk, HTML and command line as a single wheel. Try `python -m cognivm --demo --open` without opening a personal database. [Existing database instructions](README.md).
- Search and filter private cards, review the approved suggestion, and revoke duplicate grants together. Ambiguous or negated preferences can now produce no proposal.
- Restore confirmed SDK feedback only while its sources remain valid. Serialize event ordering across SQLite writers and batch governed reads. [Local benchmark](graduation/results/desk_scale/BENCHMARK.md).
- Run `python -B -S -m graduation.qa --verify` for offline checks or follow the [full acceptance guide](CONTRIBUTING.md).

The versioned entries below describe earlier gateway and research work, not the Python wheel version.

## [2.1.0] - 2026-12-12

### Added
- **4 Cognitive Memory Paradigms (`cognitive_paradigm.go`)**:
  - Predictive Coding Surprise-Gated Write (**93.8%** redundant write suppression, **100%** turning-point retention).
  - Cross-Domain Meta-Schema Abstraction & Zero-Shot Transfer (**100%** transfer on unseen domains).
  - Implicit Feedback Reconsolidation (`SynapticWeight` updates + automatic Context Splitting).
  - Executable Cognitive Constraint Solver (`HARD_VETO` / `SOFT_PREF` multi-entity conflict resolution).
- **Memory Health Linter & Regression Assertions (`memory_linter.go`)**: 5-rule linter (0–100 health score + 1-click Auto-Fix) and WAL-persisted `MustContain`/`MustNotContain` memory unit tests.
- **Unified Single-Writer Go Stdio MCP Server (`cognivm mcp`)**: Probes live `127.0.0.1:8080` daemon to eliminate multi-process WAL races, removing any Python runtime requirement for Cursor/Claude/Windsurf MCP.
- **Custom Business Confidential Watchlist**: Mask unformatted codenames, clients, and M&A targets as `<CONFIDENTIAL_N>` with lossless local restoration and WAL persistence.
- **Security & 24/7 Hardening**: Localhost CSRF & DNS-Rebinding middleware, proxy code/stacktrace noise gate, bounded `PIIVault` eviction (`<= 1,024`), atomic `CompactWAL()` (`POST /v1/wal/compact`), and zero-telemetry local diagnostics (`GET /v1/diagnostics/report`).
- **Sensory Clearfolio Web OS Upgrades**: Interactive Pan/Zoom/Drag SVG graph with 2-hop hover highlight, 5-axis Cognitive Radar, Surprise Energy Gauge, Visual Conflict Bridge, Live 5-Node Firewall Pipeline, Optional Web Audio SFX, Warm Paper / Warm Espresso dark theme, Simple/Pro UI mode, and 1-click Guided Auto-Tour.
- **Reproducible Ablation Benchmark**: `go run ./cmd/ablation` (45/45 Go tests passing).

## [2.0.0] - 2026-12-11

### Added
- **Bucketed / Range-Preserving Semantic Pseudonymization** (`<BP_STAGE2_HIGH_1>`, `<INCOME_20K_35K_1>`, `<GLUCOSE_HIGH_1>`, `<BIRTH_LATE_90S_1>`).
- **Active Forensics & Tool Isolation**: Canary Honey-Tokens (`--canary`), Scoped Capability Sandboxes (`X-CogniVM-Cap`) + 1-time Ephemeral Task Leases, Mistake Immunity auto-capture, and Memory Blame (`git blame` attribution).
- **Sovereign Sync & Ecosystem Import**: Bidirectional Markdown/Git Vault (`~/.cognivm/vault`), PBKDF2-HMAC-SHA256 + AES-256-GCM E2EE sync (`cognivm sync push/pull`), ChatGPT/Claude `conversations.json` / `.cursorrules` / `CLAUDE.md` import & export, and zero-dep BM25 + loopback-only Ollama RRF hybrid search & 2-hop graph recall.
- **Full-State WAL Durability**: Persists immunity rules, capabilities, canaries, edits, and deletions across restarts.

## [1.5.0] - 2026-12-10

### Added
- Zero-Go single-binary distribution (`install.sh`, `install.ps1`, 5-platform static binaries with SHA-256 checksums).
- Full multi-protocol parity: OpenAI `/v1/chat/completions`, Codex `/v1/responses`, Anthropic `/v1/messages`, `/v1/models`, transparent gzip decompression, and JSON-safe cross-chunk SSE detokenization.
- Zero-Trust verification mode (`--offline-audit` 0 outbound bytes, `--show-diff` redacted terminal diffs).

## [1.0.0] - 2026-12-09

### Added
- Initial CMOS v3.0 + SPCS v1.0 architecture: 256-shard Go gateway, Lock-Free RCU pre-rendered recall (`~59 ns/op`), Aho-Corasick impact routing, AES-256-GCM crypto-shredding, and Clearfolio Web Inspector.
