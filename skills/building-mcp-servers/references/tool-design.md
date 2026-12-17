# Tool design

## Shape of the surface

- Tools follow jobs. Merge a family into one tool with `ops[]`: for a form builder 23 tools became about 11 (`edit_form` with atomic `ops[]` and one revision per call, `manage_tests`, `feedback`).
- Batch writes are all-or-nothing. An invalid op saves nothing and the error lists `{index, reason}`.
- Item-level refusal is the alternative for bulk edits where partial success is useful: result `{set, refused: [{index, reason}]}`.
- A `ref` on a creating op can be reused as an id later in the same batch, or say plainly that it cannot and tell the agent to create first, read ids, then send the second call.
- Always include a list/find tool. An agent that cannot list existing things cannot resume work.
- Destructive tools get `destructiveHint`; reads get `readOnlyHint`; idempotent and open-world hints where they apply.
- Nothing in MCP deletes the account, the tenant, or data the user cannot get back. Dangerous tools sit in their own scope or ask for `confirm`.

## Descriptions

- A description says when to use the tool and lists field facts only. Workflow sentences live once, in server `instructions` or a skill (`read_skill`).
- One fact, one place: a test can enforce that a term occurs in one tool description only.
- Loose input schema plus a pointer beats a giant union. Example: `ops[].item` as `object`, a `schema_help {topic}` tool, and an error that names the topic. One union in a schema cost 2,881 tokens on every connection; the loose form saved about 3,000.
- Write tools declare `strict` inputs (`z.strictObject`): a misplaced or misspelled key is an error naming the key, never a silently dropped field.

## Output

- Compact JSON, never pretty-printed.
- Default to an outline; full records on request by id.
- Writes return what changed, issues new or fixed, and counters. Not the whole document.
- Every list paginates (`limit` default low, `nextOffset`). Windows are refused, not silently truncated, when too wide: the error says the widest allowed.
- Hard cap on result text (40,000 characters in one server, 150,000 in another); over the cap is a tool error that says how to narrow.
- Errors tell the agent what to change. Domain errors map to `isError: true` with `{error, message}`; unexpected errors propagate.
- Money and progress numbers come from the server. Instruct the agent to quote them, never to compute them.
- Credentials never appear in results or logs.
- Identity comes from the token. No tool takes a user id.

## Server `instructions`

Sent once per connection, so every word counts (about 1,000 characters). Contents:

1. What the system is, in one line.
2. Precedence: the user's request in this chat > the rules in `instructions` > a skill > general advice. Hard rules ("never answer for a person", "never move a deadline") outrank a skill, so a badly written skill cannot override them.
3. The hard "never ... unless asked" rules.
4. One pointer: read the matching skill with `read_skill` before doing the work.

## Budget test

Fail the build when definitions grow. Estimate cheaply and conservatively: ASCII chars / 4 plus one token per non-ASCII char.

```ts
const BUDGET = 10_000;
const estimateTokens = (text: string) => {
  let ascii = 0, other = 0;
  for (const ch of text) ch.charCodeAt(0) < 128 ? ascii++ : other++;
  return Math.ceil(ascii / 4) + other;
};
test("tools/list stays under budget", async () => {
  const { tools } = await client.listTools();
  const total = estimateTokens(JSON.stringify(tools));
  if (total > BUDGET) throw new Error(`~${total} tokens; largest: ${/* top 5 by size */ ""}`);
});
```

For the report in phase 5 use a real tokenizer (tiktoken `o200k_base`); Claude's tokenizer counts about 10-25% more, so report as a lower bound. A character cap on `tools/list` (14,000) and on `instructions` (1,000-1,131) works as a cheap second guard. Also measure through `z.toJSONSchema` when the SDK hides the wire form.

## Skills behind `read_skill`

Long step-by-step guides do not belong in `instructions` or descriptions. Ship them as skills inside the server.

- One tool, `read_skill({handle, project?})`, first in `tools/list`. `handle` is an enum of the skills the token may read.
- The tool description lists `handle: when to use`, one line each, so the agent picks without a search call. Keep that description within a cap (600-1,200 characters).
- Skills are Markdown files in the repo, embedded in the binary or bundle, released with the app. Front matter: `when` (one line), `scope` (read|write). Reading returns the body without front matter.
- The list is filtered by the token's scope and by endpoint, like `tools/list`.
- Optional per-project addendum appended after the body (`project` argument), stored in the DB, never replacing the body.
- Not MCP prompts (user picks them, not the model) and not MCP resources (many clients never show them to the model). A tool is the only channel the model calls by itself in every client.
- Skill text in English, short (one server caps a skill at 4,000 characters).
- A test fails the build when a skill names a tool, parameter, enum value, or skill handle that does not exist, or when a read-scope skill names a write tool. It scans backtick spans: `tool.parameter` dotted form for parameters, bare names for tools and enums, kebab-case for handles. Wording changes still need human review.
- Files on disk match the index one to one (test).
