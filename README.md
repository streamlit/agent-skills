# Agent Skills for Streamlit Development

Official Git distribution mirror for the **`developing-with-streamlit`** meta-skill (launcher), automatically synced from [`streamlit/streamlit`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/meta-skill/developing-with-streamlit).

> **Source of truth:** The meta-skill and bundled Streamlit reference skills live in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) — that repository is the ground truth. Please report any issues or improvements for the skills at [**streamlit/streamlit** (Docs / Skills issue form)](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml).

The launcher discovers the full Streamlit development instructions, references, and templates bundled inside each project's installed `streamlit` Python package (**1.57+**). Install it once and use it across projects pinned to different Streamlit releases — upgrading Streamlit automatically gives your coding agent the matching docs. For projects pinned below 1.57 or read-only questions without an environment, the launcher falls back to the online Streamlit docs (`https://docs.streamlit.io/llms.txt`).

## Quick install

Project scope is the default. Add `-g` for a single user-wide install across all projects, and `-a` / `--agent` to target specific coding agents.

```sh
# Install into the current project
npx skills add streamlit/agent-skills --skill developing-with-streamlit

# Install once globally for multiple agents on this machine
npx skills add streamlit/agent-skills --skill developing-with-streamlit -g \
  -a claude-code -a codex -a antigravity

# GitHub CLI equivalent for Codex
gh skill install streamlit/agent-skills developing-with-streamlit --agent codex --scope user
```

> **Already inside a Streamlit 1.58+ app environment?** You can also run `streamlit skills` (or `streamlit skills --yes` in scripts/CI) to link directly to the bundled skill from your local Streamlit installation — see the [Streamlit coding-agents guide](https://docs.streamlit.io/develop/concepts/ai-agents/coding-agents). Pick **one** installer per destination directory so installers don't overwrite each other.

> **Windows without symlink privileges:** Pass `--copy` to `npx skills add` for project-scoped installs.

## Supported agents

Let your installer pick the destination path — global paths can differ across clients and versions.

| Agent | `npx skills -a` | `gh skill install --agent` | Notes |
| --- | --- | --- | --- |
| Claude Code | `claude-code` | `claude-code` | Discovered in `.claude/skills/` (project) or `~/.claude/skills/` (user). Invoke with `/developing-with-streamlit`. |
| OpenAI Codex | `codex` | `codex` | Project installs land in `.agents/skills/`. Invoke with `$developing-with-streamlit`. |
| Google Antigravity App / IDE | `antigravity` | `antigravity2.0` (current app) or `antigravity` (legacy IDE path) | Shares `.agents/skills/` at project scope; current user path is `~/.gemini/config/skills/`. |
| Google Antigravity CLI | `antigravity-cli` | `antigravity-cli` | Uses CLI-specific user directories separately from the IDE. |
| Cursor | `cursor` | `cursor` | Supports both project and user scope. |
| GitHub Copilot / VS Code | `github-copilot` | `github-copilot` | Discovered automatically in workspaces. |
| Gemini CLI | `gemini-cli` | `gemini-cli` | Also supports the native `gemini skills install` command below. |
| OpenCode | `opencode` | `opencode` | Supports project and user installs via its `skill` tool. |
| Snowflake Cortex Code (CoCo) | `cortex` | `cortex` | Already ships Streamlit's skill built-in; ordinary CoCo users do not need a separate install. |

For additional clients (Cline, Amp, Pi, Roo Code, Windsurf, Zed, etc.), see the live registries for [`npx skills`](https://github.com/vercel-labs/skills/blob/main/docs/agents.md) and [`gh skill install`](https://cli.github.com/manual/gh_skill_install).

**Manual install:** Copy the entire `developing-with-streamlit/` directory (both `SKILL.md` and `scripts/discover.py`) into your agent's documented skills directory.

## Pinning, updating, and alternative installers

### Pin to an immutable mirror tag

Mirror release tags (such as `v1.1.0`) identify the **launcher** version; each project's installed `streamlit` package still determines the reference docs loaded at runtime.

```sh
npx skills add streamlit/agent-skills@v1.1.0 --skill developing-with-streamlit
gh skill install streamlit/agent-skills developing-with-streamlit@v1.1.0 --agent claude-code
```

### Update an unpinned install

```sh
npx skills update
gh skill update developing-with-streamlit
```

Explicit version pins are preserved until you update the pin intentionally.

### Reproducible project installs

- **With `skills-lock.json`:** Commit the generated `skills-lock.json` and restore with `npx skills install`.
- **With `package.json`:** Add `"skills": ["streamlit/agent-skills@developing-with-streamlit"]` to `package.json`, run `npx skills sync`, and commit the resulting lockfile.

### Native Gemini CLI and Library Skills

```sh
# Native Gemini CLI (workspace scope)
gemini skills install https://github.com/streamlit/agent-skills.git \
  --path developing-with-streamlit --scope workspace

# Discover skills directly from installed Python dependencies
uvx library-skills install --skill developing-with-streamlit --yes
```

## How this mirror stays up to date

The meta-skill in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) is the **ground truth**:

- **Meta-skill (launcher) source:** [`lib/streamlit/.agents/meta-skill/developing-with-streamlit/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/meta-skill/developing-with-streamlit)
- **Bundled skill content:** [`lib/streamlit/.agents/skills/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/skills)

An automated hourly workflow in this repository polls `streamlit/streamlit` (`develop`), validates the mirrored skill, and opens/updates a sync PR whenever the upstream meta-skill subtree changes. Exact source provenance (upstream ref, commit SHA, subtree SHA, and mirror version) is recorded in [`upstream.json`](upstream.json), and merging a sync PR automatically tags and publishes a GitHub Release with a deterministic `developing-with-streamlit.tar.gz` archive and Agent Skills Discovery `index.json`.

## Issues and contributing

- **Any issue with the Streamlit skills or meta-skill** → open an issue in [`streamlit/streamlit`](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml).
- **Changes to the meta-skill or bundled skill content** → open a PR against [`streamlit/streamlit`](https://github.com/streamlit/streamlit).
- **Mirror sync, packaging, installer compatibility, or release issues** → open an issue or PR in this repository.

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## Related resources

- [Streamlit for Coding Agents](https://streamlit.io/agents)
- [Streamlit Coding Agents Guide](https://docs.streamlit.io/develop/concepts/ai-agents/coding-agents)
- [Agent Skills Specification](https://agentskills.io/specification)
- [Streamlit Documentation](https://docs.streamlit.io)

## License

This project is licensed under the [Apache 2.0 License](LICENSE).
