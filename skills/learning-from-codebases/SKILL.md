---
name: learning-from-codebases
disable-model-invocation: true
description: Turn a pinned local open-source repository into a source-grounded, hands-on learning course with incremental lessons, prompts and tool analysis, tests, quizzes, diagrams, and Fumadocs pages.
---

# Learning from Codebases

## Core principle

Build a defensible learning path before writing polished prose:

```text
Source Crawl → Course Proposal → Learner Approval
     → one Lesson .md → Content Review
     → Fumadocs .mdx → Presentation Review
     → Learner Approval → next Lesson
```

The markdown Lesson Artifact is the source of truth. The learner must understand important code **and** non-code behavior: prompts, tool descriptions and contracts, configuration, schemas, documentation, tests, evaluations, and failure policies. Use evidence before inference, review before rendering, and learner questions as maintenance input.

## Invocation contract

This is a user-invoked workflow. On first run, ask for:

1. A local Source Repository path.
2. An existing writable Course Repository containing Fumadocs.
3. The Course Language. There is no default.

Ask for the Code-along Repository when the first coding Lesson needs it. Keep one Code-along Repository for the whole course.

The Course Repository is the only destination for course state and generated lessons. Keep the Source Repository read-only except for known Graphify/crawl output.

## Workflow

### 1. Establish the source boundary

Read `references/research-contract.md` before inspecting the source.

- Confirm the Source Repository is a Git work tree.
- Record `HEAD` and the checked-out tag or commit **before** analysis.
- Accept dirty files only inside the configured analysis-output boundary, such as `graphify-out/`.
- Surface source-code, configuration, dependency, or unexplained dirty changes; do not silently include them.
- Inspect the Course Repository's existing Fumadocs content root and conventions. Do not scaffold a replacement app.

**Done when:** the source revision, dirty-output boundary, Course Repository, Fumadocs content root, and Course Language are recorded.

### 2. Run the complete Source Crawl

Use existing Graphify output when present. If it is missing, stale, malformed, or insufficient, dispatch focused research agents and crawl the repository yourself. The crawl discovers candidate Lessons; it does not generate every Lesson Artifact.

Inventory every important **Learning Surface**:

- executable code, entrypoints, modules, and runtime flows;
- prompts, prompt composition, instruction hierarchy, and templates;
- tool descriptions, schemas, permissions, adapters, and error contracts;
- configuration, defaults, feature flags, and environment assumptions;
- state machines, memory, retrieval, queues, and persistence;
- tests, fixtures, evaluations, benchmarks, and failure paths;
- documentation, examples, schemas, and assets that define intended behavior.

When the source cannot explain an important rationale, use `web_search` for official documentation, official repositories, release notes, or specifications. Use a concise link-plus-title citation in learner-facing prose. Record enough context in the Research Bundle to reconnect the external explanation to the pinned source.

Read `references/research-contract.md` for the research artifacts and evidence rules.

**Done when:** the Research Bundle includes a source inventory, Learning Surface map, architecture and behavior evidence, coverage matrix, external references when needed, and explicit open questions. Every discovered important surface is assigned to a Lesson, combined with another Lesson, or explicitly excluded with a reason.

### 3. Write and approve the Course Proposal

Create `course-manifest.md` in the Course Repository workspace. It must record:

- proposed lesson count;
- stable Lesson References and slugs;
- dependency order and prerequisites;
- Learning Surfaces covered by each Lesson;
- coding, experiment, or explanation-only activity;
- important behaviors and Lesson Tests;
- Connect the Dots relationships;
- known uncertainty and exclusions.

Show the proposal to the learner. Allow reordering, merging, or choosing a different starting Lesson. Do not generate Lesson content until the learner explicitly approves the proposal.

**Done when:** the learner has approved or edited the complete candidate map and the manifest is the current plan.

### 4. Generate exactly one Lesson Artifact

Read `references/lesson-contract.md` and `references/review-contract.md` before authoring.

For the requested Lesson:

