# Protocol and auth

## Protocol state (observed Dec 2026; verify before building)

The spec moved in 2026. Memory is stale; read modelcontextprotocol.io and the SDK changelog first. What the sessions found:

- Spec `2026-07-28`: no `initialize`, no session; every request carries its protocol version; clients call `server/discover` (instructions, capabilities) then `tools/list` and `tools/call`. Responses carry `ttlMs` and `cacheScope`. A request with an unsupported version gets an error naming the supported ones (`-32022 unsupported_protocol_version`).
- Dynamic Client Registration is deprecated in favour of Client ID Metadata Documents (CIMD).
- Scope step-up: a call outside the token's scopes returns 403 with `WWW-Authenticate: ... error="insufficient_scope"`. `tools/list` is filtered per scope.
- Do not advertise `offline_access` in protected-resource metadata.
- No server-side tool search exists. Size is cut with a static short list, short descriptions, scope filtering.
- claude.ai probe (2026-12-09): it sends `initialize` (`2025-11-25`) when adding a connector; on a 400 it continues with modern `server/discover`. A modern-only server worked. Claude Code and Codex CLI add a remote server with one command.
- The TypeScript SDK `@modelcontextprotocol/sdk` 1.x (stateless, `initialize`-era) still serves Bearer-token servers. Pick the SDK by the spec era you target and test with the clients your users have.

## Choosing auth

| Case | Auth |
|---|---|
| Internal agents and bots (nightly bots, a team's Claude Code) | Opaque Bearer tokens |
| Users connect claude.ai, desktop, mobile, ChatGPT connectors | OAuth 2.1 with PKCE (S256), resource-bound tokens |

Either way the MCP server is a resource server: it validates a token and its audience on every request and does not own the login. Reuse the platform's existing authorization server.

## Bearer tokens

- Format `prefix_<32 random bytes, base64url>`; the prefix makes leaks greppable.
- Store only the sha256 hash. Show the plaintext once, at creation.
- Fields: owner (person or bot), scope (`read` | `write`), name, `revokedAt`. Revoke by timestamp; every request checks it.
- The create-token dialog shows the ready-made connect command for the client ([`connect-clients.md`](connect-clients.md)).
- An optional header such as `x-factory-via` lets a person's token say which bot acts for them, for the audit trail.

## OAuth

Done when each line holds:

- Public protected-resource metadata at `/.well-known/oauth-protected-resource` (root and `/mcp` forms) and authorization-server metadata at `/.well-known/oauth-authorization-server`. The origin comes from one configured public-origin variable; unset means 503, never a host guessed from the request, because clients compare `resource` to the URL the user pasted, byte for byte.
- 401 carries `WWW-Authenticate: Bearer resource_metadata="...", scope="..."`. Every request needs a token, discover included, because clients start sign-in from the 401 of the first request.
- Authorization code: PKCE S256 only; challenge and `resource` stored with the code; both checked on exchange; code single-use and deleted even when the verifier is wrong. Access and refresh tokens store their `resource`; a mismatch is 401.
- Client registration: CIMD. Fetch only HTTPS port 443, `application/json`, size and time limits, no `client_secret` in the document, `client_id` equals the URL exactly, `redirect_uri` in the document and an allowlist (claude.ai's callback, loopback ignoring port). Negative-cache failures (60 s) and cap concurrent fetches (4). This is an SSRF surface: have a security reviewer read it, and unit-test the address filter directly (the one exception to HTTP-only tests, since addresses cannot be faked over HTTP).
- Legacy DCR, if still needed: public clients only, same redirect allowlist, expire unused registrations, rate limit per IP.
- Consent page names the client, the redirect host, and each scope with its own checkbox; the read scope is mandatory, the rest optional. Token gets only checked scopes. Describe in plain words what the client can do (for a non-developer audience, in their language) and what it cannot do (publish, pay).
- JWT path (Better Auth `oauthProvider`): verify issuer, audience (= MCP resource), `typ: at+jwt`, required `azp`, JWKS. Then one indexed lookup that the user still holds a consent or live refresh token for that client, so revocation takes effect on tokens already issued.
- Scopes by risk: read, write, then anything destructive or outward-facing. Publishing or payment stays in the web UI when it can.
- Rate limits: per token on `/mcp` (120 requests/minute was the chosen start), per IP on client registration (10/hour), per-action limits on expensive tools (one sync per 5 minutes per account).
- Tenant filter on every lookup, including ids supplied by the agent.
- Per-request cost of auth stays at one indexed query. Expired-record cleanup stays off the request path.

## Why not other channels

- WebMCP runs in a page the user has open; unusable from the mobile Claude app.
- A CLI needs a local agent with a shell; claude.ai has none.
- A Google-login remote MCP covers web, desktop and mobile with one auth.
