# OMP capability map

This is a caller-oriented map, not a replacement for upstream docs. Load it when deciding whether OMP adds value over the current coding agent.

## What OMP is

Oh My Pi (OMP) is an AI coding-agent harness/CLI derived from Pi and extended with a large native Rust-backed tool surface. The important distinction for another agent is that OMP is not merely a chat model launcher: it provides repository tools, language-server/debugger integrations, subagents, browser/computer tooling, skills/MCP/context discovery, memory, session management, and programmatic integration surfaces.

## Core repository operations

Current built-ins include capabilities around:

- reading/writing/editing files;
- hash-anchored editing and structural/AST edits;
- grep/glob/search;
- shell execution;
- LSP-based symbol/navigation/diagnostic operations;
- debugger/DAP operations;
- security scanning;
- todo/ask/task/agent-hub workflows;
- web/GitHub/PDF/image access where configured;
- browser and desktop computer control where enabled;
- memory and skill access.

The exact built-in tool count and names can change. Use runtime help/docs if you must reference a specific tool contract.

## LSP

OMP's LSP integration is useful when a task needs semantic code understanding rather than only text search, for example:

- go-to-definition/references;
- symbol exploration;
- diagnostics;
- rename/refactor support;
- language-aware validation.

Do not classify the entire `lsp` tool as read-only: OMP also exposes LSP code-action/refactor operations. For a strict unattended read-only run, use `read,grep,glob`. Add `lsp` only when semantic inspection materially helps, explicitly instruct OMP to use read-only LSP operations, and understand how the active approval/host handles any attempted mutating LSP action.

## DAP / debugging

OMP also includes debugger integration. Use it when a reproducible bug is materially easier to understand with runtime state, breakpoints, stacks, or variable inspection. Do not invoke a debugger when static inspection or tests already answer the question.

## Code review and diagnostics

OMP has built-in review/diagnostic workflows in addition to normal prompting. The parent agent should still define the review target and severity criteria, and should verify findings against code/tests before presenting them as fact.

## Browser and web access

OMP can use web/browser capabilities when configured. Browser automation is appropriate for:

- validating web-app behavior;
- inspecting pages that require a real browser;
- testing UI flows;
- gathering web evidence that plain HTTP/search cannot provide.

Browser tooling may interact with live sessions and external systems. Keep the target and allowed actions explicit.

## Computer use

The optional `computer` tool can control the desktop. It is higher risk than repository-only tooling because it can interact with the user's actual GUI. Upstream keeps it disabled by default. Do not enable or use it merely for convenience; use only when the user task requires desktop interaction and the action scope is clear.

## Skills

OMP supports file-backed skills. It discovers skill metadata and loads bodies/resources on demand. This skill itself can be installed into OMP, but its main purpose is the reverse direction: teaching **another** agent how to call OMP.

## MCP

OMP can discover native and imported MCP server configurations. This can expand OMP beyond its built-in tools. A parent caller should assume MCP may expose external side effects and should not treat an MCP-rich OMP session as automatically read-only.

## Context/rules compatibility

OMP can consume native OMP instructions and several conventions written by other coding tools. This makes it suitable as a second agent inside an existing repository without necessarily duplicating all project rules in the delegated prompt.

Still pass task-specific constraints explicitly; do not assume every parent-agent instruction has a matching OMP importer.

## Memory

OMP supports multiple optional memory backends/modes. Memory may make recurring project work more effective, but it also means a run can be influenced by persisted historical context. For clean one-shot evaluation, use a dedicated profile/config or otherwise understand the active memory mode.

## Subagents / task agents

OMP has first-class task agents and an Agent Hub. Use them when independent workstreams can run in parallel or when specialist roles improve the result. Avoid subagents for tiny sequential work, because orchestration overhead and context duplication can exceed the benefit.

## Advisor

Advisor/watchdog runs a separate reviewer alongside the main agent and can inject feedback. It is useful for high-risk implementation, architecture, and reviews where a second perspective merits extra model usage.

## Plan mode

Plan mode keeps the working tree read-only while OMP explores and writes a plan into its plan artifact area. After approval, execution proceeds from that plan as source of truth. This is useful for large or ambiguous modifications.

## Prewalk

Prewalk is a model handoff around plan→implementation. It is useful when you want a stronger/slower model to reason and a faster/cheaper model to execute a sufficiently explicit plan. It is not a replacement for Plan mode; it is a handoff mechanism.

## Vibe mode

Interactive `/vibe` turns the top-level session into a director of persistent worker sessions. The director becomes read-oriented and delegates searching/editing/building to workers, then verifies by reading touched files. It is TUI-only and mutually exclusive with plan/goal modes.

This is useful for an experienced human/operator coordinating multiple persistent workstreams, not for simple headless subprocess delegation.

## Live collaboration

`/collab` can share a running session with other OMP instances. Guests see the native session and, depending on mode, may be able to prompt/interrupt it while tools execute on the host. This is a collaboration feature, not an agent-to-agent API; use RPC/ACP/SDK for programmatic driving.

## Sessions and interoperability

OMP can resume/fork its own sessions and currently supports importing sessions from Claude Code and Codex. This can be useful for handoffs, but imported context should be reviewed for stale assumptions and should not replace task-specific acceptance criteria.

## Programmatic surfaces

Choose based on integration depth:

- `omp -p`: simplest subprocess, one task, exits.
- `omp -p --mode json`: one-shot with structured event stream.
- `omp --mode rpc`: long-lived language-neutral process protocol.
- `omp acp`: standard editor/client agent protocol.
- SDK: in-process Bun/TypeScript integration with direct events/state/tool wiring.

See `integration.md`.
