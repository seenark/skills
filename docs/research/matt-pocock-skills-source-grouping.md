# Grouping Skills by Source in `npx skills ls -g`

## Finding

The `Mattpocock Skills` heading is not produced by `SKILL.md` frontmatter. It comes from a plugin manifest plus the global skills lock file:

1. Matt's repository declares `.claude-plugin/plugin.json` with `name: "mattpocock-skills"` and a `skills` array containing each skill directory.
2. The CLI discovers those manifest paths and attaches `pluginName` to each discovered skill.
3. A global install records `pluginName` in `~/.agents/.skill-lock.json`.
4. `npx skills ls -g` groups installed entries by `pluginName` and title-cases it for the heading, so `mattpocock-skills` becomes `Mattpocock Skills`.

This repository now uses the same mechanism with `name: "seenark-skills"`, which renders as `Seenark Skills` after a remote global install.

## Verified sources

- [Matt Pocock plugin manifest](https://raw.githubusercontent.com/mattpocock/skills/main/.claude-plugin/plugin.json) — declares `name: "mattpocock-skills"` and its skill paths.
- [Representative Matt skill](https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/tdd/SKILL.md) — uses ordinary `name` and `description` frontmatter; it has no source/group field.
- [CLI discovery](https://raw.githubusercontent.com/vercel-labs/skills/main/src/skills.ts) — requires string `name` and `description`, reads manifest skill paths, and assigns `pluginName`.
- [Plugin manifest reader](https://raw.githubusercontent.com/vercel-labs/skills/main/src/plugin-manifest.ts) — maps manifest `skills` paths to the manifest `name`.
- [Global install and lock persistence](https://raw.githubusercontent.com/vercel-labs/skills/main/src/add.ts) — writes `pluginName` into global lock entries.
- [Global lock schema](https://raw.githubusercontent.com/vercel-labs/skills/main/src/skill-lock.ts) — defines the global `.skill-lock.json` location and `pluginName` field.
- [Global list rendering](https://raw.githubusercontent.com/vercel-labs/skills/main/src/list.ts) — groups by `pluginName` and prints the source.
- [CLI source formats and commands](https://raw.githubusercontent.com/vercel-labs/skills/main/README.md) — documents GitHub sources, `-g`, and the `ls` alias.
- [Local-source handling](https://raw.githubusercontent.com/vercel-labs/skills/main/src/source-parser.ts) — local paths do not produce owner/repository attribution for the global lock.

## Operational consequence

A local path install can validate discovery but cannot create the repository source attribution needed for a grouped global listing. The repository must be available through a remote Git/GitHub source (or the lock must be manually seeded). After pushing this manifest, install with:

```bash
npx skills add seenark/skills --all -g -y
npx skills ls -g
```

Every repository `SKILL.md` already has the required string `name` and `description` fields; no frontmatter changes were necessary.
