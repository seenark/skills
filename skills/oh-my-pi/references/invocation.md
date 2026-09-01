# Invocation and CLI quick reference

Research snapshot: 2026-09-01. Always prefer the installed version's `omp --help` and `omp <command> --help` when this file disagrees with runtime behavior.

## Identify the correct project

This skill targets:

- Website: https://omp.sh/
- Upstream: https://github.com/can1357/oh-my-pi
- Executable: `omp`
- Bun package: `@oh-my-pi/pi-coding-agent`

There are unrelated repositories named `oh-my-pi`; do not substitute them.

## Installation

Do not install automatically unless authorized. Current official installation options include:

```bash
# macOS / Linux installer
curl -fsSL https://omp.sh/install | sh

# Homebrew
brew install can1357/tap/omp

# Bun (official README recommends this package route)
bun install -g @oh-my-pi/pi-coding-agent

# Nix
nix run github:can1357/oh-my-pi
# or install to profile
nix profile install github:can1357/oh-my-pi

# mise
mise use -g github:can1357/oh-my-pi
```

Windows PowerShell currently uses:

```powershell
irm https://omp.sh/install.ps1 | iex
```

The current SDK/CLI package requires Bun 1.3.14+ when using the Bun package/SDK path. Confirm current requirements upstream.

## Four primary entry surfaces

### Interactive TUI

```bash
omp
omp "Investigate why tests are flaky"
```

### One-shot/headless

This is the usual interface for another coding agent:

```bash
omp -p "Summarize the repository"
```

Non-TTY stdin is automatically treated as the prompt:

```bash
printf '%s\n' "Review this architecture" | omp -p
```

Attach files/images with `@` in normal launch/print mode:

```bash
omp -p @spec.md "Check the implementation against this spec"
```

### RPC

```bash
omp --mode rpc --no-session
```

Use for a long-lived external process controller and event stream. See `integration.md`.

### ACP

```bash
omp acp
# equivalent transport mode:
omp --mode acp
```

Use when an ACP-speaking editor/client should drive OMP.

## Workspace and session flags

Useful current flags:

```text
--cwd <dir>              explicit working directory
--add-dir <dir>          additional workspace directory, repeatable
--profile <name>         isolated OMP profile
--config <file>          extra config overlay, repeatable
--session-dir <dir>      explicit session store
--no-session             ephemeral; don't save session
--continue, -c           continue previous session
--resume [id], -r        resume by ID prefix/path; picker if interactive without ID
--fork <session>         fork a saved session
--from-claude            import Claude Code session
--from-codex             import Codex session
```

For automation, prefer `--no-session` for disposable work. If continuity is essential, use an explicit session identifier rather than relying on “previous session” semantics whenever determinism matters.

## Model and reasoning flags

```text
--model <id-or-role>     direct model or configured role, e.g. @slow
--smol <id>              configure fast/smol model for this run
--slow <id>              configure slow model
--plan <id>              configure PLAN MODEL — not Plan mode
--thinking <level>       off|minimal|low|medium|high|xhigh|max|auto
```

Configured roles may be addressed with role names such as `@slow`. Inspect current configured models with OMP's model UI/commands rather than assuming a particular provider/model is installed.

Do not default to `--external-thinking`; upstream explicitly warns that some providers have flagged that request shape as abuse.

## Plan and prewalk launch flags

```text
--prewalk
--no-prewalk
--prewalk-into <id>
--plan-yolo
--plan-yolo-into <id>
```

`--plan-yolo` starts in read-only Plan mode, auto-approves the proposed plan, then switches to an execution model. It is intentionally autonomous; isolate the workspace and constrain the task.

`--prewalk` is different: planning/reasoning can happen with the initial model, then OMP hands implementation to the configured target at the first edit/write after the plan todo exists.

## Tools, approvals, and runtime

```text
--tools <a,b,c>          explicit tool allow-list
--no-tools               disable built-in tools
--no-lsp                 disable LSP integration
--no-pty                 disable PTY bash
--approval-mode <mode>   always-ask | write | yolo
--auto-approve, --yolo   auto-approve all tool tiers
--advisor                enable advisor/watchdog
--max-time <duration>    e.g. 600, 10m, 1h
```

