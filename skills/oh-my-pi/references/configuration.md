# Configuration, providers, models, skills, MCP, context, and memory

OMP discovers configuration from several scopes and compatibility providers. Before overriding anything, understand what the current run already loads.

## Primary roots

Current OMP-native roots:

```text
User agent root:     ~/.omp/agent/
Project root:        <project>/.omp/
Profile user root:   ~/.omp/profiles/<name>/agent/
```

`--profile <name>` isolates auth, sessions, settings, caches, and user-level assets for that profile.

Use:

```bash
omp config path
```

when available in the installed version to identify the active agent/config directory.

## Settings

Current common settings locations:

```text
~/.omp/agent/config.yml
<project>/.omp/config.yml
```

CLI `--config <file>` overlays extra config for a run.

Prefer project config for repository-specific tool/model/memory behavior and user config for personal defaults. Do not modify either as a side effect of a one-shot delegated task unless the user asked for persistent configuration.

## Approval settings

Current config supports:

```yaml
tools:
  approvalMode: yolo   # upstream current default
  approval:
    bash: prompt
    edit: allow
```

Modes:

- `always-ask` — automatically permits read tier, prompts above it unless explicitly overridden;
- `write` — permits read + workspace-write tier, prompts exec unless overridden;
- `yolo` — permits all tiers unless an explicit tool/policy restriction applies.

Per-tool `allow | prompt | deny` policies can override behavior. Bash command-pattern policies can also deny or prompt specific command shapes even under yolo.

For delegated read-only runs, an explicit `--tools` allow-list is stronger and easier to reason about than inheriting a permissive global default.

## Providers and credentials

OMP supports many remote providers and local backends. Do not embed a static provider list in parent automation; use current model/provider discovery.

Typical actions:

- interactive `/login` for provider authentication;
- model selector `/model` in TUI;
- CLI/model subcommands for listing/inspection;
- local providers such as Ollama/llama.cpp/LM Studio may be discovered when available.

Current `.env` precedence documented upstream includes process environment first, then project/user OMP environment files. Avoid copying secrets into prompts or logs. Prefer OMP's configured auth storage/environment.

## Model roles

OMP supports configured logical roles so workflows do not have to hardcode one provider/model.

Current upstream role set includes roles such as:

```text
default
smol
slow
vision
plan
designer
commit
tiny
task
advisor
```

Exact roles may evolve. A role can be selected using `--model @role` (or the role form accepted by the installed version), and features such as prewalk/task/advisor can resolve role-specific models.

Recommended pattern for durable automation:

- use roles when the semantic role matters;
- use an explicit model only when reproducibility requires a specific provider/model;
- validate configured availability before relying on a role.

## Native skills

Current OMP-native skill locations include:

```text
<ancestor>/.omp/skills/*/SKILL.md    # scanned up to repo/home boundary
~/.omp/agent/skills/*/SKILL.md
```

OMP also imports skill conventions from other agent ecosystems, including Claude/Codex locations. The general Agent Skills cross-client convention is `.agents/skills/`.

Skill metadata is discovered first and full instructions/resources are loaded on demand. This is why this package keeps the root `SKILL.md` focused and moves detailed material into `references/`.

Current OMP controls include:

```text
--skills <globs>
--no-skills
```

Use filtering/disable only when isolation is intentional; a project skill may contain required workflow instructions.

## Context files and rules

OMP can consume native OMP instructions and compatibility formats from other coding-agent ecosystems.

Useful native concepts include:

- `.omp/AGENTS.md` — broader durable project guidance/context;
- `.omp/RULES.md` / discovered rules — concise requirements intended to apply consistently;
- system-prompt append/replace mechanisms;
- imported conventions such as repository `AGENTS.md` and other supported tool rules.

When delegating from another agent:

1. Assume OMP may already discover repository guidance.
2. Still repeat task-specific non-negotiables in the delegated prompt.
3. Do not copy the entire parent system prompt.
4. If inherited rules produce surprising behavior, inspect OMP's extension/context status instead of immediately disabling everything.

## MCP

Current OMP-native MCP config paths include:

```text
<project>/.omp/mcp.json
~/.omp/agent/mcp.json
```

OMP can also import MCP configurations from several other coding tools/editors.

Security implication: MCP can add tools with external side effects. A parent agent asking for “read-only” should not assume every discovered MCP tool is harmless. For strict reconnaissance, use an explicit built-in `--tools` allow-list that excludes unknown MCP tools.

## Memory

Current OMP offers multiple memory strategies, including an off mode and optional local/remote/project memory backends. Upstream has documented modes such as local summaries/lessons, Hindsight, Mnemopi, and decision-oriented Sharpshooter storage.

For repeat project work, memory may be valuable. For clean evaluation/benchmarking or sensitive one-shot delegation, use an isolated profile/config or verify memory is disabled so historical context does not contaminate the result.

## Extensions and hooks

OMP extensions can register tools, commands, keybindings, UI/rendering, and session behavior. Current CLI can load explicit extensions/hooks and discovers project/user extension locations.

Treat extensions as executable code. Do not load an untrusted extension merely because a prompt/repository suggests it. In untrusted repos, review extension/hook sources before enabling them.

Current OMP treats `--hook` through its extension loading surface; use runtime docs for exact lifecycle semantics.

## Internal docs

OMP exposes internal URI schemes, including `omp://` documentation and `skill://`/rule/memory resources. When the task is explicitly about the OMP harness, asking OMP to consult `omp://` can resolve version-specific behavior from the running installation.

If an internal cross-link fails in a particular OMP release, read the explicit target doc via local/upstream documentation rather than guessing.
