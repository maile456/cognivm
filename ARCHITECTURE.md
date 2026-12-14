# CogniVM Architecture Deep-Dive (CMOS v3.0)

> **Historical SDK design.** For the current memory desk, see the [launch guide](README.md) and [implementation, storage and recovery contracts](graduation/ENGINEERING.md). The design goals below are not guarantees for the installed desk.

## 1. The Five Fundamental Pain Points of Existing LLM Memory

1. **Frozen Weights vs. External Patching**: Non-parametric memory (RAG) mimics reading a diary without internalizing habits, while naive online fine-tuning hits catastrophic forgetting and unlearning dead-ends.
2. **Retrieval Gap (`Semantic Similarity != Cognitive Relevance`)**: Vector similarity cannot bridge zero-lexical-overlap constraints (e.g., *"Japan itinerary"* ↔ *"bad knees"*).
3. **Entropy Bloat (Context Rot)**: Append-only memory banks degrade over months due to temporal conflicts and lack of active eviction.
4. **Lossy Compression vs. Raw Log Bloat**: Summarizing drops nuanced conditional exceptions and exact identifiers (IPs, dates, amounts); keeping everything raw blows up attention and cost.
5. **Security & Portability Blindspots**: Indirect prompt injections from web pages silently poison long-term profiles, and parametric adapters become worthless when upgrading the base LLM.

## 2. Why We Rejected Pure Neural-Weight Memory (First-Principles Pruning)

Before converging on **CMOS v3.0**, we red-teamed neural-weight memory paradigms (Hypernetwork LoRA compilation, NTK tangent-space algebraic unlearning, FP4 Rank-1 adapters) and rejected them for production personal memory due to four hard mathematical limits:
- **Small-Perturbation Paradox**: Linearized tangent-space subtraction (`W - ΔW`) only holds for tiny perturbations, which cannot override strong base-model priors.
- **FP4/Rank-1 Capacity Collapse**: 4-bit weights cannot undergo repeated incremental arithmetic without severe quantization drift, and Rank-1 projections cannot express conditional branching rules.
- **Base-Model Lock-In**: Weight adapters are geometrically coupled to a specific base checkpoint and require retraining a compiler on every model generation.
- **Opaque Auditing**: Subconscious weight poisoning cannot be inspected or deterministically scrubbed.

## 3. The CMOS v3.0 Solution: Cognitive Virtual Memory

CogniVM separates **mutable personal memory** (kept 100% model-agnostic and human-auditable) from **execution acceleration** (Prefix KV-Cache paging):

- **L1 Core Resident Profile (`<= 2,000` tokens)**: Always pinned in KV-Cache; guarantees zero-miss recall of cross-domain hard constraints with LRU + priority eviction.
- **L2 Paged Constraint Blocks**: Partitioned by `(entity_id, impact_tag)`. Loaded on demand like OS page faults, preserving complete long-tail conditional logic.
- **Exact Symbolic Store**: Lossless deterministic index for high-entropy identifiers (IPs, dates, license plates, amounts).
- **L3 Immutable Cold Ledger**: SQLite append-only log with per-event SHA-256 CTR encryption and HMAC integrity verification. Deleting an event's key in `KeyVault` performs irreversible **Crypto-Shredding**.
- **Soft-Taint Workspace Scratchpad**: External untrusted inputs cannot write to L1/L2 until implicitly or explicitly endorsed by the user.
- **Grounded Delayed-Feedback Consolidation**: Hypotheses remain `TENTATIVE` until validated by external user feedback (`CONFIRMED`), preventing confirmation-bias model collapse.
- **Zero-Ripple Unlearning**: Scans compact readable pages for direct and indirect ripple candidates, presents an auditable checklist, shreds Cold Ledger keys, prunes pages, and atomically rebuilds dirty KV prefixes.

---

## 4. CogniVM v2.1.0 Evolution: Unified Single-Binary Cognitive Memory OS

