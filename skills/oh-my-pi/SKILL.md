---
name: oh-my-pi
description: Delegate coding, codebase research, planning, debugging, testing, review, migration, and multi-agent work to Oh My Pi (OMP), the `omp` coding-agent CLI. Use when the user mentions Oh My Pi/OMP, asks to invoke another coding agent or get an independent second opinion, wants OMP plan/prewalk/advisor/subagents, or needs OMP through headless text/JSON, RPC, ACP, or the SDK. Also use when deciding whether OMP is the right execution harness. Do not invoke OMP merely because it is available when the current agent can safely finish a trivial task itself.
license: MIT
compatibility: Requires the `omp` executable for CLI delegation. Shell access is needed for subprocess use; model-backed runs need a configured OMP provider or local model. RPC/ACP/SDK integration has additional runtime requirements described in references/integration.md.
metadata:
  version: "1.0.0"
  researched: "2026-09-01"
  upstream: "can1357/oh-my-pi"
  status: "unofficial"
---

# Oh My Pi (OMP)

Use this skill to **delegate to, operate, or integrate with the official `can1357/oh-my-pi` project** (`omp`). Do not confuse it with unrelated repositories that also use the name “oh-my-pi”. This is an unofficial interoperability skill, not part of OMP itself.

## Core rule

Treat the installed CLI as the final authority because OMP evolves quickly. Before relying on a version-sensitive command or flag, run:

```bash
omp --version
omp --help
# and, when relevant:
omp <subcommand> --help
```

Never invent an OMP flag from its name. In particular, `--plan <id>` configures the **plan model**; it does not itself enter interactive Plan mode. Interactive Plan mode is `/plan`; autonomous headless plan→execute is `--plan-yolo`.

## When to invoke OMP

Invoke OMP when at least one is true:

- The user explicitly asks for OMP / Oh My Pi.
- A second independent coding-agent opinion would materially reduce risk.
- You need OMP-specific capabilities such as LSP/DAP-backed investigation, advisor review, subagents, plan/prewalk, OMP skills/MCP/context, browser/computer use, or OMP session tooling.
- A large task benefits from delegated reconnaissance, review, migration analysis, or parallel work.
- Another program needs to drive OMP via `-p`, JSON events, RPC, ACP, or its Bun/TypeScript SDK.

Do **not** delegate a trivial task just to add another agent hop. Do not install OMP unless the user asked for installation or installation is clearly required and authorized.

## Preflight before every delegated run

1. Verify OMP exists: `command -v omp && omp --version`.
2. Confirm the intended working directory; pass `--cwd` rather than relying on an ambiguous shell location.
3. If inside Git, inspect `git status --short`. Preserve all pre-existing user changes.
4. Decide whether the run must be read-only or may write.
5. Bound unattended runs with `--max-time`.
6. Give OMP a self-contained brief: objective, relevant paths/context, constraints, acceptance criteria, verification commands, and whether commit/push is forbidden.

If OMP is unavailable, report that fact and consult `references/invocation.md` for official installation choices. Do not silently install it.

## Safe default: read-only delegation

For reconnaissance, architecture questions, code review, or a second opinion, explicitly narrow tools even if the user’s OMP config is permissive:

```bash
omp -p \
  --no-session \
  --cwd "$PWD" \
  --tools read,grep,glob \
  --approval-mode always-ask \
  --max-time 10m \
  "<self-contained task>"
```

Use `scripts/omp-delegate.sh inspect ...` or `review ...` for a guarded convenience wrapper.

The strict default intentionally omits `lsp`: OMP's LSP tool includes semantic read operations **and** refactor/code-action operations. Add `lsp` only when needed and when the approval/host path can safely reject mutating LSP actions.

## Writing / implementation delegation

OMP can have permissive approval defaults. Never assume a headless run is safe merely because it is non-interactive.

For implementation:

