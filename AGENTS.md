# AGENTS.md

This file provides guidance to AI coding agents (Claude Code, Cursor, Copilot, Codex, etc.) when working in this repository.

## Repository overview

`streamlit/agent-skills` is an automated Git distribution **mirror** for a single skill: `developing-with-streamlit`.

The meta-skill in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) is the **ground truth** — both the meta-skill and the full bundled Streamlit reference skills are authored, maintained, and tested upstream:

- **Meta-skill source (ground truth, mirrored here):** [`lib/streamlit/.agents/meta-skill/developing-with-streamlit/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/meta-skill/developing-with-streamlit)
- **Full bundled skill & references:** [`lib/streamlit/.agents/skills/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/skills)
- **Skill issues:** [Open an issue in `streamlit/streamlit`](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml)

**Do not hand-edit files under `developing-with-streamlit/`.** They are mirrored verbatim from `streamlit/streamlit:develop` by `scripts/sync_upstream.py` and verified in CI against `upstream.json`.

## Key files

- `developing-with-streamlit/` — Verbatim mirror of the upstream meta-skill (`SKILL.md`, `scripts/discover.py`, and any future companion files).
- `upstream.json` — Provenance record (source repository, ref, subtree path, exact commit SHA, Git subtree SHA, and `mirror_version`).
- `scripts/sync_upstream.py` — Pull-based sync script that polls `streamlit/streamlit:develop` on GitHub and updates `developing-with-streamlit/` + `upstream.json` only when the subtree bytes or file modes change.
- `scripts/build_release.py` — Validates `developing-with-streamlit/SKILL.md` frontmatter and builds deterministic `developing-with-streamlit.tar.gz`, v0.2.0 `index.json`, and Agent Plugins v1.1.0 `streamlit-plugin.zip` + unpacked plugin tree.
- `skills.sh.json` — Catalog configuration for `skills.sh` (hides retired template entries and redirects historical topic skill slugs to `developing-with-streamlit`).
- `.github/workflows/sync-upstream.yml` — Hourly scheduled + `workflow_dispatch` pull sync that validates changes and opens/updates a sync PR whenever the upstream meta-skill changes.
- `.github/workflows/release.yml` — Tags `v<mirror_version>`, builds/verifies deterministic assets (`developing-with-streamlit.tar.gz`, `index.json`, `streamlit-plugin.zip`), publishes the GitHub Release, and updates the dedicated `plugin` distribution branch when meta-skill updates merge to `main`.
- `.github/workflows/validate.yml` — Validates provenance parity, `skills-ref`, `gh skill publish --dry-run` (when available), `npx skills` discovery, deterministic release packaging, and mirror unit tests.
- `tests/test_sync_and_release.py` — Fast offline unit tests for mirror sync, release packaging, and `skills.sh.json`.

## Testing boundary

The meta-skill itself (`discover.py` environment detection, fallbacks, etc.) is tested in [`streamlit/streamlit`](https://github.com/streamlit/streamlit). Do **not** duplicate meta-skill unit or discovery tests here — only add tests in this repository for mirror-specific behavior (sync, release packaging, catalog config, or external installer compatibility that cannot be tested in `streamlit/streamlit`).

## Where changes belong

- **Meta-skill (`SKILL.md`, `scripts/discover.py`) or bundled skill content** → PR or [issue](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml) in [`streamlit/streamlit`](https://github.com/streamlit/streamlit). Changes merged to `develop` are picked up automatically by `.github/workflows/sync-upstream.yml`.
- **Mirror sync automation, release packaging, `skills.sh.json`, or installer docs** → PR or issue in this repository.

> **Note on GitHub Actions schedules:** GitHub disables `schedule` workflows after 60 days without commits. If the meta-skill goes >60 days without changing, re-enable `sync-upstream` or trigger it manually via `workflow_dispatch`.

## Local verification

```sh
# Verify developing-with-streamlit/ matches the upstream commit in upstream.json
python3 scripts/sync_upstream.py --check

# Validate skill format (via skills-ref)
uvx --from skills-ref agentskills validate developing-with-streamlit

# Smoke-test npx skills discovery
npx --yes skills add . --list

# Build and verify deterministic release assets
python3 scripts/build_release.py --output-dir /tmp/release-check --verify

# Run mirror sync and packaging unit tests
pytest tests/test_sync_and_release.py -v
```
