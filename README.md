# Agent Skills for Streamlit

Official agent skill (**`developing-with-streamlit`**) for building Streamlit apps with AI coding agents — including Claude Code, OpenAI Codex, Cursor, Gemini CLI, GitHub Copilot, Google Antigravity, and more.

This lightweight meta-skill automatically discovers the full, version-matched Streamlit instructions, references, and templates bundled inside your project's installed `streamlit` package (**1.57+**). Install it once and use it across projects pinned to different Streamlit versions — upgrading `streamlit` automatically gives your agent the matching docs. For older versions or projects without an environment, it falls back to the online Streamlit docs.

> **Source of truth:** The meta-skill and bundled Streamlit skills live in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) and are automatically mirrored here. Please report any issues or suggestions for the skills at [**streamlit/streamlit**](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml).

## Quick install

Project scope is the default. Add `-g` for a single user-wide install across all projects, and `-a` / `--agent` to target specific coding agents.

```sh
# Install into the current project
npx skills add streamlit/agent-skills --skill developing-with-streamlit

# Install once globally for multiple agents on this machine
npx skills add streamlit/agent-skills --skill developing-with-streamlit -g \
  -a claude-code -a codex -a gemini-cli -a antigravity

# GitHub CLI equivalent
gh skill install streamlit/agent-skills developing-with-streamlit --agent codex --scope user
```

> **Already inside a Streamlit 1.58+ project environment?** You can also run `streamlit skills` (or `streamlit skills --yes` in scripts/CI) to install directly from your local Streamlit package — see the [Streamlit coding-agents guide](https://docs.streamlit.io/develop/concepts/ai-agents/coding-agents). Pick **one** installer per destination directory so installers don't overwrite each other.

> **Windows without symlink privileges:** Pass `--copy` to `npx skills add` for project-scoped installs.

## Supported agents

Let your installer pick the destination path — global paths vary across clients and versions.

| Agent | `npx skills -a` | `gh skill install --agent` | Notes |
| --- | --- | --- | --- |
| Claude Code | `claude-code` | `claude-code` | Discovered in `.claude/skills/` (project) or `~/.claude/skills/` (user). Invoke with `/developing-with-streamlit`. |
| OpenAI Codex | `codex` | `codex` | Project installs land in `.agents/skills/`. Invoke with `$developing-with-streamlit`. |
| Gemini CLI | `gemini-cli` | `gemini-cli` | Also supports the native `gemini skills install` command below. |
| Google Antigravity App / IDE | `antigravity` | `antigravity2.0` (current app) or `antigravity` (legacy IDE path) | Shares `.agents/skills/` at project scope; current user path is `~/.gemini/config/skills/`. |
| Google Antigravity CLI | `antigravity-cli` | `antigravity-cli` | Uses CLI-specific user directories separately from the IDE. |
| Cursor | `cursor` | `cursor` | Supports both project and user scope. |
| GitHub Copilot / VS Code | `github-copilot` | `github-copilot` | Discovered automatically in workspaces. |
| OpenCode | `opencode` | `opencode` | Supports project and user installs via its `skill` tool. |
| Snowflake Cortex Code (CoCo) | `cortex` | `cortex` | Already ships Streamlit's skill built-in; no separate install needed. |

For additional clients (Cline, Amp, Pi, Roo Code, Windsurf, Zed, etc.), see the live registries for [`npx skills`](https://github.com/vercel-labs/skills/blob/main/docs/agents.md) and [`gh skill install`](https://cli.github.com/manual/gh_skill_install).

**Manual install:** Copy the entire `developing-with-streamlit/` directory (`SKILL.md` and `scripts/discover.py`) into your agent's skills directory.

## Pinning, updating, and alternative installers

### Pin to a release tag

Release tags (such as `v1.1.0`) pin the meta-skill version; each project's installed `streamlit` package still determines the reference docs loaded at runtime.

```sh
npx skills add streamlit/agent-skills@v1.1.0 --skill developing-with-streamlit
gh skill install streamlit/agent-skills developing-with-streamlit@v1.1.0 --agent claude-code
```

### Update an unpinned install

```sh
npx skills update
gh skill update developing-with-streamlit
```

### Reproducible project installs

- **With `skills-lock.json`:** Commit the generated `skills-lock.json` and restore with `npx skills install`.
- **With `package.json`:** Add `"skills": ["streamlit/agent-skills@developing-with-streamlit"]` to `package.json`, run `npx skills sync`, and commit the lockfile.

### Native Gemini CLI and Library Skills

```sh
# Native Gemini CLI (workspace scope)
gemini skills install https://github.com/streamlit/agent-skills.git \
  --path developing-with-streamlit --scope workspace

# Discover skills directly from installed Python dependencies
uvx library-skills install --skill developing-with-streamlit --yes
```

## Issues and contributing

The meta-skill and bundled Streamlit skills in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) are the ground truth and are automatically mirrored here:

- **Report a skill issue or suggest an improvement** → [open an issue in `streamlit/streamlit`](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml)
- **Contribute skill changes** → open a PR in [`streamlit/streamlit`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents)
- **Installer compatibility or mirror issues** → open an issue or PR in this repository (see [CONTRIBUTING.md](CONTRIBUTING.md))

## Related resources

- [Streamlit for Coding Agents](https://streamlit.io/agents)
- [Streamlit Coding Agents Guide](https://docs.streamlit.io/develop/concepts/ai-agents/coding-agents)
- [Agent Skills Specification](https://agentskills.io/specification)
- [Streamlit Documentation](https://docs.streamlit.io)

## License

This project is licensed under the [Apache 2.0 License](LICENSE).
