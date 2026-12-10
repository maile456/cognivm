# CogniVM Architecture Deep-Dive (CMOS v3.0)

This document explains the architectural principles, rejected dead-ends, and formal invariants behind **CogniVM**.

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
