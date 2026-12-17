# Connecting clients

First check the server answers, from the same machine as the client, with the token:

```bash
curl -sS -X POST http://HOST:PORT/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
```

A 404 on every path means the wrong port: when a user names a port, probe it and the documented one, then use the one that answers `serverInfo`. Use the machine's LAN IP, not `localhost`, when the client runs elsewhere; the address changes when Wi-Fi changes, so say so.

## Claude Code

```bash
claude mcp add --transport http NAME https://host/mcp --header "Authorization: Bearer $TOKEN"
claude mcp remove NAME     # then add again to change the token
```

Codex CLI takes the same one-liner shape. claude.ai, desktop, mobile: add a custom connector with the `/mcp` URL; it signs in through OAuth.

## omp

Config files, project scope first:

- `.omp/mcp.json` in the project: this project only. Add it to `.gitignore` when it holds a token.
- `~/.omp/agent/mcp.json`: every project.
- `mcp.json` or `.mcp.json` at the project root: read by other tools too, lower priority.

```json
{
  "mcpServers": {
    "software-factory": {
      "type": "http",
      "url": "http://HOST:3000/mcp",
      "headers": { "Authorization": "Bearer ${SF_TOKEN}" },
      "enabled": true
    },
    "local-tool": { "command": "npx", "args": ["-y", "some-mcp-server"], "env": { "API_KEY": "${API_KEY}" } }
  }
}
```

`${VAR}` and `${VAR:-default}` expand from the environment. Put the token in the environment, not the file. After editing, run `/mcp reload` or open a new session. Session-only mount without a file: `o2ctl mcp mount NAME --url URL --header 'Authorization: Bearer ...'`. A stdio-only client reaches a remote server through `mcp-remote`.

Check done: the tools appear in a fresh session and one read call returns data. A file that parses is not proof.

## Orca bots

- Bot-level servers: `orca bot tools add <url>`, `connect <name>`, `rm <name>`, `--json`. HTTP servers keep keys and sign-in encrypted in Orca; command servers keep keys unencrypted.
- Host-level servers (Settings, MCP servers) are shared by all agents; a bot opts in. Same name: the bot's own wins. `/mcp` in a chat lists what the session has.
- Known issue seen: bot-level servers not injected into some ACP agents (CodeBuddy). Check per agent.

## Habits

- A token pasted into chat is leaked: tell the user to rotate it after setup.
- Never commit a config file holding a token. Prefer env references.
- Print the connect command in the product, next to the token the user just created, so nobody types it from memory.
- Publish a README section per client the users have, with the Inspector command for debugging.
