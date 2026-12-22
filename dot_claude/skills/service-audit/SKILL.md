---
name: service-audit
description: Full audit of one self-hosted or deployed service. Use on "service audit <name>", "deep audit", "audit all things <name>", "no stone unturned", or a list of areas to check (docker, mounts, config, network, security) for one service.
---

Audit one service. Read the repo's own notes and `docs/context/` first.

Cover every area. Mark each `ok`, `fix`, or `not checked` with the reason:

1. Container: image and version, restart policy, user, capabilities, resource limits, healthcheck.
2. Mounts: paths, read-only where possible, permissions, what is lost if the container is removed.
3. Config: drift between repo and running service, defaults left on, unused settings.
4. Network: exposed ports, reverse proxy, DNS, egress.
5. Auth: SSO, local accounts, API keys. Name where a secret lives; never print it.
6. TLS: versions, certificate expiry, post-quantum key exchange support.
7. Backups: what is backed up, last success, whether a restore was ever tested.
8. Logs and alerts: errors in the last 7 days, whether anyone is told when it breaks.
9. Updates: current version vs latest, published advisories (search online, cite the source).
10. Performance: CPU, memory, disk, slow requests.

Evidence comes from the running service, not from memory or the repo alone.

Fix the reversible, testable items in one change. List the rest as yes/no questions, biggest risk first.
