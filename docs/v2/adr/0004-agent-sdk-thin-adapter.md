# ADR 0004: the Claude Agent SDK is a thin optional adapter over a deterministic core

Status: accepted (2026-12-27)

## Decision
The Advisor's authority (state machine, frozen plan, policy gate, budget) lives in
plain Python. The SDK adapter only exposes the eight tools through an in-process MCP
server and lets the model choose calls. It is pinned to `claude-agent-sdk==0.2.193`
in an optional `agent` dependency group, inside the repo's `exclude-newer` guard, with
built-in tools disabled (`tools=[]`), an allowlist of `mcp__polaris__*`,
`permission_mode="dontAsk"`, a deny-by-default `can_use_tool`, `setting_sources=[]`,
`strict_mcp_config=True`, `max_turns` and `max_budget_usd`.

## Consequences
- The same tool dispatcher is exercised offline by the scripted driver and live by the
  SDK, so offline tests cover the code that enforces safety.
- A model cannot edit files, run shell commands, raise the budget or change frozen
  criteria, because no tool offers those actions.
