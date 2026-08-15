# Lesson Contract

Read this contract when authoring or reviewing one Lesson Artifact.

## Stable identity

Each Lesson has a stable reference such as `L003-tool-contracts`. Keep the same reference in:

- `course-manifest.md`;
- canonical Markdown;
- generated Fumadocs route;
- progress and Connect the Dots links.

Do not renumber existing Lessons when adding a newly discovered gap.

## Adjacent-Lesson preflight

Before drafting a dependent Lesson, inspect the adjacent approved Lessons rather than copying their structure blindly. Check prompts, tool contracts, configuration, runtime behavior, tests, evaluations, failure paths, prerequisites, and Connect the Dots links.

If a relevant omission makes the previous teaching incomplete or changes the current Lesson's prerequisite, repair the prior canonical Markdown through targeted Content Review, regenerate and Presentation Review its `.mdx`, and obtain the required approval before continuing. Keep the prior stable Lesson Reference. If the omission is unrelated, keep scope bounded but do not repeat it in the new Lesson.

## Required Artifact shape

Use a flexible structure with these core sections, in this order unless the concept genuinely needs a small variation:

1. Goal / What
2. Why
3. Mental model
4. Diagram
5. Source-grounded explanation
6. Hands-on code or experiment, when applicable
7. Lesson Behavior
8. Lesson Test
9. Test-thinking explanation
10. Connect the Dots
11. Quiz questions
12. Answer explanations
13. Next checkpoint

A theory or investigation Lesson may omit permanent code, but it still needs a concrete observation, experiment, or explanation that makes the concept operational. Do not invent production code only to satisfy a template.

## Self-contained teaching

Write for a learner who has not opened the Source Repository. Include:

- the problem and the concept's role;
- the architecture or flow in a small diagram;
- complete learner-facing files for every file the learner creates or modifies;
- typing steps in dependency order;
- commands and expected observations;
- important failure paths and boundaries;
- source paths and concise external links as supporting evidence, not as prerequisites;
- terminology with plain-language explanation and technically accurate names.

Show code in small steps, then show the complete final file. Keep code identifiers and comments in English unless the language itself requires otherwise.

## Behavior and tests

For every important Lesson Behavior, explain:

- what the learner should observe;
- why the behavior exists;
- what inputs, state, or boundaries matter;
- what happens on failure;
- how it connects to previous and next concepts.

Include a focused Lesson Test when the concept has testable behavior. Teach:

- what the test protects;
- why the assertion is shaped that way;
- what the test deliberately does not cover;
- how the test relates to the source behavior.

Cover important behavior, not every incidental branch. If the source has no clear test framework, ask the learner before choosing one.

## Quiz

Put all questions first, then the answer key and explanation for every question. The session does not need to collect answers interactively. Questions should test causal understanding, boundaries, and design decisions rather than only terminology recall.

## Connect the Dots

Explicitly connect:

- the current concept to earlier Lessons;
- the current concept to the Source Repository's behavior;
- the Code-along activity when one exists;
- the prerequisite or consequence for the next Lesson.

## Illustrative example

The following is a shape example only; do not present it as evidence about a real repository:

```markdown
# L003 — Tool Contracts

## Goal
Understand how a tool description, input schema, executor, and error path form one contract.

## Mental model
Prompt → tool selection → schema validation → executor → result/error

## Lesson Behavior
Missing required input is rejected before the executor runs.

## Lesson Test
Test the rejection boundary and explain why the assertion belongs before executor behavior.

## Quiz
1. Why must schema validation precede execution?
2. Which part of the contract controls the learner-facing description?

## Answers and explanations
...
```

The example demonstrates structure, not source facts.
