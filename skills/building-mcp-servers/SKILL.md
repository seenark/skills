---
name: building-mcp-servers
description: "Build or rework a remote MCP server (Streamable HTTP, Bearer or OAuth) so users' AI agents can work inside a platform: tool table, token budget, auth and scopes, read_skill guides, tests, and wiring clients (Claude Code, omp, claude.ai, Cursor, Orca). Use when adding an MCP server to a project, shrinking or splitting its tools, adding scopes or OAuth to /mcp, adding read_skill or instructions, or connecting an MCP server to a client."
---

# Building MCP servers

Distilled from real MCP builds: a TypeScript/Elysia Factory server (Bearer tokens, `read_skill`, `/mcp-read`), a Rust runner-coaching server (OAuth, CIMD, modern-only protocol), a TypeScript form-builder server (Better Auth OAuth), and a Bun stdio server over SQLite.

## Defaults

- Remote server over Streamable HTTP. stdio only for a local single-user tool: web and mobile clients cannot load it.
- MCP, not a CLI, when users are not developers or their agents have no shell.
- Tools shaped by the user's jobs, 5-15 of them. One endpoint per tool is the failure this skill exists to prevent.
- Fix token bloat on the server: you do not control the client.
- Call the existing service layer. Business logic lives once.
- Read the current spec at modelcontextprotocol.io and the official SDK's current docs before the first line of code: the spec changed in 2026 ([`references/protocol-and-auth.md`](references/protocol-and-auth.md)).

## Phases

Stop for the user's approval at the end of each phase. Language of the user's chat; tool text in English.

### 1. Interview

Search the repo first; ask only what it cannot answer. Done when all eight have an answer, and the user has confirmed the job list in 2:

1. What the platform does; who uses it (developers or not).
2. **The 5-15 jobs users do most.** The tool surface is built from this.
3. Existing API: OpenAPI spec? How many endpoints? (Hundreds of endpoints: search + execute pattern, e.g. Cloudflare Code Mode, with a sandbox and per-operation permission. Otherwise workflow tools.)
4. Existing auth: does it already speak OAuth? Reuse it; write no second login.
5. Stack and deploy target.
6. Dangerous actions (delete, money, messaging on the user's behalf): separate scope or confirm step.
7. Multi-tenant: how data is separated; every lookup filters by it.
8. Rate limits and quotas.

### 2. Tool table

Present a table: tool, job, input, output, scope, annotations, estimated tokens. Never skip this phase. Done when the user approves the table, every job maps to a tool, every tool maps to a job, and the estimated total fits the budget (target 5,000 tokens, ceiling 10,000; measure, do not guess). Rules: [`references/tool-design.md`](references/tool-design.md).

### 3. Build

Read-only tools first; writes after those are stable. Server skeleton and error mapping: [`references/typescript-server.md`](references/typescript-server.md). `instructions` and `read_skill`: [`references/tool-design.md`](references/tool-design.md). Done when each tool has a test through a real MCP client against the HTTP endpoint (not by calling handlers directly).

### 4. Auth and scopes

A security-literate human reviews this phase. Done when an unauthenticated call gets 401 with a challenge, a wrong-scope call is refused, `tools/list` shows only what the token may call, and cross-tenant ids return not-found. Details: [`references/protocol-and-auth.md`](references/protocol-and-auth.md).

### 5. Verify and connect

Done when all of this ran after the last change:

- Tool tests green, plus the token-budget test ([`references/tool-design.md`](references/tool-design.md#budget-test)).
- MCP Inspector (`npx @modelcontextprotocol/inspector`) lists and calls the tools.
- A real client call works end to end: [`references/connect-clients.md`](references/connect-clients.md).
- Report real `tools/list` token count, before and after when reworking.
- README section: how to connect from each client the users have.

## Rework of an existing server

Measure first: tool count, `tools/list` tokens (largest five), annotations present, output sizes, scopes. Then run phases 2-5 against the measurements. Replace the old surface in one cut; two surfaces side by side make agents choose between them.
