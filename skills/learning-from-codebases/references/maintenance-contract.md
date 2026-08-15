# Artifact Maintenance Contract

Read this contract when a learner asks for clarification about an existing Lesson.

## Classify the request

Answer directly when the request is a private restatement, a small example, or a short reminder already covered accurately.

Treat the request as a Coverage Gap when it reveals reusable missing understanding, such as:

- missing prompt or tool rationale;
- omitted configuration or state boundary;
- unexplained behavior or failure path;
- missing test reasoning;
- diagram/prose mismatch;
- broken Connect the Dots link;
- an important external explanation absent from the Lesson.

## Update loop

```text
Clarification Request
        ↓
source evidence sufficient?
   yes → update canonical .md
   no  → targeted source research and web_search
                ↓
          update Research Bundle
                ↓
          update canonical .md
                ↓
          targeted Content Review
                ↓
          regenerate matching .mdx
                ↓
          Presentation Review
                ↓
          Learner Approval when meaning changed
```

Use official documentation, official repositories, release notes, and specifications first. Keep learner-facing citations concise: a link and title at the end of the relevant explanation. If evidence is incomplete, state known facts, competing interpretations, a recommended interpretation, and uncertainty. Amend the existing Research Bundle entries—normally `open-questions.md`, the relevant evidence entry, and `coverage-matrix.md`—instead of creating an ad hoc research file. Create a new research file only when the existing bundle has no suitable home.

## Stable references

Preserve the existing Lesson Reference when improving a Lesson. If the gap deserves an independent Lesson, append a new stable ID and update the Course Manifest without renumbering existing Lessons.

If later Lessons depend on the changed material, update only affected Connect the Dots links and coverage entries. Do not regenerate unrelated Lessons.

## Fumadocs synchronization

Markdown is canonical. Generate `.mdx` from the updated `.md`. If a semantic issue appears in `.mdx`, repair Markdown and regenerate. A personal manual edit to `.mdx` may be overwritten by regeneration.

## Completion

Maintenance is complete when:

- the reusable answer is present in canonical Markdown;
- source or external evidence supports the added claim;
- the matching `.mdx` agrees;
- affected links and coverage are current;
- required targeted review and Learner Approval are complete.
