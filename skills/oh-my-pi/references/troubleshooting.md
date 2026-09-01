# Troubleshooting and common mistakes

## `omp` is not found

Check:

```bash
command -v omp
omp --version
```

If absent, do not silently install. If installation is authorized, use the official methods in `invocation.md` and verify the executable afterward.

## Wrong “oh-my-pi” project

Symptom: documentation talks about a different binary/package or a third-party orchestration add-on.

Fix: confirm upstream is `can1357/oh-my-pi`, site `omp.sh`, binary `omp`, package `@oh-my-pi/pi-coding-agent`.

## Agent used `--plan` expecting Plan mode

This is a frequent semantic mistake.

- `--plan <id>` = configure/select plan model.
- `/plan` = interactive Plan mode.
- `--plan-yolo` = headless plan→auto-approve→execute.

Never infer mode from the flag name alone.

## Headless run changed files unexpectedly

Cause: OMP can have permissive approval settings; current upstream default config documents `tools.approvalMode: yolo`.

Prevention for read-only delegation:

```bash
--tools read,grep,glob --approval-mode always-ask
```

Also inspect the Git working tree before and after every delegated run.

## Read-only review cannot inspect `git diff`

The safe tool list deliberately excludes `bash`, so OMP cannot run Git commands through shell.

Options:

1. Parent agent writes/captures the diff and passes it to OMP via stdin or attached file.
2. Let OMP read the known changed files directly.
3. Only if necessary, expose shell under an explicit OMP bash policy that allows safe Git-read commands and denies mutation.

Do not add unrestricted `bash` merely to run `git diff`.

## `orchestrate` did not spawn agents

Possible causes:

- keyword not exact lowercase standalone prose;
- task/subagent tool not enabled by the parent tool allow-list;
- current version/config differs;
- task was not suitable for parallel decomposition.

Run runtime help/docs and avoid combining `orchestrate` with a read-only tool list that excludes task tooling.

## `workflowz` or `ultrathink` did not activate

Current magic keywords are exact lowercase standalone prose and turn-local. Mentions inside code, paths, tags, or non-matching text should not be treated as reliable activation.

Use explicit CLI/config/model controls when you need deterministic persistent behavior.

## Prewalk did not switch models

Prewalk's handoff occurs around the first edit/write after the plan todo exists. If the run never reaches that boundary, no switch is expected.

Check:

- prewalk enabled for this run;
- target model/role resolves;
- a todo/plan was actually established;
- the task reached an edit/write call.

## Plan-yolo is too autonomous

That is its purpose. It removes the human plan approval boundary. If that is not desired, use interactive `/plan` or a read-only plan/reconnaissance run instead.

## Approval prompts hang in non-interactive automation

A print/headless process cannot necessarily satisfy an interactive approval flow the way a human TUI can.

Prefer one of:

- strict read-only `--tools` so no approval is needed;
- isolated authorized autonomous workspace with explicit yolo and tool policies;
- RPC/ACP integration where the host implements permission handling;
- interactive OMP when human approval is actually required.

Do not “fix” a hang by enabling yolo in an unsafe workspace.

## OMP output disagrees with parent agent

Do not pick by confidence or verbosity. Resolve using:

1. source code;
2. tests/reproduction;
3. language/tool diagnostics;
4. documented contract;
5. minimal experiment.

Record which evidence falsifies which claim.

## Session continuity is wrong

`--continue` can depend on prior-session semantics. For deterministic automation, prefer explicit session IDs/paths with `--resume` or use `--no-session` for one-shot work.

If imported Claude/Codex sessions contain stale context, restate the current task/constraints and treat imported history as background only.

## OMP loads surprising rules/extensions/skills

OMP discovers native and compatibility assets from project/user scopes. Inspect the active configuration/context rather than deleting files or disabling all discovery immediately.

Check:

```bash
omp config path
omp --help
```

In TUI, inspect extension/status/context surfaces available in the installed release. If isolation is required, use a dedicated profile/config and explicit launch flags.

## MCP caused unexpected side effects

MCP servers may expose write/external actions. A strict built-in `--tools` allow-list is the simplest way to keep a reconnaissance run from reaching unknown discovered MCP tools.

For integration tests, use a disposable profile/project and non-production credentials.

## OMP internal `omp://` documentation link fails

OMP versions can have bugs or path-layout changes in internal documentation links. Try an explicit internal doc target, `omp read` for the known URI/path if supported, or consult the current upstream docs. Do not infer semantics from a broken cross-link.

## CLI flag/subcommand no longer exists

OMP changes quickly. The repair sequence is:

```bash
omp --version
omp --help
omp <subcommand> --help
```

Then update the invocation to the runtime contract. Treat this skill's research date as a snapshot, not a compatibility guarantee.

## Provider/model errors

Check current model/provider configuration rather than hardcoding a fix:

- authenticate through OMP's supported login/auth flow;
- inspect available/configured models;
- verify role aliases resolve;
- confirm API key/environment/auth broker setup;
- for local models, confirm the local backend is reachable.

Never print or paste secret API keys into a delegated prompt just to debug authentication.

## SDK session constructs but cannot prompt

Current SDK can create a session even when no usable model is available; the first model-backed prompt still requires a configured provider/local model. Resolve auth/model availability before diagnosing the session API itself.

## Vibe and Plan mode conflict

Current `/vibe` is mutually exclusive with active/paused Plan and Goal modes. Exit the conflicting mode before enabling vibe.
