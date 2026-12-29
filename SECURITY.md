# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `2.6.x` | ✅ Yes |
| `< 2.6` | ❌ Please upgrade to latest |

## Security Architecture

- Local web server binds strictly to `127.0.0.1` with per-launch CSPRNG session token authentication.
- Automatic secret redaction strips OAuth tokens (`ya29.*`, `1//*`), bearer tokens, and API keys from logs and exports.
- Optional LAN mobile companion uses `scrypt` password hashing, `HttpOnly`/`SameSite=Strict` cookies, and per-IP rate limiting.
- Zero `shell=True` calls across all process orchestration.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities. Instead, use GitHub's private Security Advisories tab (`Security -> Advisories -> Report a vulnerability`) or contact the maintainer privately with steps to reproduce. We aim to respond within 48 hours.
