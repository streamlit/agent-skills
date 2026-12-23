# Contributing

`streamlit/agent-skills` is an automated Git distribution mirror for the `developing-with-streamlit` meta-skill.

The meta-skill in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) is the **ground truth** for both the meta-skill and the bundled Streamlit skills.

## Where to file issues and contribute

- **Any issue with the Streamlit skills or meta-skill** → open an issue in [`streamlit/streamlit`](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml).
- **Changes to the meta-skill (`SKILL.md`, `scripts/discover.py`)** → open a PR against [`streamlit/streamlit`](https://github.com/streamlit/streamlit) targeting [`lib/streamlit/.agents/meta-skill/developing-with-streamlit/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/meta-skill/developing-with-streamlit). Once merged to `develop`, this mirror picks it up automatically.
- **New or updated Streamlit skill content** (dashboards, themes, layouts, custom components, etc.) → open a PR against [`streamlit/streamlit`](https://github.com/streamlit/streamlit) targeting [`lib/streamlit/.agents/skills/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/skills).
- **Mirror sync, release packaging, `skills.sh.json`, installer compatibility, or mirror documentation** → open an issue or PR in this repository.

Please do not submit hand-edited changes to `developing-with-streamlit/` in this repository — CI enforces exact parity with the upstream commit recorded in `upstream.json`.

## Running checks locally

```sh
python3 scripts/sync_upstream.py --check
uvx --from skills-ref agentskills validate developing-with-streamlit
npx --yes skills add . --list
python3 scripts/build_release.py --output-dir /tmp/release-check --verify
pytest tests/test_sync_and_release.py -v
```

See [AGENTS.md](AGENTS.md) for the full repository layout and workflow overview.
