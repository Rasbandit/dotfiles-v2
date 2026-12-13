# Rules for this machine only (chezmoi ships this file to open-claw alone)
- **Never run heavy work on this box**: full test suites, app/CI containers, docker compose, cargo/release builds, Qdrant. The shared VM has crashed from this. Targeted tests only; verify on CI.
- Machine limits: ONE heavy agent at a time, memory-capped (`systemd-run --user --scope -p MemoryMax=4G`), check `uptime` first.
