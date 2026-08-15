# Guided Technical Learning

This glossary defines the domain language for the guided technical learning skill. It describes the learning system, not its implementation.

**Canonical Skill Identity**
: `learning-from-codebases`, a repository-centered skill for learning how one pinned open-source codebase works through source-grounded Lessons and hands-on Code-along activities.

## Repositories and Evidence

**Source Repository**
: The code repository being studied and the system of record for the Pinned Source Revision's behavior. Generated analysis output may make its working tree dirty when it stays within the allowed analysis-output boundary; source-code or configuration edits are not silently accepted.

**Course Repository**
: A separate repository that stores the generated learning material and durable course records for one Source Repository.

**Code-along Repository**
: One learner-owned repository where the learner incrementally implements the software while progressing through the course. It remains the same repository for all lessons.

**Learning Surface**
: Any source artifact necessary to understand the software's behavior or design, including executable code and non-code artifacts such as prompts, tool descriptions or contracts, configuration, schemas, documentation, tests, examples, evaluation rules, and assets.

**Research Bundle**
: Source-backed evidence about the Source Repository and its Learning Surfaces, including structure, terminology, behavior, dependencies, execution paths, non-code decisions, external references, and unresolved questions.

**External Reference**
: An authoritative document, repository, release note, or specification found outside the Source Repository that supplies missing intent, rationale, compatibility, or usage context for a Lesson. Learner-facing references stay concise: a link and title at the end of the relevant explanation.

**Research Escalation**
: The deliberate use of primary external sources, including official documentation and repositories discovered through web search, when the Source Repository alone cannot explain an important concept sufficiently.

**Graph Analysis**
: A precomputed structural analysis of the Source Repository, when available. It is supporting evidence for course planning, not the sole authority for source behavior.

**Analysis Output**
: Generated Graphify or crawl artifacts produced while researching the Source Repository. Allowed Analysis Output may leave the source working tree dirty without changing the Pinned Source Revision.

**Pinned Source Revision**
: The immutable tag or commit checkout used as the Source Repository for a Course. The Learner keeps this revision fixed rather than following later pulls or working-tree changes.

**Course Version**
: A Course tied to one Pinned Source Revision. A changed Source Repository requires a new Course Version rather than silently changing existing Lessons.

## Course Model

**Course Manifest**
: The proposed ordered map of all candidate Lessons discovered during the initial Source Crawl, including prerequisites, concepts, Learning Surfaces, coding or experiment activities, important behaviors, tests, quizzes, and Connect the Dots links.

**Course Proposal**
: The proposed Course Manifest and lesson count awaiting the Learner's approval before Lesson generation begins.

**Source Crawl**
: The initial full-repository inventory and analysis used to discover Learning Surfaces and propose the complete Course Manifest before individual Lesson generation.

**Lesson**
: A focused learning unit centered on one architectural concept, behavior, decision, or investigation from the Source Repository. A Lesson may require a permanent Code-along change, a temporary experiment, or explanation-only study. Its Artifact must contain enough learner-facing material that the Learner does not need to navigate the Source Repository independently.

**Lesson Iteration**
: One generate–learn–practice–review cycle. The next Lesson is generated when the Learner reaches or requests it; progress verification is intentionally lightweight.

**Lesson Reference**
: A stable Lesson identifier and slug that the Learner can use to request a new Lesson, continue to the next Lesson, or review an older Lesson in a later session.

**Coding Checkpoint**
: The concrete implementation work the Learner may perform in the Code-along Repository when a Lesson calls for a code change.

**Lesson Behavior**
: The observable behavior that a Lesson explains and demonstrates from the Source Repository, including why the behavior exists and how its important boundaries work.

**Lesson Test**
: A focused test included in a Lesson to demonstrate important behavior. The Lesson also explains how to think about the test, why it matters, and what it does not cover.

**Lesson Verification**
: The small command, test, or observation included in a Lesson to demonstrate its Lesson Behavior. It verifies the concept, not whether the Learner completed the Code-along work.

**Progress Verification**
: Any optional inspection of Learner progress. It is intentionally lightweight and does not gate Lesson or Course Completion.

**Connect the Dots**
: The explicit explanation that links the current Lesson to earlier concepts, the Source Repository's architecture, the Code-along activity when present, and the next dependency in the Course Manifest.

**Lesson Artifact**
: The markdown Source of Truth for one Lesson, identified by a stable Lesson Reference and containing its explanations, complete learner-facing code when applicable, commands or experiments, diagrams, Lesson Behaviors, Lesson Tests, quiz questions, answer explanations, and Connect the Dots section.

**Review Bundle**
: The collected findings from specialized subagents that inspect a Lesson for source fidelity, learning completeness, code and test quality, language clarity, diagrams, quizzes, and rendered presentation.

**Content Review**
: The pre-render review that checks whether a Lesson Artifact is accurate, complete, self-contained, and pedagogically useful before a Fumadocs page is generated.

**Presentation Review**
: The post-render review that checks whether the Fumadocs page is readable, visually clear, navigable, and faithful to its canonical Lesson Artifact.

**Learner Approval**
: The Learner's explicit acceptance of a Lesson after its Review Bundle is complete. It is a content decision, not a progress-verification gate; factual disagreements are resolved by research agents rather than delegated to the Learner.

**Clarification Request**
: A Learner question about a Lesson's concept, source behavior, code, test, diagram, or connection that may reveal a Coverage Gap.

**Coverage Gap**
: Important source-grounded understanding that the current Course Manifest or Lesson Artifact does not yet explain sufficiently.

**Artifact Maintenance**
: The learner-driven update process that researches a Coverage Gap, revises the canonical Lesson Artifact, and brings its Rendered Course Page into agreement without changing the Lesson Reference.

**Rendered Course Page**
: A readable Fumadocs page derived from a Lesson Artifact in the same Course Repository. It may be manually edited for personal reading, but Markdown remains canonical when the page is regenerated.

**Quiz**
: Questions that test the Lesson's concepts and decisions, followed in the same Artifact by the correct answers and explanations. A session need not collect answers interactively.

**Diagram**
: A Mermaid or SVG visual that makes an architectural relationship, execution flow, state transition, memory layout, or dependency easy to understand in a Lesson Artifact or Rendered Course Page.

**Course Language**
: The language selected by the Learner at first run for explanations, questions, answers, and generated pages. Canonical technical terms and identifiers remain in English with explanations in the selected language.

**Progress Record**
: A lightweight durable record of the Learner's selected Course Language, current or requested Lesson, self-reported completion, and optional notes. It is not a strict evidence ledger.

**Course Coverage**
: The set of important Source Repository behaviors and tests represented in the generated Lesson Artifacts. Coverage is evaluated from the course content, not from whether the Learner completed every Code-along change.

**Learner Completion**
: The Learner's decision that the planned Course Manifest has been studied. Code-along work is encouraged, but incomplete Code-along state does not block completion.

## Participants and Decisions

**Learner**
: The person who selects the Course Language, reads the Lesson, performs Code-along work when applicable, reviews the Quiz and explanations, and controls progression.

**Code-along Assistance**
: Inspection, correction, explanation, and requested edits involving the Code-along Repository. Assistance is available when the Learner asks; it does not replace the Learner's normal hands-on implementation.

**Checkpoint**
: A lightweight pause where the Learner may supply an answer, command output, code state, or simple completion confirmation before continuing.