1. Load its manifest entry, Research Bundle evidence, relevant external references, and adjacent approved Lessons.
2. Audit adjacent Lessons for omitted prompts, tool contracts, configuration, tests, evaluations, failure paths, prerequisites, or Connect the Dots links.
3. If a relevant omission affects this Lesson's prerequisite or meaning, repair the prior canonical `.md` through targeted review, rendering, and approval before continuing. Never copy an omission forward.
4. Draft only this Lesson's canonical `.md` Artifact under the Course Repository workspace.
5. Make the Artifact self-contained; the learner should not need to browse the large Source Repository.
6. Show code in small typing steps and include every complete file the learner must create or modify.
7. Include a focused Lesson Test and explain how to think about its assertions and boundaries.
8. Include behavior, rationale, failure paths, diagrams, Connect the Dots, quiz questions, and answer explanations.
9. If no permanent code change fits, use an experiment or explanation-only Lesson honestly; do not invent production code.

Use specialized review agents in parallel. Review agents report; one Synthesis Agent owns edits to the canonical `.md`. Keep raw subagent transcripts out of the Course Repository.

**Done when:** the Synthesis Agent has resolved every review finding it can resolve from evidence, and the `.md` contains no unlabeled inference or missing required section.

### 5. Review content before rendering

Run **Content Review** before producing `.mdx`:

- source fidelity against the pinned revision;
- complete Learning Surface coverage;
- self-contained explanations and code;
- correct commands, expected observations, and tests;
- prompt/tool/configuration rationale;
- diagram and prose agreement;
- Connect the Dots continuity;
- Course Language and technical vocabulary;
- complete quiz answer explanations;
- concise, useful external links.

If content is missing, fix `.md`, rerun the affected review, and review again. Do not repair missing content only in `.mdx`.

**Done when:** source-fidelity, learning-quality, code/test, and language/diagram/quiz reviewers have no unresolved correctness or completeness finding.

### 6. Render and review the Fumadocs page

Generate the matching `.mdx` page from the approved `.md` using the existing Fumadocs content conventions. Keep the stable Lesson Reference and slug in the manifest, markdown path, and route.

Run **Presentation Review** against the actual rendered surface when available:

- readable hierarchy and spacing;
- useful code blocks, callouts, tables, and collapsible answers;
- diagrams rendered clearly;
- quizzes and answers visually separated;
- links and navigation usable;
- no material lost during transformation.

Fix content in `.md` and regenerate when the problem is semantic. Fix rendering rules when the content is correct but the page is hard to read. A lightweight parse/build check is useful; an unrelated full-app failure is not a reason to block the lesson.

**Done when:** `.mdx` renders as a readable page and Presentation Review finds no material omission or blocking readability defect.

### 7. Obtain Learner Approval

Present the reviewed `.md`, the rendered Fumadocs page, changed-file summary, and only the concise concerns the learner needs to know. The learner approves the Lesson before it becomes the accepted current Lesson.

The learner chooses preferences and scope. Research agents resolve factual disagreements. If evidence remains incomplete, teach known facts, competing interpretations, a recommended interpretation, and explicit uncertainty; never make the learner arbitrate facts they came to learn.

If the learner requests changes, return to the smallest affected step, update `.md`, rerun targeted review, regenerate `.mdx`, and request approval again.

After approval, show changed files and a proposed commit message. Ask whether to commit; never auto-commit.

**Done when:** explicit Learner Approval exists for the current Lesson, or the learner has requested a documented revision.

### 8. Teach, resume, and continue

Give the learner the approved Lesson one checkpoint at a time. Include the full quiz first and its explanations below; do not require live answers in chat.

At a new session, read:

1. `course-manifest.md`;
2. lightweight `progress.md`;
3. the requested Lesson Artifact and its Connect the Dots;
4. adjacent Lessons only when needed.

A learner may ask to continue, review an older Lesson, or start at a later Lesson. Show missing prerequisites without forcing a return. Ask for the Code-along path only when a coding Lesson needs it. Progress inspection is advisory, not a gate.

**Done when:** the learner has chosen the next Lesson, review target, or Course Completion state.

### 9. Maintain artifacts from learner questions

Treat a clarification as a **Coverage Gap** when it exposes reusable missing understanding. Use this decision:

```text
Clarification Request
        ↓
Reusable source-grounded gap?
   no → answer in session
   yes
        ↓
Research source and official external references as needed
        ↓
Update Research Bundle and canonical .md
        ↓
Targeted Content Review
        ↓
Regenerate and Presentation Review .mdx
        ↓
Learner Approval when meaning changed
```

Preserve the stable Lesson Reference. If a gap deserves a new Lesson, append a new stable ID without renumbering existing Lessons. If later Lessons depend on the change, update only their affected Connect the Dots or coverage entries.

