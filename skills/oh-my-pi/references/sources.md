# Research sources

Research date: **2026-09-01**.

This is an unofficial skill. The sources below are upstream/current references used to synthesize it. OMP changes frequently, so runtime `omp --help` and the current upstream repository remain authoritative.

## Primary OMP sources

- Official site: https://omp.sh/
- Official repository: https://github.com/can1357/oh-my-pi
- README: https://github.com/can1357/oh-my-pi/blob/main/README.md
- CLI reference: https://github.com/can1357/oh-my-pi/blob/main/docs/cli-reference.md
- Skills: https://github.com/can1357/oh-my-pi/blob/main/docs/skills.md
- Config discovery/usage: https://github.com/can1357/oh-my-pi/blob/main/docs/config-usage.md
- Settings: https://github.com/can1357/oh-my-pi/blob/main/docs/settings.md
- Providers: https://github.com/can1357/oh-my-pi/blob/main/docs/providers.md
- Models: https://github.com/can1357/oh-my-pi/blob/main/docs/models.md
- Context files: https://github.com/can1357/oh-my-pi/blob/main/docs/context-files.md
- MCP configuration: https://github.com/can1357/oh-my-pi/blob/main/docs/mcp.md
- Memory: https://github.com/can1357/oh-my-pi/blob/main/docs/memory.md
- Extensions: https://github.com/can1357/oh-my-pi/blob/main/docs/extensions.md
- Hooks: https://github.com/can1357/oh-my-pi/blob/main/docs/hooks.md
- Approval mode: https://github.com/can1357/oh-my-pi/blob/main/docs/approval-mode.md
- Prewalk: https://github.com/can1357/oh-my-pi/blob/main/docs/prewalk.md
- Magic keywords: https://github.com/can1357/oh-my-pi/blob/main/docs/magic-keywords.md
- Task agents: https://github.com/can1357/oh-my-pi/blob/main/docs/task-agents.md
- Advisor/watchdog: https://github.com/can1357/oh-my-pi/blob/main/docs/advisor.md
- Vibe mode: https://github.com/can1357/oh-my-pi/blob/main/docs/vibe-mode.md
- Collab: https://github.com/can1357/oh-my-pi/blob/main/docs/collab.md
- RPC: https://github.com/can1357/oh-my-pi/blob/main/docs/rpc.md
- SDK: https://github.com/can1357/oh-my-pi/blob/main/docs/sdk.md

Some filenames may move as upstream evolves. Browse `docs/` or use runtime/internal OMP docs when a link moves.

## Plan-mode implementation references

Used to verify current read-only plan semantics and approved-plan execution behavior:

- https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/tools/plan-mode-guard.ts
- https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/prompts/system/plan-mode-subagent.md
- https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/prompts/system/plan-mode-approved.md

## Agent Skills standard

Used to make this package portable across skill-aware coding agents:

- Specification: https://agentskills.io/specification
- Adding skills support / cross-client paths: https://agentskills.io/client-implementation/adding-skills-support

The Agent Skills specification defines the `SKILL.md` folder format but does not require one installation path. `.agents/skills/` is a cross-client interoperability convention used by multiple implementations.

## Provenance note

No upstream documentation is copied wholesale into this skill. The files summarize and operationalize OMP behavior for agent-to-agent delegation. If a statement becomes stale, update the skill from current upstream/runtime help rather than preserving historical behavior.
