# TypeScript server skeleton

Pattern from a Bun + Elysia server with `@modelcontextprotocol/sdk` ^1.32 and zod. Check the SDK's current docs first: a v2 split into `@modelcontextprotocol/server` and friends was published, and spec 2026-07-28 drops `initialize` and sessions ([`protocol-and-auth.md`](protocol-and-auth.md)).

## Stateless handler

One server and one transport per request. No session id, plain JSON replies.

```ts
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import { z } from "zod";

export async function handleMcp(deps: Deps, req: Request): Promise<Response> {
  const actor = await authenticate(deps, req.headers.get("authorization")); // see protocol-and-auth.md
  if (!actor) {
    return Response.json(
      { jsonrpc: "2.0", error: { code: -32001, message: "Unauthorized" }, id: null },
      { status: 401, headers: { "WWW-Authenticate": "Bearer" } }, // OAuth: add resource_metadata
    );
  }
  const server = new McpServer({ name: "my-server", version: "0.1.0" }, { instructions });
  for (const tool of toolsFor(actor)) {
    server.registerTool(
      tool.name,
      { description: tool.description, inputSchema: z.strictObject(tool.input), annotations: tool.annotations },
      async (args) => {
        try {
          const result = await tool.handler({ ...deps, actor }, args);
          const text = typeof result === "string" ? result : JSON.stringify(result);
          return { content: [{ type: "text" as const, text }] };
        } catch (e) {
          if (e instanceof DomainError) {
            return { isError: true, content: [{ type: "text" as const, text: JSON.stringify({ error: e.code, message: e.message }) }] };
          }
          throw e;
        }
      },
    );
  }
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
  await server.connect(transport);
  return transport.handleRequest(req);
}
```

Elysia route: pass the raw `Request` and skip body parsing, or the transport finds the body consumed.

```ts
.all("/mcp", ({ request }) => handleMcp(deps, request), { parse: "none" })
.all("/mcp-read", ({ request }) => handleMcp(deps, request, { readOnly: true }), { parse: "none" })
```

Keep the `/mcp` path out of any SPA fallback or static handler.

## Tool definition

One file per area; each tool is data plus a handler that calls the core service.

```ts
export type ToolDef<S extends z.ZodRawShape = z.ZodRawShape> = {
  name: string;
  description: string;            // when to use + field facts
  input: S;                       // zod raw shape
  handler: (ctx: Ctx, args: z.infer<z.ZodObject<S>>) => Promise<object | string>;
  writes?: boolean;               // hidden from read-scope endpoints
  annotations?: { readOnlyHint?: boolean; destructiveHint?: boolean };
};
export const defineTool = <S extends z.ZodRawShape>(d: ToolDef<S>): ToolDef => d as unknown as ToolDef;
```

Scope filtering: build the tool list per request from the token's scope (`readTools` vs `allTools`). A read-only endpoint (`/mcp-read`) lets a bot or a shared agent connect with no write surface at all, even when its token could write.

## Tests through a real client

Boot the app on an ephemeral port in a harness, connect an SDK `Client` with `StreamableHTTPClientTransport` and a bearer header, and call tools through it. Needed cases:

- `tools/list` order and scope filtering (`read_skill` first).
- Each tool's happy path and its `isError` path.
- Misplaced key is rejected and the error names the key.
- Unauthorized and wrong-scope requests.
- Budget test ([`tool-design.md`](tool-design.md#budget-test)).
- Skill reference test (names exist, read skills do not name write tools).

## Other stacks

- Rust: official SDK `rmcp`; the server in the sessions used it for modern-only 2026-07-28 with hand-written OAuth routes. Integration tests drive the HTTP router directly (`tests/mcp_http.rs`).
- stdio (local only): Bun, `@modelcontextprotocol/sdk`, `bun:sqlite`; test with `npx @modelcontextprotocol/inspector <command>`; register it with the client as a `command` server.