**Done when:** the learner's reusable answer exists in canonical markdown, the rendered page agrees, and any required reapproval is complete.

## Specialist handoff contract

Use one focused subagent per independent review domain. Reviewers must be read-only and return findings with evidence, severity, and a concrete correction. The Synthesis Agent is the sole writer of the draft `.md`; the renderer is the sole writer of generated `.mdx`. Never ask multiple agents to edit the same final file concurrently.

Suggested parallel reviewers:

| Reviewer | Primary question |
|---|---|
| Source fidelity | Does every claim match the pinned source or a cited external reference? |
| Learning quality | Can the learner understand and connect the concept without opening the source? |
| Code and tests | Are the typing steps, complete files, commands, tests, and test explanations coherent? |
| Language and visuals | Are terminology, diagrams, quizzes, and answer explanations clear in the Course Language? |
| Presentation | Did the rendered Fumadocs page preserve content and remain readable? |

## Rationalizations — stop and recover

| Pressure excuse | Required recovery |
|---|---|
| “We only have 20 minutes, so breadth beats certainty.” | Run the complete Source Crawl and write the manifest; reduce prose, not evidence. |
| “`src/` is where the architecture lives; the rest can wait.” | Inventory every Learning Surface, including prompts, tools, config, docs, tests, and evaluations. |
| “A plausible first lesson is more useful than archaeology.” | Label the proposal as a proposal; do not turn inference into a Lesson claim. |
| “The learner wants to start typing, so planning is friction.” | Finish the approved Course Manifest, then generate exactly one Lesson. |
| “Subagents cost time.” | Dispatch independent reviewers in parallel; use one synthesis writer to avoid rework. |
| “The previous lesson is probably close enough.” | Audit adjacent Lessons. Repair any relevant omission through targeted review, rendering, and approval before teaching the dependent Lesson. |
| “Markdown is low-risk; a full test or review can wait.” | Review source fidelity, code/tests, quizzes, and content before rendering. |
| “They will spot-check later.” | Learner approval comes after subagent review and Presentation Review, not instead of them. |
| “A focused official-source check is enough.” | If the explanation is reusable, update Research Bundle, `.md`, and `.mdx`. |
| “They did not ask for a docs change.” | A reusable Coverage Gap is an Artifact Maintenance request even when phrased as a question. |
| “The learner is tired and wants a quick answer.” | Give a concise answer if useful, then still research the reusable gap, amend existing Research Bundle entries, update `.md`, review, regenerate/review `.mdx`, and reapprove when meaning changes. |

## Red flags — return to the workflow

- A lesson was generated from only README/`src/` files.
- The Course Manifest or coverage matrix is missing.
- A prompt, tool contract, config, test, evaluation, or external rationale is treated as secondary without review.
- `.mdx` contains content that is absent from canonical `.md`.
- Multiple agents edit the same final artifact.
- A learner question receives a durable explanation only in chat.
- The learner is asked to choose between unresolved factual interpretations.
- A polished page is presented before Content Review.
- A later Lesson is generated before the current Lesson receives Learner Approval.

- A dependent Lesson copies a relevant omission from an earlier Lesson instead of repairing the earlier canonical Artifact first.

## Quick reference

| Need | Read / do | Completion signal |
|---|---|---|
| Start a course | Research contract → Source Crawl | Pinned revision and coverage map recorded |
| Plan lessons | Write `course-manifest.md` | Learner approves the candidate map |
| Author one lesson | Lesson contract + specialist reviewers | Canonical `.md` passes Content Review |
| Make it readable | Render `.mdx` + Presentation Review | Page preserves content and reads well |
| Continue later | Read manifest, progress, and Lesson Reference | Requested Lesson is known |
| Answer a missing explanation | Research escalation + Artifact Maintenance | `.md` and `.mdx` agree; reapproval when needed |

## Common mistakes

- Treating Graphify output as the whole source model.
- Calling only code files “the architecture.”
- Generating all Lessons before the learner approves the Course Manifest.
- Copying a previous Lesson without checking its omissions.
- Showing snippets without complete learner-facing files.
- Adding tests without teaching why the assertions matter.
- Fixing semantic omissions directly in `.mdx`.
- Letting a review agent silently overwrite the Synthesis Agent's draft.
- Asking the learner to resolve factual uncertainty.
- Saving every subagent transcript instead of the useful course content.