- Obtain or infer clear user authorization for file changes.
- Prefer an isolated branch/worktree for autonomous work.
- Refuse to overwrite unrelated dirty changes.
- State “do not commit or push” unless the user explicitly wants that.
- Verify the resulting diff and tests yourself after OMP exits.
- Only use `yolo`/auto-approval when unattended execution is actually intended and the workspace boundary is safe.

The bundled helper makes write mode opt-in via `OMP_DELEGATE_ALLOW_WRITE=1`; read `references/invocation.md` before using it.

## Choose the right OMP workflow

- **Fast answer / repository reconnaissance:** `omp -p` with read-only tools.
- **Machine-consumable events:** `omp -p --mode json`.
- **Careful reasoning:** use an appropriate role/model or include the exact standalone keyword `ultrathink` when suitable.
- **Parallel independent work:** include standalone `orchestrate` and allow OMP’s task/subagent tools.
- **Deterministic broad multi-agent coverage:** use standalone `workflowz` when its contract fits.
- **Interactive architecture first:** enter `/plan`, refine, then approve execution.
- **Headless plan→execute:** `--plan-yolo`, preferably in an isolated workspace.
- **Plan with cheaper implementation handoff:** `--prewalk` / `--prewalk-into`.
- **Extra reviewer/watchdog:** `--advisor`.
- **Persistent interactive worker-director model:** `/vibe` (TUI only).
- **Programmatic process integration:** `--mode rpc`.
- **Editor/client protocol integration:** `omp acp` / `--mode acp`.
- **In-process Bun/TypeScript integration:** `@oh-my-pi/pi-coding-agent` SDK.

Read `references/workflows.md` and `references/plan-prewalk-advisor.md` before combining advanced modes.

## Prompt contract for a delegated OMP run

A good delegated prompt contains, in this order:

1. **Goal** — one concrete outcome.
2. **Scope** — files/directories/systems OMP may inspect or modify.
3. **Context** — only information OMP cannot discover from the repo.
4. **Constraints** — compatibility, style, APIs, no-commit/no-push, read-only if applicable.
5. **Acceptance criteria** — observable success conditions.
6. **Verification** — exact tests/checks to run, or what evidence to return if read-only.
7. **Output request** — changed files, commands/tests run, failures, risks, unresolved questions.

Do not dump an entire long parent conversation into OMP. Give the minimum complete brief plus file paths.

## Validate OMP’s result

OMP is a collaborator, not an authority. After it returns:

- Read its claimed critical files.
- Inspect `git diff` / `git status` if any write was allowed.
- Run relevant formatting, typecheck, unit/integration tests, and `git diff --check` when appropriate.
- Reconcile claims against the code; do not repeat unverified agent assertions as facts.
- If OMP and the parent agent disagree, identify the specific evidence that decides the issue.

## Context and configuration awareness

OMP can discover its own project/user configuration, skills, rules/context files, MCP servers, model roles, providers, and memory. Do not duplicate or override those blindly. For configuration-aware work, read `references/configuration.md`.

For OMP’s own current harness semantics, it can inspect its internal `omp://` documentation. This is appropriate here because the task is explicitly about OMP; prefer runtime/local docs over stale assumptions.

## References to load on demand

- `references/invocation.md` — installation, CLI invocation, sessions, output modes, safe examples.
- `references/workflows.md` — decision table and end-to-end delegation patterns.
- `references/capabilities.md` — what OMP can do and which features matter to a caller.
- `references/plan-prewalk-advisor.md` — Plan mode, prewalk, advisor, magic keywords, vibe.
- `references/agents-and-multi-agent.md` — task agents, Agent Hub, orchestration, custom agents.
- `references/configuration.md` — config roots, profiles, providers/models, skills, MCP, context, memory.
- `references/integration.md` — `-p`, JSON, RPC, ACP, SDK integration guidance.
- `references/troubleshooting.md` — common mistakes, safety failures, version drift.
- `references/sources.md` — upstream sources and research provenance.
