# Research Contract

Read this contract for first-run intake, Source Crawl, Graphify output, source boundaries, and external research.

## Source boundary

1. Resolve the local Source Repository.
2. Confirm it is a Git work tree.
3. Record `HEAD` and the checked-out tag or commit before analysis.
4. Inspect status and classify dirty paths.
5. Allow only the configured analysis-output boundary, normally `graphify-out/` and known crawl output.
6. Surface source-code, configuration, dependency, or unexplained changes before using the repository as evidence.

Generated analysis output does not change the Pinned Source Revision. Never silently treat an unrecognized dirty change as source truth.

## Research workspace

Keep course state in the Course Repository:

```text
course-repository/
└── .learning-from-codebases/
    ├── course-manifest.md
    ├── progress.md
    └── research/
        ├── source-inventory.md
        ├── learning-surfaces.md
        ├── architecture-map.md
        ├── coverage-matrix.md
        └── open-questions.md
```

Adapt only the surrounding Fumadocs content root to the existing Course Repository. Do not put course state in the Source Repository.

## Full Source Crawl

The Source Crawl finds the complete candidate lesson map before individual Lesson generation. Read structure and behavior rather than only the obvious `src/` tree.

Inventory these Learning Surfaces:

- entrypoints, modules, runtime flows, and dependency boundaries;
- prompts, instruction hierarchy, templates, and prompt composition;
- tool descriptions, schemas, permissions, adapters, and error contracts;
- configuration, defaults, feature flags, and environment assumptions;
- state machines, queues, memory, retrieval, persistence, and caching;
- tests, fixtures, evaluations, benchmarks, and failure paths;
- documentation, examples, schemas, assets, and deployment contracts.

For each important surface, record:

- what it is;
- where it is found;
- what behavior or design it controls;
- dependencies and failure boundaries;
- proposed Lesson or combined Lesson;
- evidence status: `observed`, `external`, `inferred`, or `unknown`.

Every important surface must be assigned to a Lesson, combined with another Lesson, or explicitly excluded with a reason. A file list is not a coverage map.

## Graphify

Use existing Graphify output as structural evidence. Validate that it belongs to the recorded source revision when possible. If it is absent, stale, malformed, or incomplete, perform the missing crawl directly. Graphify relationships do not prove runtime behavior; corroborate important claims with source inspection, targeted execution, tests, or authoritative external documentation.

## External research

Use `web_search` when the source lacks important intent, rationale, compatibility, standard terminology, or usage context. Prefer:

1. official documentation;
2. official repositories;
3. release notes and specifications;
4. authoritative secondary sources when primary sources are unavailable.

Search version-aligned material first. If a result describes another release, label that boundary. In learner-facing prose use only a concise `[Title](URL)` citation at the end of the relevant explanation. In the Research Bundle keep the claim's context and why the reference matters; do not copy entire external documents.

When external evidence conflicts with the pinned source, teach the distinction:

- pinned source: behavior of this revision;
- external reference: intent, standard, or expected behavior.

If evidence remains incomplete, record an open question and confidence boundary. Do not convert inference into fact.

## Research completion

Research is complete only when:

- the pinned source revision and dirty-output boundary are recorded;
- all important Learning Surfaces are inventoried;
- architecture and behavior evidence exists;
- prompts, tools, configuration, tests, and evaluations are covered;
- external research has closed available rationale gaps;
- the coverage matrix maps every important surface to a Lesson or explicit exclusion;
- unresolved questions are visible;
- the Course Manifest can propose a lesson count and dependency order without relying on unmarked guesses.