### Approval semantics

OMP currently has three approval modes:

- `always-ask`: read-tier tools can proceed automatically; write/exec tier calls prompt unless another explicit policy changes that.
- `write`: read + workspace-write can proceed; exec generally requires approval.
- `yolo`: all tiers can be approved automatically unless a tool/policy has an explicit restriction.

Current upstream settings document `yolo` as the default approval mode. Therefore a parent coding agent should **not rely on the user's default** for read-only delegation; pass an explicit tool allow-list.

Per-tool policies (`allow`, `prompt`, `deny`) can further constrain behavior, including commands that remain denied even in yolo mode.

## Safe headless recipes

> **Strict read-only note:** the default recipes intentionally omit `lsp`. OMP's LSP tool includes semantic read operations but also code-action/refactor operations, so the tool as a whole is not a hard read-only capability. Add `lsp` only when needed and when the approval/host path can safely reject mutating LSP calls.

### Read-only repository reconnaissance

```bash
omp -p \
  --no-session \
  --cwd "$PWD" \
  --tools read,grep,glob \
  --approval-mode always-ask \
  --max-time 10m \
  "Map the authentication flow. Do not modify anything. Return key files and evidence."
```

### Independent code review

```bash
omp -p \
  --no-session \
  --cwd "$PWD" \
  --tools read,grep,glob \
  --approval-mode always-ask \
  --max-time 15m \
  "Review the current working tree for correctness, regressions, and missing tests. Read-only. Prioritize findings by severity."
```

If OMP must inspect a diff through shell commands such as `git diff`, the read-only tool list above intentionally blocks `bash`. Prefer asking the parent agent to provide the diff as an attachment/stdin, or explicitly allow a tightly governed shell policy in the user's OMP config. Avoid casually enabling unrestricted `bash` on a supposedly read-only run.

### Structured JSON event stream

```bash
omp -p \
  --no-session \
  --mode json \
  --tools read,grep,glob \
  --approval-mode always-ask \
  --max-time 10m \
  "List risky TODOs in src/ with file paths."
```

`--mode json` is an event stream, not necessarily one single JSON object. Consumers should parse according to the installed version's output contract.

### Autonomous implementation in an isolated workspace

Only after explicit write authorization and preferably in a dedicated Git worktree:

```bash
omp -p \
  --cwd "$WORKTREE" \
  --approval-mode yolo \
  --max-time 30m \
  "Implement <goal>. Scope: <paths>. Acceptance: <tests>. Do not commit or push. Report changed files and test results."
```

The caller must inspect the resulting diff and rerun appropriate verification.

## Output modes

Current launch modes:

- `text` — default; TUI interactively, plain text under `-p`.
- `json` — structured event stream for machine consumption.
- `rpc` — OMP RPC over stdio.
- `rpc-ui` — RPC plus extension UI requests/responses.
- `acp` — Agent Client Protocol server over stdio.

## Extensions, skills, rules

Useful current launch controls:

```text
--extension <path> / -e <path>
--hook <path>
--trusted-extension <abs-path>
--plugin-dir <dir>
--no-extensions
--skills <globs>
--no-skills
--no-rules
--system-prompt <text|file>
--append-system-prompt <text|file>
```

Do not disable rules/skills/extensions casually; they may contain project-critical instructions. If a run needs isolation, state why and make that isolation explicit.

## Useful subcommands

OMP currently exposes many top-level subcommands. Frequently useful ones for an integrator include:

```text
acp              ACP server
agents           manage/discover task agents
commit           commit/changelog workflow
config           inspect/change configuration
completions      shell completions
git              OMP git UI
models           model information
read             exercise/read a path, URL, or internal URI
search / q       search helpers
setup            setup/onboarding
stats / usage    usage information
update           update OMP
worktree / wt    worktree-related operations
```

Because subcommand options change, use `omp <subcommand> --help` rather than encoding undocumented syntax in automation.
