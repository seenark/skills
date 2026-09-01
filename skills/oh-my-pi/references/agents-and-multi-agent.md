# Task agents and multi-agent operation

OMP has first-class task agents rather than treating every subagent as an ad-hoc prompt.

## What task agents are

A task agent is a named specialist definition with its own system prompt and optional controls such as:

- tool set;
- model/model-role routing;
- thinking configuration;
- allowed child-agent spawning;
- output schema;
- blocking behavior;
- autoloaded skills;
- read summarization;
- prewalk/advisor behavior.

Project-specific custom agents can be useful when a team repeatedly delegates the same role, e.g. security reviewer, migration scout, domain architect, or test specialist.

## Discovery locations

Current common OMP-native agent-definition locations include:

```text
~/.omp/agent/agents/*.md
<project>/.omp/agents/*.md
```

Use runtime docs/help to verify the active discovery set for the installed version.

## Bundled agents

Current upstream documentation/source includes bundled roles such as:

- `scout` — repository exploration;
- `designer` — design-oriented work;
- `reviewer` — review;
- `security-reviewer` — security-focused review;
- `librarian` — research/reference work;
- `task` — general higher-quality worker;
- `sonic` — fast/mechanical worker.

Treat exact names/definitions as version-sensitive. Inspect the installed OMP agent list/Agent Hub rather than hardcoding a bundled roster into long-lived automation.

## Agent Hub

OMP's interactive Agent Hub provides visibility/control over subagents. It is useful when a human needs to inspect status/transcripts, steer tasks, and understand fan-out.

A headless parent agent normally does not need to emulate the Hub; it should delegate a self-contained top-level task and consume the result, or integrate over RPC/SDK if it needs lifecycle events.

## `orchestrate`

The magic keyword `orchestrate` instructs OMP to use its multi-agent contract for independent workstreams. A good orchestrated prompt contains explicit decomposable dimensions.

Example:

```text
Goal: assess this auth refactor before merge.

orchestrate

Run independent workstreams for:
- correctness/control flow,
- security boundaries,
- backwards compatibility,
- test coverage.

Read-only. Synthesize duplicates, rank findings by severity, and provide file-path evidence.
```

If the parent run's enabled tool list excludes task/subagent tooling, `orchestrate` cannot magically create those tools. Do not combine a strict `--tools read,grep,glob` allow-list with an expectation of internal subagents.

## `workflowz`

`workflowz` is for deterministic multi-subagent fan-out/collection rather than free-form orchestration. Use when the coverage dimensions are known and you want broad independent passes.

Potential fits:

- security/performance/correctness review passes;
- cross-package migration inventory;
- API compatibility audit;
- broad research across modules;
- adversarial testing/review.

## Parent authorization boundary

OMP subagents run headlessly. Current upstream execution code treats the parent task authorization as the boundary and runs subagents in yolo approval mode internally, while retaining explicit user tool policies.

Implication: **do not approve/spawn a write-capable parent task casually**. If the parent can launch subagents with mutating tools, assume those workers can make unattended changes inside their assigned workspace. Scope and isolate the workspace before starting.

## Parallelism design rules

Good fan-out has:

- independent files/modules/questions;
- minimal shared mutable state;
- explicit ownership boundaries;
- a final synthesis owner;
- verification after merge/reconciliation.

Poor fan-out has:

- multiple workers editing the same core function;
- one step needing output from the previous step;
- unclear merge semantics;
- tiny tasks where orchestration overhead dominates.

## Custom agent design guidance

When creating OMP custom agents, keep each role narrow:

1. Name the role by responsibility, not personality.
2. Put durable domain constraints in its system prompt.
3. Minimize tools to what the role needs.
4. Use model roles (`@task`, `@smol`, etc.) instead of hardcoding a volatile model where possible.
5. Require structured evidence/output when the parent will merge multiple agents.
6. Avoid giving a read-only specialist hidden mutation pathways.
7. Use `autoloadSkills` only for skills that are always relevant to that role.

## Multi-agent verification

The top-level agent must not simply concatenate worker outputs. It should:

- deduplicate findings;
- identify contradictions;
- inspect evidence for high-severity claims;
- verify changes/tests;
- distinguish worker consensus from independently proven facts.
