# AgentDock

A self-hosted, local-first mobile command center for developers running local AI coding agents (GitHub Copilot in VS Code, Claude Code, and LearnHarness / Google AI Studio).

## Privacy & Architecture

- **Zero third-party cloud:** No hosted relay servers, accounts, analytics, crash reporting, or ads.
- **Local-only transport:** All traffic stays between your phone and your laptop over local Wi-Fi or your private Tailscale network, authenticated with a paired bearer token.
- **Fail-safe defaults:** Unanswered or timed-out approvals never silently auto-approve destructive commands.

## Monorepo Layout

- `mobile_app/` — Flutter Android app (API 26+, Android-only for v1)
- `bridge_server/` — Python (FastAPI) local companion bridge server
- `hooks/` — Unified hook adapters and config templates

## License

MIT — see [LICENSE](LICENSE).