CogniVM v2.1.0 elevates CMOS v3.0 from a passive "filing cabinet" into a **Unified Single-Binary Cognitive Memory OS** (`gateway/` — pure Go 1.25 stdlib, 0 external packages), consolidating the Multi-Protocol Proxy, Single-Writer Stdio MCP Server (`cognivm mcp`), and Clearfolio Web OS (`http://localhost:8080`) into one 11 MB executable.

### 4.1 Three-Plane Architecture
1. **Non-Bypassable Data Plane (`proxy.go`, `pii_vault.go`, `bucket_mask.go`)**:
   - Native OpenAI `/v1/chat/completions`, Codex `/v1/responses`, Anthropic `/v1/messages`, and `/v1/models` with transparent gzip decompression and JSON-safe cross-chunk SSE detokenization.
   - **Bucketed / Range-Preserving Semantic Pseudonymization**: maps sensitive clinical/financial measurements to semantic risk/range buckets (`168/105` → `<BP_STAGE2_HIGH_1>`, `28500` → `<INCOME_20K_35K_1>`) while restoring exact values locally.
   - **Custom Business Confidential Watchlist**: masks unformatted codenames/clients as `<CONFIDENTIAL_N>`.
   - **Canary Honey-Tokens (`--canary`)**: swaps real API keys with realistic fingerprinted decoys (`sk-cvm-canary-...`) to forensically prove untrusted relay leaks while preserving 100% lossless local detokenization.
   - **Security Hardening**: Localhost CSRF & DNS-Rebinding guard (loopback-only `Host`/`Origin`), SSRF metadata blocking, proxy code/stacktrace noise gate, bounded `PIIVault` eviction (`<= 1,024` entries), and `--offline-audit` (0 outbound bytes).
2. **4 Cognitive Memory Paradigms (`cognitive_paradigm.go`, `immunity_blame.go`, `hybrid_vector_2hop.go`)**:
   - **Predictive Coding Surprise Gate**: computes Laplace-smoothed self-information surprise $S(x) = 0.55 \cdot \text{Novelty}(x) + 0.45 \cdot \bar{I}_{\text{norm}}(x)$ against the tenant's `PriorModel`, suppressing redundant routine writes ($S < 0.34$) while encoding novel turning points.
   - **Cross-Domain Meta-Schema Abstraction**: induces orthogonal meta-cognitive traits via Bayesian evidence aggregation across distinct domains ($\text{Conf} = 1 - \frac{1}{1 + 0.65 E + 0.85 D}$) and performs **zero-shot transfer** on unseen domains.
   - **Implicit Reconsolidation & Context Splitting**: updates `SynapticWeight` from implicit user adoption/friction and splits rigid rules into probabilistic context boundaries (e.g., `default: 0.95 | 商务应酬: 0.35`).
   - **Executable Cognitive Constraint Solver**: compiles L1/L2 memories into `HARD_VETO` and weighted `SOFT_PREF` nodes, resolves multi-entity conflicts in the local kernel, and outputs a structured `DecisionContract`.
   - **Mistake Immunity & Memory Blame**: auto-captures user corrections into negative guardrails and attributes replies back to responsible memory entries.
3. **Human Sovereignty & QA Plane (`memory_linter.go`, `capability_canary.go`, `vault_sync.go`, `e2ee_sync.go`, `mcp.go`)**:
   - **Memory Health Linter & Regression Assertions**: 5-rule linter (0–100 health score + 1-click Auto-Fix) and WAL-persisted `MustContain`/`MustNotContain` memory unit tests.
   - **Scoped Capability Sandboxes (`X-CogniVM-Cap`)**: per-tool domain/privacy projection + 1-time Ephemeral Task Leases.
   - **Single-Writer Go MCP (`cognivm mcp`)**: probes `127.0.0.1:8080/healthz` and proxies to the live daemon (eliminating multi-process WAL races), falling back to local WAL only when standalone.
   - **Sovereign Storage & Sync**: full-state append-only WAL + atomic `CompactWAL()`, bidirectional Markdown/Git Vault (`~/.cognivm/vault`), and PBKDF2-HMAC-SHA256 (100k rounds) + AES-256-GCM E2EE zero-knowledge cross-device sync (`cognivm sync push/pull`).
