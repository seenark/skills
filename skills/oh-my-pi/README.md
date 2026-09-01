# oh-my-pi Agent Skill

Portable, unofficial Agent Skill for teaching another coding agent how to discover, invoke, supervise, and integrate with **Oh My Pi (OMP)** from `can1357/oh-my-pi`.

Research snapshot: **2026-09-01**. The skill deliberately tells agents to confirm `omp --help` at runtime because OMP changes rapidly.

## Install

For cross-client sharing, copy this entire `oh-my-pi/` directory to:

```text
<project>/.agents/skills/oh-my-pi/
# or
~/.agents/skills/oh-my-pi/
```

For OMP-native discovery, common locations are:

```text
<project>/.omp/skills/oh-my-pi/
~/.omp/agent/skills/oh-my-pi/
```

Clients differ in which skill directories they scan. Keep the whole directory together so `references/` and `scripts/` remain reachable.

## What this skill is for

It teaches a caller to:

- decide when OMP delegation is useful;
- call `omp -p` safely for headless work;
- use JSON, RPC, ACP, or the Bun/TypeScript SDK for deeper integration;
- distinguish Plan mode from the `--plan` model flag;
- use prewalk, advisor, task agents, `orchestrate`, `workflowz`, and interactive vibe mode appropriately;
- understand OMP config/model/provider/skill/MCP/context/memory discovery;
- protect dirty worktrees and avoid accidental autonomous writes;
- verify OMP’s output instead of blindly trusting another agent.

## Helper

`scripts/omp-delegate.sh` defaults to read-only delegation. Autonomous write mode is deliberately gated behind an environment variable and a clean Git working tree.

This repository is **not affiliated with or endorsed by the OMP maintainers**.
