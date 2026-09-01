# Plan mode, prewalk, advisor, magic keywords, and vibe

These features solve different problems. Do not collapse them into one “planning mode”.

## Plan mode

### Interactive

Current OMP TUI uses:

```text
/plan
```

to toggle Plan mode. While active, the working tree is guarded read-only. OMP may use a separate local plan-artifact area, explore the repository, and propose a plan for approval. After approval, execution proceeds from the approved plan.

Use it when:

- the change spans multiple systems/files;
- architecture/sequencing must be reviewed before edits;
- requirements are ambiguous enough that plan refinement is valuable;
- a human wants a clean approval boundary.

Do not confuse this with:

```text
--plan <id>
```

which selects the plan model/role for a run.

### Headless `--plan-yolo`

Current CLI semantics:

```text
--plan-yolo
--plan-yolo-into <id>
```

`--plan-yolo` forces read-only Plan mode at launch, auto-approves the first plan proposal, then switches to the execution target. Default execution target is the configured `smol` role unless changed.

This is useful for autonomous pipelines, but removes the human plan checkpoint. Prefer an isolated worktree/sandbox and explicit acceptance criteria.

## Prewalk

Current flags:

```text
--prewalk
--no-prewalk
--prewalk-into <id>
```

Prewalk is a **handoff**, not a separate replacement for Plan mode. Its core transition is:

```text
planning/reasoning model
        ↓
plan/todo exists
        ↓
first edit/write
        ↓
prewalk target model (default @smol)
        ↓
implementation
```

Use prewalk when:

- a stronger model should analyze/plan;
- a cheaper/faster model can execute a sufficiently explicit plan;
- the task is large enough for model-role separation to pay off.

Avoid it when:

- implementation itself requires continuous high-level reasoning;
- the plan is under-specified;
- the task is so small that a handoff adds overhead.

### Plan + prewalk together

They can complement each other:

```text
Plan mode = WHEN/WHERE planning is isolated and approved
Prewalk   = WHICH MODEL performs implementation after planning
```

A reasonable interactive workflow is:

1. enter `/plan`;
2. let the plan model explore and produce a strong plan;
3. refine/approve;
4. prewalk hands implementation to the target model at the write boundary;
5. verify implementation/tests.

Do not enable prewalk merely because it exists. Decide based on whether the implementation target can faithfully execute the plan.

## Advisor / watchdog

Enable for a run with:

```bash
omp -p --advisor "<task>"
```

Advisor is a separate reviewing runtime that observes the main session and can inject advice. Use it for:

- risky refactors;
- subtle correctness/security work;
- architecture decisions;
- high-value code review;
- tasks where a second model's challenge is worth the added cost/latency.

Do not assume advisor turns an unsafe autonomous workspace into a safe one. It is a reviewer, not a containment mechanism.

## Magic keyword: `ultrathink`

Exact lowercase standalone prose:

```text
ultrathink
```

activates OMP's careful-reasoning posture and maximum supported automatic effort for that turn.

Use for genuinely hard reasoning. Do not sprinkle it into every delegated task.

## Magic keyword: `orchestrate`

Exact lowercase standalone prose:

```text
orchestrate
```

activates OMP's multi-agent orchestration contract for the turn. It is suitable when the task can be split into independent workstreams and the available task/subagent tooling supports it.

A parent caller should still specify:

- shared objective;
- parallelizable workstreams;
- non-overlap or merge rules;
- expected synthesis;
- verification responsibility.

## Magic keyword: `workflowz`

Exact lowercase standalone prose:

```text
workflowz
```

activates a deterministic multi-subagent workflow contract intended for broad fan-out such as research/reviews/migrations/adversarial coverage.

Use intentionally; do not rely on a casual mention embedded in code/path/tag text.

## Magic-keyword matching cautions

Current OMP behavior treats these as turn-local magic keywords and expects exact lowercase standalone prose. They are not a durable configuration mechanism. For repeatable automation, prefer explicit CLI/config/tooling where available, and use the keyword only for the contract it activates.

## Vibe mode

Interactive command:

```text
/vibe
/vibe <first directive>
```

Vibe mode makes the top-level TUI session a director for persistent worker sessions. The director's tools are reduced; workers perform search/edit/build work and the director verifies by reading their touched files.

Current properties important to a caller:

- interactive TUI only;
- persistent workers with their own child transcripts;
- director can spawn/steer/wait/kill/list workers;
- workers have fast/good tiers backed by bundled worker agents;
- mutually exclusive with active/paused plan and goal modes;
- mode exit cancels in-flight work and tears down its worker scope.

Use `/vibe` for human-supervised persistent parallel execution. For a parent program/coding agent, use headless/task/RPC/SDK surfaces instead unless it is explicitly driving the TUI.
