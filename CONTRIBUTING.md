# Contributing to CogniVM

Thank you for your interest in contributing to **CogniVM**! Whether you found a secret-masking edge case, a protocol quirk in Cursor/Codex/Claude Code, or a new cognitive memory idea, PRs and issues are very welcome.

## Design Principles (Please Respect)

1. **Zero External Go Dependencies**: `gateway/go.mod` must remain pure Go standard library so any developer can audit the entire binary in minutes.
2. **Never Leak Raw Secrets in Tests or Logs**: Use clearly synthetic dummy values in tests (and split any webhook URL literals that trigger GitHub Push Protection).
3. **Falsifiable Regression Tests**: Every bug fix or new masking/memory rule should include a deterministic unit test.

## Running All Tests & Benchmarks Locally

```bash
# 1. Full Go unit & multi-protocol integration suite (45+ tests)
cd gateway
go test -v ./...

# 2. Unseen 30-case developer dirty-data secret & stack-update eval
go run ./cmd/deveval

# 3. Reproducible v2.1.0 cognitive memory ablation benchmark
go run ./cmd/ablation

# 4. Optional: Python SDK & comparative benchmarks
cd ..
pytest
```

## High-Value Areas for Contribution

- **New Secret / PII Patterns & Dev-Safe Allowlist Cases**: Report any false positive (harmless code masked) or false negative (secret leaked) with a sanitized snippet.
- **IDE / Client Protocol Quirks**: Edge cases in streaming SSE, tool calls, or multimodal payloads from Cursor, Codex CLI, Claude Code, Windsurf, or Cherry Studio.
- **Local Small-Model (Ollama) Semantic Plugins**: Better offline dreaming prompts and local embedding evaluations.
