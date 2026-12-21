# Seenark Skills

Curated agent skills for the open skills ecosystem.

<!-- agent-list:start -->
Supports **OpenCode**, **Claude Code**, **Codex**, **Cursor**, and [50 more](#supported-agents).
<!-- agent-list:end -->

This repository currently ships these active skills:

| Skill | Best for |
|-------|----------|
| [complete-guide-course-builder](./skills/complete-guide-course-builder/) | Converting any GitHub open-source repository into a full Thai Complete Guide course with repository analysis, complete lessons, exercises, solutions, AI prompts, and branch checkpoints |
| [monthly-git-work-report](./skills/monthly-git-work-report/) | Creating monthly Git work reports grouped by person and day, with commit-backed summaries and estimated hours and overtime. |
| [surrealdb-typescript](./skills/surrealdb-typescript/) | Building or reviewing TypeScript/JavaScript code that uses the SurrealDB v2 SDK |
| [building-mcp-servers](./skills/building-mcp-servers/) | Building or reworking a remote MCP server: tool table, token budget, auth and scopes, `read_skill` guides, tests, and client wiring |
| [rebuild-to-learn](./skills/rebuild-to-learn/) | Turning a repository into a stateful, hands-on learning course |
| [lesson-generator](./skills/lesson-generator/) | Generating pinned, self-contained Obsidian source-code courses |
| [youtube-transcript-reconstruction](./skills/youtube-transcript-reconstruction/) | Reconstructing YouTube transcripts from captions and independent local Whisper evidence |
| [meeting-recording-extract](./skills/meeting-recording-extract/) | Turning a long meeting or screen recording into a timestamped transcript and deduplicated screen frames an agent can read |

## Install from this Repository

```bash
npx skills add seenark/skills
```

### Source Formats

```bash
# GitHub shorthand (owner/repo)
npx skills add seenark/skills

# Full GitHub URL
npx skills add https://github.com/seenark/skills

# Direct path to a single skill in this repo
npx skills add https://github.com/seenark/skills/tree/main/skills/surrealdb-typescript

# Local path
npx skills add ./my-agent-skills
```

### Options

| Option                    | Description                                                                                                                                        |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-g, --global`            | Install to user directory instead of project                                                                                                       |
| `-a, --agent <agents...>` | <!-- agent-names:start -->Target specific agents (e.g., `claude-code`, `opencode`). See [Supported Agents](#supported-agents)<!-- agent-names:end --> |
| `-s, --skill <skills...>` | Install specific skills by name (use `'*'` for all skills)                                                                                         |
| `-l, --list`              | List available skills without installing                                                                                                            |
| `--copy`                  | Copy files instead of symlinking to agent directories                                                                                              |
| `-y, --yes`               | Skip all confirmation prompts                                                                                                                      |
| `--all`                   | Install all skills to all agents without prompts                                                                                                   |

### Examples

```bash
# List skills in this repository
npx skills add seenark/skills --list

# Install the Complete Guide course builder skill
npx skills add seenark/skills --skill complete-guide-course-builder

# Install the SurrealDB TypeScript skill
npx skills add seenark/skills --skill surrealdb-typescript

# Install to specific agents
npx skills add seenark/skills -a claude-code -a opencode

# Non-interactive installation (CI/CD friendly)
npx skills add seenark/skills --skill surrealdb-typescript -g -a claude-code -y

# Install all skills from this repo to all agents
npx skills add seenark/skills --all
```

## Available Skills

| Skill | Description |
|-------|-------------|
| [complete-guide-course-builder](./skills/complete-guide-course-builder/) | Converts a GitHub open-source repository into a full Thai Complete Guide course with repository analysis, module planning, complete lesson files, exercises, solutions, common mistakes, AI coding prompts, branch checkpoints, testing, production, and deployment guidance |
| [monthly-git-work-report](./skills/monthly-git-work-report/) | Creating monthly Git work reports grouped by person and day, with commit-backed summaries and estimated hours and overtime. |
| [surrealdb-typescript](./skills/surrealdb-typescript/) | Comprehensive type-safe guide for the SurrealDB v2 TypeScript SDK: connection management, CRUD query builders, expression helpers, parameterized queries, transactions, live queries, value types, and full-stack patterns |
| [building-mcp-servers](./skills/building-mcp-servers/) | Phased guide for building a remote MCP server (Streamable HTTP, Bearer or OAuth): job-based tool surface, token budget tests, scopes, `read_skill` skills with reference tests, and connecting Claude Code, omp, claude.ai and Orca |
| [rebuild-to-learn](./skills/rebuild-to-learn/) | Stateful repository-learning workflow that teaches by rebuilding simplified mechanisms first, then comparing them against production code while recording demonstrated understanding |
| [lesson-generator](./skills/lesson-generator/) | Generates pinned-version Obsidian Markdown source-code courses with plan confirmation, 15-section lessons, runnable exercises, self-check tables, anti-patterns, mini projects, support docs, and acceptance validation |
| [youtube-transcript-reconstruction](./skills/youtube-transcript-reconstruction/) | Provenance-preserving YouTube caption/Whisper reconstruction with deterministic alignment, semantic reconciliation, and a fail-closed quality gate |

## Installation Scope

| Scope       | Flag      | Location            | Use Case                                      |
| ----------- | --------- | ------------------- | --------------------------------------------- |
| **Project** | (default) | `./<agent>/skills/` | Committed with your project, shared with team |
| **Global**  | `-g`      | `~/<agent>/skills/` | Available across all projects                 |

### Installation Methods

When installing interactively, you can choose:

| Method                    | Description                                                                                 |
| ------------------------- | ------------------------------------------------------------------------------------------- |
| **Symlink** (Recommended) | Creates symlinks from each agent to a canonical copy. Single source of truth, easy updates. |
| **Copy**                  | Creates independent copies for each agent. Use when symlinks aren't supported.              |

## Other Commands

| Command                      | Description                                   |
| ---------------------------- | --------------------------------------------- |
| `npx skills list`            | List installed skills (alias: `ls`)           |
| `npx skills find [query]`    | Search for skills interactively or by keyword |
| `npx skills remove [skills]` | Remove installed skills from agents           |
| `npx skills update [skills]` | Update installed skills to latest versions    |
| `npx skills init [name]`     | Create a new SKILL.md template                |

## What are Agent Skills?

Agent skills are reusable instruction sets that extend your coding agent's capabilities. They're defined in `SKILL.md`
files with YAML frontmatter containing a `name` and `description`.

Skills let agents perform specialized tasks like:

- Type-safe database operations with SurrealDB
- Generating release notes from git history
- Creating PRs following your team's conventions
- Integrating with external tools (Linear, Notion, etc.)

Discover skills at **[skills.sh](https://skills.sh)**

## Supported Agents

Skills can be installed to any of these agents:

<!-- supported-agents:start -->
| Agent | `--agent` | Project Path | Global Path |
|-------|-----------|--------------|-------------|
| AiderDesk | `aider-desk` | `.aider-desk/skills/` | `~/.aider-desk/skills/` |
| Amp, Kimi Code CLI, Replit, Universal | `amp`, `kimi-cli`, `replit`, `universal` | `.agents/skills/` | `~/.config/agents/skills/` |
| Antigravity | `antigravity` | `.agents/skills/` | `~/.gemini/antigravity/skills/` |
| Augment | `augment` | `.augment/skills/` | `~/.augment/skills/` |
| IBM Bob | `bob` | `.bob/skills/` | `~/.bob/skills/` |
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` |
| OpenClaw | `openclaw` | `skills/` | `~/.openclaw/skills/` |
| Cline, Dexto, Warp | `cline`, `dexto`, `warp` | `.agents/skills/` | `~/.agents/skills/` |
| CodeArts Agent | `codearts-agent` | `.codeartsdoer/skills/` | `~/.codeartsdoer/skills/` |
| CodeBuddy | `codebuddy` | `.codebuddy/skills/` | `~/.codebuddy/skills/` |
| Codemaker | `codemaker` | `.codemaker/skills/` | `~/.codemaker/skills/` |
| Code Studio | `codestudio` | `.codestudio/skills/` | `~/.codestudio/skills/` |
| Codex | `codex` | `.agents/skills/` | `~/.codex/skills/` |
| Command Code | `command-code` | `.commandcode/skills/` | `~/.commandcode/skills/` |
| Continue | `continue` | `.continue/skills/` | `~/.continue/skills/` |
| Cortex Code | `cortex` | `.cortex/skills/` | `~/.snowflake/cortex/skills/` |
| Crush | `crush` | `.crush/skills/` | `~/.config/crush/skills/` |
| Cursor | `cursor` | `.agents/skills/` | `~/.cursor/skills/` |
| Deep Agents | `deepagents` | `.agents/skills/` | `~/.deepagents/agent/skills/` |
| Devin for Terminal | `devin` | `.devin/skills/` | `~/.config/devin/skills/` |
| Droid | `droid` | `.factory/skills/` | `~/.factory/skills/` |
| Firebender | `firebender` | `.agents/skills/` | `~/.firebender/skills/` |
| ForgeCode | `forgecode` | `.forge/skills/` | `~/.forge/skills/` |
| Gemini CLI | `gemini-cli` | `.agents/skills/` | `~/.gemini/skills/` |
| GitHub Copilot | `github-copilot` | `.agents/skills/` | `~/.copilot/skills/` |
| Goose | `goose` | `.goose/skills/` | `~/.config/goose/skills/` |
| Junie | `junie` | `.junie/skills/` | `~/.junie/skills/` |
| iFlow CLI | `iflow-cli` | `.iflow/skills/` | `~/.iflow/skills/` |
| Kilo Code | `kilo` | `.kilocode/skills/` | `~/.kilocode/skills/` |
| Kiro CLI | `kiro-cli` | `.kiro/skills/` | `~/.kiro/skills/` |
| Kode | `kode` | `.kode/skills/` | `~/.kode/skills/` |
| MCPJam | `mcpjam` | `.mcpjam/skills/` | `~/.mcpjam/skills/` |
| Mistral Vibe | `mistral-vibe` | `.vibe/skills/` | `~/.vibe/skills/` |
| Mux | `mux` | `.mux/skills/` | `~/.mux/skills/` |
| OpenCode | `opencode` | `.agents/skills/` | `~/.config/opencode/skills/` |
| OpenHands | `openhands` | `.openhands/skills/` | `~/.openhands/skills/` |
| Pi | `pi` | `.pi/skills/` | `~/.pi/agent/skills/` |
| Qoder | `qoder` | `.qoder/skills/` | `~/.qoder/skills/` |
| Qwen Code | `qwen-code` | `.qwen/skills/` | `~/.qwen/skills/` |
| Rovo Dev | `rovodev` | `.rovodev/skills/` | `~/.rovodev/skills/` |
| Roo Code | `roo` | `.roo/skills/` | `~/.roo/skills/` |
| Tabnine CLI | `tabnine-cli` | `.tabnine/agent/skills/` | `~/.tabnine/agent/skills/` |
| Trae | `trae` | `.trae/skills/` | `~/.trae/skills/` |
| Trae CN | `trae-cn` | `.trae/skills/` | `~/.trae-cn/skills/` |
| Windsurf | `windsurf` | `.windsurf/skills/` | `~/.codeium/windsurf/skills/` |
| Zencoder | `zencoder` | `.zencoder/skills/` | `~/.zencoder/skills/` |
| Neovate | `neovate` | `.neovate/skills/` | `~/.neovate/skills/` |
| Pochi | `pochi` | `.pochi/skills/` | `~/.pochi/skills/` |
| AdaL | `adal` | `.adal/skills/` | `~/.adal/skills/` |
<!-- supported-agents:end -->

## Creating Skills

Skills are directories containing a `SKILL.md` file with YAML frontmatter:

```markdown
---
name: my-skill
description: What this skill does and when to use it
---

# My Skill

Instructions for the agent to follow when this skill is activated.
```

### Required Fields

- `name`: Unique identifier (lowercase, hyphens allowed)
- `description`: Brief explanation of what the skill does

### Skill Discovery

The CLI searches for skills in these locations within a repository:

<!-- skill-discovery:start -->
- Root directory (if it contains `SKILL.md`)
- `skills/`
- `skills/.curated/`
- `skills/.experimental/`
<!-- skill-discovery:end -->

## License

MIT
