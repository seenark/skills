# Delegation workflows

Use this file to choose a workflow before calling OMP.

## Decision table

| Need | Recommended OMP surface | Writes? | Notes |
|---|---|---:|---|
| Quick second opinion | `omp -p` + read-only tools | No | Safest default |
| Repository reconnaissance | `omp -p` + `read,grep,glob` | No | Ask for paths/evidence |
| Code review | `omp -p` read-only | No | Supply diff if shell is blocked |
| Structured machine output | `omp -p --mode json` | Usually no | Parse event stream |
| Interactive large change | TUI + `/plan` | After approval | Human can refine plan |
| Autonomous plan→implementation | `-p --plan-yolo` | Yes | Isolate workspace |
| Strong planning, cheap implementation | `--prewalk` | Yes | Handoff occurs at first write after todo |
| Extra independent reviewer | `--advisor` | Depends | More model use |
| Parallel task decomposition | standalone `orchestrate` | Depends | Requires task/subagent tools |
| Broad deterministic subagent coverage | standalone `workflowz` | Depends | Best for well-defined fan-out patterns |
| Persistent worker director | `/vibe` | Workers do writes | Interactive TUI only |
| External program controls session | `--mode rpc` | Depends | NDJSON over stdio |
| ACP-aware editor/client | `omp acp` | Permission-routed | JSON-RPC/ACP |
| Bun/TS embedding | SDK | Depends | Direct state/events/tool wiring |

## Workflow 1: read-only second opinion

Use when the parent agent has an answer but wants independent validation.

1. Identify the exact question that another agent can falsify or confirm.
2. Restrict OMP to `read,grep,glob` for a hard read-only boundary. If semantic LSP reads are essential, add `lsp` deliberately and do not assume every LSP operation is read-only.
3. Ask for evidence and uncertainty, not a broad “what do you think?”.
4. Parent agent checks the cited files and resolves disagreement.

Example prompt:

```text
Goal: independently verify whether request cancellation can leak a DB transaction.
Scope: src/http and src/db only. Read-only.
Return:
1. conclusion,
2. concrete control-flow evidence with file paths,
3. counterexamples considered,
4. uncertainty or missing evidence.
Do not modify files.
```

## Workflow 2: reconnaissance before parent implementation

Use OMP as a scout, not as the writer.

Ask it to return:

- architecture map;
- relevant entrypoints;
- data/control flow;
- constraints encoded in tests/config;
- likely files to change;
- risks and unknowns.

Then the parent agent implements with its own tools. This is particularly useful when OMP's LSP gives a different semantic exploration path.

## Workflow 3: independent review of parent changes

Best after the parent agent has already implemented.

1. Capture the exact diff or tell OMP which changed files to read.
2. Ask for defects only, prioritized by severity.
3. Require a reproduction or code-path argument for each finding.
4. Ask separately about missing tests and compatibility risks.
5. Parent verifies every finding before editing.

If OMP needs `git diff` but the delegated run must remain read-only, pass the diff via an attached file/stdin instead of enabling unrestricted shell execution.

## Workflow 4: OMP owns implementation in isolated worktree

Use when the user explicitly wants OMP to implement.

1. Parent checks repository state.
2. Create/select an isolated worktree or other safe workspace.
3. Give OMP a full brief with acceptance tests and no-commit/no-push policy unless requested.
4. Use an explicit runtime bound.
5. OMP implements and verifies.
6. Parent inspects the diff and reruns critical checks.
7. Parent either accepts, repairs, or discards the worktree.

Avoid autonomous write delegation directly into a dirty user worktree.

## Workflow 5: interactive Plan mode

Use for architecture-heavy or wide changes where human plan approval has value.

Typical TUI flow:

1. `omp`
2. `/plan`
3. Ask OMP to explore and propose a concrete plan.
4. Refine until scope and validation steps are clear.
5. Approve the plan.
6. Let OMP execute; verify each step and final diff.

Plan mode keeps the working tree read-only while planning and uses a separate plan artifact. The approved plan becomes execution source of truth.

Important: `--plan <id>` only selects/configures the plan model; `/plan` toggles the interactive mode.

## Workflow 6: headless plan-yolo

Use only when plan approval itself may be automated.

```bash
omp -p \
  --cwd "$WORKTREE" \
  --plan-yolo \
  --plan-yolo-into @smol \
  --max-time 30m \
  "<complete task and acceptance criteria>"
```

The planner starts read-only, proposes the plan, OMP auto-approves it, and execution continues. The safety boundary is therefore the workspace/config/task, not a human confirmation step.

## Workflow 7: plan/prewalk handoff

Use when planning quality is more important than implementation-model cost.

Conceptual flow:

```text
strong reasoning model -> plan/todo -> first write boundary -> @smol (or chosen target) -> implementation
```

Use `--prewalk --prewalk-into <model-or-role>` or configure prewalk persistently. Verify that the plan is sufficiently explicit for the target execution model.

## Workflow 8: advisor-enhanced implementation/review

Add `--advisor` when the task justifies a separate reviewing model:

```bash
omp -p --advisor --max-time 20m "<task>"
```

Advisor observes the session and injects guidance. It is not a substitute for parent verification and it increases resource usage.

## Workflow 9: OMP internal multi-agent orchestration

For tasks with independent workstreams, a prompt can include the exact standalone lowercase keyword:

```text
orchestrate
```

Use only when OMP's task/subagent tooling is available. Give the top-level prompt explicit boundaries for each likely workstream and require synthesis/verification.

Good fits:

- investigate frontend + backend + tests in parallel;
- migration across independent packages;
- separate security/performance/correctness reviews;
- broad repo reconnaissance.

Poor fits:

- one tiny file edit;
- strictly sequential tasks with heavy shared mutable state;
- tasks where the overhead of multiple agents is larger than the work.

## Workflow 10: deterministic broad fan-out with `workflowz`

Use the exact standalone lowercase keyword `workflowz` when you intentionally want OMP's deterministic multi-subagent workflow contract. It is useful for broad reviews, research, migrations, or adversarial coverage where explicit fan-out/collection is valuable.

Do not include the keyword accidentally in code, paths, or quoted text and expect activation; OMP's magic keywords are turn-local and matched as standalone prose.

## Workflow 11: careful reasoning with `ultrathink`

Include standalone lowercase `ultrathink` when a turn merits OMP's maximum supported automatic reasoning posture. Use for hard debugging/design, not routine edits.

## Workflow 12: browser/UI validation

When acceptance criteria require real UI behavior:

1. Keep repository implementation scope explicit.
2. Allow/use browser only for the target app/site.
3. Avoid unrelated logged-in tabs/accounts.
4. Capture observable evidence (URL/state/action/result).
5. Do not escalate to desktop `computer` control unless browser-level automation is insufficient and authorized.

## Workflow 13: persistent human-directed workers with `/vibe`

Use in interactive OMP when a human wants to act as/observe a director coordinating long-lived workers. `/vibe` changes the top-level agent's tool surface and delegates work to persistent workers. It is mutually exclusive with Plan/Goal mode and is not the normal API for a parent coding agent to launch OMP headlessly.

## Always finish with parent verification

For write-capable delegation, parent validation should generally include:

```bash
git status --short
git diff --check
# project-specific formatter/linter/typecheck/tests
```

Also inspect unexpected generated files, dependency-lock changes, config/secrets, and commit history if OMP had Git access.
