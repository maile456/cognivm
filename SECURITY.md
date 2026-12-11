# Security Policy & Threat Model

CogniVM is a **local-first privacy firewall and cognitive memory proxy** that handles developer secrets, API keys, and personal memory on your machine. Security and auditability are first-class design constraints.

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `v2.1.x` | ✅ Active |
| `v2.0.x` | ⚠️ Upgrade to `v2.1.0` (includes Localhost CSRF/DNS-Rebinding guard & Single-Writer MCP) |
| `< v2.0.0` | ❌ Unsupported |

## Zero-Trust Verification Guarantees

1. **Zero Third-Party Go Dependencies**: `gateway/go.mod` uses only the Go standard library. You can audit every outbound HTTP call in 30 seconds:
   ```bash
   grep -rn "http.NewRequest" gateway/
   ```
2. **Zero Telemetry / Zero Hidden Outbound**: CogniVM sends **0 bytes** to any host other than the `--cloud` or `--local` LLM endpoint you explicitly configure.
3. **Offline Audit Mode (`--offline-audit`)**: Hard-locks the network layer to **0 outbound bytes** while printing exact sanitized JSON payloads and redacted masking diffs (`<SECRET_1> <- sk-p...cde`).
4. **Localhost Browser Attack Protection**: The HTTP server enforces strict loopback-only `Host` and `Origin` checks to defend against DNS Rebinding and malicious cross-origin browser requests.
5. **Fail-Closed S4 Privacy**: S4 critical semantic privacy inputs are never written to L1/L2, WAL, Markdown Vault, or E2EE exports.

## Honest Security Boundaries

- **Unformatted Business Secrets**: Deterministic syntax rules catch `.env`, Bearer tokens, DB URIs, PEM keys, webhooks, and bucketed clinical/financial figures. For unformatted project codenames or client names, add them to the **Confidential Watchlist** (`<CONFIDENTIAL_N>`), or enable `--local http://127.0.0.1:11434/v1` to keep entire sensitive turns on-device.
- **No-Local-LLM Euphemisms**: Without a local small LLM attached (`--local`), deterministic rules cannot infer zero-keyword literary metaphors.

## Reporting a Vulnerability

If you discover a secret-masking bypass, SSE detokenization bug, CSRF/SSRF issue, or cryptographic flaw:
1. **Do not** post live secrets or exploitable payloads in public issues.
2. Open a [GitHub Security Advisory](https://github.com/maile456/cognivm/security/advisories/new) or contact the repository maintainer directly with a minimal, sanitized reproduction case.
3. We aim to acknowledge reports within 48 hours and ship a verified fix with a regression test.
