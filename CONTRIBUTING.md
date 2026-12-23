# Contributing

`streamlit/agent-skills` is an automated Git distribution mirror for the `developing-with-streamlit` meta-skill.

The meta-skill in [`streamlit/streamlit`](https://github.com/streamlit/streamlit) is the **ground truth** for both the meta-skill and the bundled Streamlit skills.

## Reporting issues

- **Any issue or suggestion for the Streamlit skills or meta-skill** → [open an issue in `streamlit/streamlit`](https://github.com/streamlit/streamlit/issues/new?template=docs_improvement.yml).
- **Installer compatibility, packaging, or mirror issues** → [open an issue in this repository](https://github.com/streamlit/agent-skills/issues/new).

## Maintainer checks

Do not hand-edit `developing-with-streamlit/` in this repository — make meta-skill changes in `streamlit/streamlit` under [`lib/streamlit/.agents/meta-skill/developing-with-streamlit/`](https://github.com/streamlit/streamlit/tree/develop/lib/streamlit/.agents/meta-skill/developing-with-streamlit) and let the automated sync pick them up. CI enforces exact parity with `upstream.json`.

```sh
python3 scripts/sync_upstream.py --check
uvx --from skills-ref agentskills validate developing-with-streamlit
npx --yes skills add . --list
python3 scripts/build_release.py --output-dir /tmp/release-check --verify
pytest tests/test_sync_and_release.py -v
```

See [AGENTS.md](AGENTS.md) for the full repository layout and workflow overview.
