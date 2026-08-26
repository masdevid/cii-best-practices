# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| latest on `main` | ✅ |
| older tags | ❌ (upgrade) |

## Reporting a vulnerability

Please use **GitHub's private vulnerability reporting** (Security → Report a vulnerability) rather than a public issue.

This is a local developer tool, but take these classes of issue seriously:

- Anything that could make the tool submit untruthful badge answers without review (e.g., bypassing the justification gating or TODO-placeholder filtering in `.bestpractices.json` output).
- Injection via fetched content (criteria YAML, project JSON) into generated URLs or files.
- TLS verification bypasses beyond the documented CA-bundle fallbacks.
- Credential or token leakage.

## Scope notes

- The tool performs **read-only** GET requests against `https://www.bestpractices.dev` and `raw.githubusercontent.com`. It never writes server-side; all writes go through a human clicking Save in a browser.
- Generated edit URLs are opened in *your* browser under *your* session. Review them like you would any URL that carries data.
