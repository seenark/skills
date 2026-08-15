# Review Contract

Read this contract before authoring, rendering, or approving a Lesson.

## Review sequence

```text
Draft .md
  ↓
parallel specialist reviews
  ↓
Synthesis Agent edits .md
  ↓
Content Review complete
  ↓
generate .mdx
  ↓
Presentation Review
  ↓
Learner Approval
```

Review reports are working data. Keep only the useful final Lesson content and concise concerns needed by the learner; do not commit raw transcripts.

## Agent ownership

- **Research reviewers** inspect source and external evidence.
- **Content reviewers** report findings and do not edit the final Artifact.
- **Synthesis Agent** is the sole writer of the canonical Lesson `.md` during review.
- **Renderer** is the sole writer of generated `.mdx`.
- **Presentation reviewer** reads the rendered page and reports readability or material-loss findings.

Never dispatch multiple agents to edit the same final file concurrently.

## Parallel review domains

Dispatch one focused reviewer for each independent domain:

### Source fidelity

Check every important claim against the Pinned Source Revision or a concise External Reference. Include prompts, tool descriptions, schemas, configuration, tests, evaluations, and failure policies. Flag unmarked inference, wrong paths, stale links, and source/version conflicts.

### Learning quality

Check that the Lesson stands alone for a learner who has not opened the source. Check What, Why, mental model, examples, terminology, failure paths, Connect the Dots, and prerequisite order.

### Code and tests

Check typing steps, complete files, commands, expected observations, test setup, assertions, test explanations, and boundary coverage. Find contradictions between snippets and final files.

### Language, diagrams, and quizzes

Check Course Language, technical vocabulary, diagram/prose agreement, quiz ordering, answer completeness, and explanation quality.

### Presentation

Run after `.mdx` generation. Check actual hierarchy, spacing, code blocks, tables, callouts, diagrams, answer reveal, links, routes, and material preservation.

## Finding format

Each reviewer returns only actionable findings:

```text
Severity: blocker | major | minor
Location: section, symbol, or line
Claim: what the Lesson currently says
Evidence: source path, command output, or concise external link
Finding: what is wrong or missing
Correction: the smallest accurate change
```

A reviewer with no findings returns `No findings` plus the surfaces checked.

## Synthesis

The Synthesis Agent reads all findings, checks the cited evidence, and edits the canonical `.md`. Resolve factual disagreements through source inspection, targeted execution, additional focused research, or an additional research agent. The learner is not asked to decide facts they came to learn.

If evidence remains incomplete, teach known facts, competing interpretations, a recommended interpretation, and explicit uncertainty. Do not silently choose an unsupported answer.

Content Review is complete only when no blocker or major correctness/completeness finding remains.

## Presentation and approval

Generate `.mdx` only after Content Review. If the rendered page loses or changes meaning, repair `.md` and regenerate. Repair rendering rules when the Markdown is correct but the page is hard to read.

Present the learner with:

- canonical `.md`;
- rendered Fumadocs page;
- changed-file summary;
- concise unresolved concerns, if any.

Learner Approval is explicit acceptance after both reviews. It is a content decision, not proof that the learner completed the Code-along work. A substantive maintenance update repeats targeted review and approval; a trivial typo or layout-only fix does not require a full review cycle.
