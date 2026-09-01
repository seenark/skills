# Programmatic integration

Choose the shallowest integration surface that satisfies the caller. Most coding agents should use `omp -p`; do not embed the SDK just to run one task.

## 1. Subprocess text mode: simplest

Use when a parent agent/process wants one delegated task and a final text result.

```bash
omp -p --no-session --cwd /path/to/repo --max-time 10m "<task>"
```

Benefits:

- smallest integration surface;
- normal OMP discovery/config applies;
- easy to invoke from any shell-capable agent;
- exits when the turn completes.

Risks:

- plain text requires the parent to interpret output;
- tool permissions/writes still depend on enabled tools and approval policy;
- session continuity requires explicit session strategy.

For read-only calls, narrow `--tools` explicitly.

## 2. Print mode + JSON events

Use:

```bash
omp -p --mode json --no-session "<task>"
```

Current OMP emits structured events rather than one guaranteed single JSON object. Treat stdout as a stream and parse according to the installed version.

Good for:

- collecting events/progress;
- automation that needs more structure than rendered text;
- capturing tool/model events without keeping a long-lived server.

If your application needs command/control during a session, move to RPC instead.

## 3. RPC mode

Start:

```bash
omp --mode rpc --no-session
```

Current RPC is a newline-delimited JSON protocol over stdio. OMP emits a ready frame, then consumes commands from stdin and writes responses/session events to stdout.

Use RPC when:

- the host is not Bun/TypeScript;
- process isolation is desirable;
- the host must prompt multiple times, abort, change settings/model, subscribe to lifecycle events, or provide host tools/URIs;
- a long-lived OMP process is preferable to repeated `omp -p` launches.

### Important transport rules

- Keep protocol stdout clean; treat it as machine transport.
- Parse one frame per line for the negotiated protocol.
- Current protocol advertises version/size capabilities in the ready frame and supports chunking for oversized frames in newer protocol versions.
- Do not assume `@file` CLI attachments work in RPC mode; upstream currently rejects them there. Use protocol mechanisms instead.
- Handle parse failures and process termination explicitly.

Do not reimplement the complete RPC schema from this skill. Use the installed/upstream `docs/rpc.md` and, where possible, OMP's bundled client implementation.

## 4. RPC UI mode

```bash
omp --mode rpc-ui
```

This adds extension UI events/requests on top of RPC. Use only if your host actually implements the UI request/response contract. A headless coding-agent caller normally wants plain `rpc` instead.

## 5. ACP

Start:

```bash
omp acp
# or
omp --mode acp
```

ACP is appropriate when an editor/client already speaks Agent Client Protocol and should own interactive agent driving, capabilities, tool I/O, and permissions.

Use ACP rather than OMP-specific RPC when interoperability with ACP-aware clients is the main requirement. Use OMP RPC when you need OMP-specific controls/events not represented by ACP.

## 6. Bun/TypeScript SDK

Package:

```bash
bun add @oh-my-pi/pi-coding-agent
```

Current upstream requires Bun 1.3.14+.

Minimal current pattern:

```ts
import { createAgentSession } from "@oh-my-pi/pi-coding-agent";

const { session, modelFallbackMessage } = await createAgentSession();

if (modelFallbackMessage) {
  process.stderr.write(`${modelFallbackMessage}\n`);
}

const unsubscribe = session.subscribe((event) => {
  if (
    event.type === "message_update" &&
    event.assistantMessageEvent.type === "text_delta"
  ) {
    process.stdout.write(event.assistantMessageEvent.delta);
  }
});

await session.prompt("Summarize this repository in 3 bullets.");
unsubscribe();
await session.dispose();
```

`createAgentSession()` currently auto-discovers defaults such as cwd, auth/model registry, settings, sessions, skills/rules/context, extensions, built-in tools, MCP, and LSP unless you override them.

Use SDK when you need:

- in-process event subscriptions;
- direct session state/control;
- explicit model/auth/session lifecycle ownership;
- custom tools/extension wiring;
- discovery helpers;
- ephemeral/in-memory worker sessions.

For request-scoped or test workers, current SDK supports an in-memory `SessionManager`:

```ts
import { createAgentSession, SessionManager } from "@oh-my-pi/pi-coding-agent";

const { session } = await createAgentSession({
  sessionManager: SessionManager.inMemory(),
});

await session.prompt("Inspect this repository and report its entry points.");
await session.dispose();
```

Use RPC rather than SDK when cross-language support or process isolation is more important than direct in-process access.

## 7. Discovering/loading skills from the SDK

Current SDK exports discovery helpers including `discoverSkills`. This means a custom OMP embedder can retain normal OMP skill discovery or explicitly filter/replace skills.

Do not accidentally disable all discovered skills in an embedder unless isolation is intended; repository-required instructions may live there.

## Integration decision

```text
Need one task? --------------------> omp -p
Need one task + structured events? -> omp -p --mode json
Need long-lived process control? ---> omp --mode rpc
Need ACP editor/client support? ----> omp acp
Need in-process Bun/TS internals? --> SDK
```

## Security contract for embedders

An embedder must still decide:

- what cwd/workspace is exposed;
- which OMP tools are enabled;
- how approvals/permissions are handled;
- whether MCP/extensions are discovered;
- how secrets/auth are supplied;
- whether sessions/memory persist;
- what output/logs may retain sensitive content;
- how process cancellation/timeouts are enforced.

Do not mistake protocol integration for sandboxing.
