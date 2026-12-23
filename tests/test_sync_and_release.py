"""Unit tests for mirror sync, release packaging, plugin build, and catalog config.

Tests for the meta-skill itself (discover.py behavior, environment resolution,
fallback exit codes) live upstream in streamlit/streamlit. This suite only
tests behavior specific to this distribution mirror.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_release  # noqa: E402
import sync_upstream  # noqa: E402


# --- sync_upstream unit tests -----------------------------------------------


def test_parse_semver_and_bump_patch() -> None:
    assert sync_upstream.parse_semver("1.69.0") == (1, 69, 0)
    assert sync_upstream.bump_patch("1.1.0") == "1.1.1"
    assert sync_upstream.bump_patch("1.1.9") == "1.1.10"

    for invalid in ("1.2", "v1.2.3", "1.2.3rc1", "1.2.3.4", "latest"):
        with pytest.raises(ValueError):
            sync_upstream.parse_semver(invalid)


def test_determine_next_mirror_version() -> None:
    assert sync_upstream.determine_next_mirror_version(None, None) == "1.1.0"
    assert (
        sync_upstream.determine_next_mirror_version(
            {"mirror_version": "1.1.0"}, None
        )
        == "1.1.1"
    )
    assert (
        sync_upstream.determine_next_mirror_version(
            {"mirror_version": "1.1.0"}, "1.2.0"
        )
        == "1.2.0"
    )


def test_write_and_read_local_subtree_handles_adds_updates_and_deletes(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / "developing-with-streamlit"

    v1 = {
        "SKILL.md": sync_upstream.SyncedFile("SKILL.md", b"# v1\n", False),
        "scripts/discover.py": sync_upstream.SyncedFile(
            "scripts/discover.py", b"#!/usr/bin/env python3\nprint(1)\n", True
        ),
        "old/stale.txt": sync_upstream.SyncedFile(
            "old/stale.txt", b"stale\n", False
        ),
    }
    sync_upstream.write_local_subtree(skill_dir, v1)
    assert sync_upstream.subtrees_equal(
        sync_upstream.read_local_subtree(skill_dir), v1
    )

    # Update one file, remove old/stale.txt, add companion file.
    v2 = {
        "SKILL.md": sync_upstream.SyncedFile("SKILL.md", b"# v2\n", False),
        "scripts/discover.py": sync_upstream.SyncedFile(
            "scripts/discover.py", b"#!/usr/bin/env python3\nprint(2)\n", False
        ),
        "agents/openai.yaml": sync_upstream.SyncedFile(
            "agents/openai.yaml", b"display_name: Streamlit\n", False
        ),
    }
    sync_upstream.write_local_subtree(skill_dir, v2)
    local_v2 = sync_upstream.read_local_subtree(skill_dir)
    assert sync_upstream.subtrees_equal(local_v2, v2)
    assert not (skill_dir / "old" / "stale.txt").exists()
    assert not (skill_dir / "old").exists()


def test_sync_main_is_noop_when_subtree_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill_dir = tmp_path / "developing-with-streamlit"
    meta_file = tmp_path / "upstream.json"
    files = {
        "SKILL.md": sync_upstream.SyncedFile("SKILL.md", b"# same\n", False),
        "scripts/discover.py": sync_upstream.SyncedFile(
            "scripts/discover.py", b"print('ok')\n", False
        ),
    }
    resolved_old = sync_upstream.ResolvedUpstream(
        ref="develop",
        commit="a" * 40,
        subtree_sha="b" * 40,
        files=files,
    )
    sync_upstream.write_local_subtree(skill_dir, files)
    sync_upstream.write_upstream_metadata(
        meta_file, resolved=resolved_old, mirror_version="1.1.0"
    )
    before_meta = meta_file.read_text(encoding="utf-8")

    # Simulate a newer develop commit whose launcher bytes did NOT change.
    resolved_new = sync_upstream.ResolvedUpstream(
        ref="develop",
        commit="c" * 40,
        subtree_sha="b" * 40,
        files=files,
    )
    monkeypatch.setattr(sync_upstream, "resolve_upstream", lambda ref: resolved_new)

    gh_out = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))

    rc = sync_upstream.main(
        ["--skill-dir", str(skill_dir), "--metadata-file", str(meta_file)]
    )
    assert rc == 0
    assert meta_file.read_text(encoding="utf-8") == before_meta
    assert "changed=false" in gh_out.read_text(encoding="utf-8")


def test_sync_main_updates_files_and_bumps_version_on_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skill_dir = tmp_path / "developing-with-streamlit"
    meta_file = tmp_path / "upstream.json"
    old_files = {"SKILL.md": sync_upstream.SyncedFile("SKILL.md", b"# v1\n", False)}
    new_files = {"SKILL.md": sync_upstream.SyncedFile("SKILL.md", b"# v2\n", False)}

    sync_upstream.write_local_subtree(skill_dir, old_files)
    sync_upstream.write_upstream_metadata(
        meta_file,
        resolved=sync_upstream.ResolvedUpstream(
            ref="develop",
            commit="a" * 40,
            subtree_sha="b" * 40,
            files=old_files,
        ),
        mirror_version="1.1.0",
    )

    monkeypatch.setattr(
        sync_upstream,
        "resolve_upstream",
        lambda ref: sync_upstream.ResolvedUpstream(
            ref=ref,
            commit="c" * 40,
            subtree_sha="d" * 40,
            files=new_files,
        ),
    )

    gh_out = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))

    rc = sync_upstream.main(
        ["--skill-dir", str(skill_dir), "--metadata-file", str(meta_file)]
    )
    assert rc == 0
    assert (skill_dir / "SKILL.md").read_bytes() == b"# v2\n"
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    assert meta["mirror_version"] == "1.1.1"
    assert meta["commit"] == "c" * 40
    out_text = gh_out.read_text(encoding="utf-8")
    assert "changed=true" in out_text
    assert f"prev_commit={'a' * 40}" in out_text
    assert "mirror_tag=v1.1.1" in out_text


# --- build_release unit tests -----------------------------------------------


def test_parse_frontmatter_handles_quoted_and_block_scalars() -> None:
    quoted = (
        "---\n"
        "name: developing-with-streamlit\n"
        'description: "Hello \\"world\\" — Streamlit"\n'
        "metadata:\n"
        "  author: streamlit\n"
        "---\n\n# Body\n"
    )
    fields = build_release.parse_frontmatter(quoted)
    assert fields["name"] == "developing-with-streamlit"
    assert fields["description"] == 'Hello "world" — Streamlit'

    folded = (
        "---\n"
        "name: developing-with-streamlit\n"
        "description: >-\n"
        "  Line one\n"
        "  line two.\n"
        "---\n"
    )
    assert (
        build_release.parse_frontmatter(folded)["description"]
        == "Line one line two."
    )


def test_build_release_and_plugin_are_deterministic_and_verify(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / "developing-with-streamlit"
    (skill_dir / "scripts").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: developing-with-streamlit\n"
        'description: "Discover bundled Streamlit skills."\n'
        "---\n\n# Skill\n",
        encoding="utf-8",
    )
    script = skill_dir / "scripts" / "discover.py"
    script.write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")
    if os.name != "nt":
        script.chmod(0o755)

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    plug1 = tmp_path / "plug1"
    plug2 = tmp_path / "plug2"

    for out, plug in ((out1, plug1), (out2, plug2)):
        rc = build_release.main(
            [
                "--tag",
                "v1.1.0",
                "--skill-dir",
                str(skill_dir),
                "--output-dir",
                str(out),
                "--plugin-dir",
                str(plug),
                "--verify",
            ]
        )
        assert rc == 0

    tar1 = (out1 / build_release.ARCHIVE_FILENAME).read_bytes()
    tar2 = (out2 / build_release.ARCHIVE_FILENAME).read_bytes()
    assert tar1 == tar2

    zip1 = (out1 / build_release.PLUGIN_ZIP_FILENAME).read_bytes()
    zip2 = (out2 / build_release.PLUGIN_ZIP_FILENAME).read_bytes()
    assert zip1 == zip2

    index = json.loads(
        (out1 / build_release.INDEX_FILENAME).read_text(encoding="utf-8")
    )
    assert index["$schema"] == build_release.DISCOVERY_SCHEMA_URL
    entry = index["skills"][0]
    assert entry["name"] == "developing-with-streamlit"
    assert entry["type"] == "archive"
    assert entry["description"] == "Discover bundled Streamlit skills."
    assert (
        entry["url"]
        == "https://github.com/streamlit/agent-skills/releases/download/v1.1.0/developing-with-streamlit.tar.gz"
    )
    assert entry["digest"] == f"sha256:{hashlib.sha256(tar1).hexdigest()}"

    with tarfile.open(out1 / build_release.ARCHIVE_FILENAME, "r:gz") as tar:
        names = tar.getnames()
        assert "SKILL.md" in names
        assert "scripts/discover.py" in names
        disc_info = tar.getmember("scripts/discover.py")
        assert bool(disc_info.mode & stat.S_IXUSR)
        assert disc_info.mtime == 0
        assert disc_info.uid == 0
        assert disc_info.gid == 0

    # Verify Agent Plugins 1.1.0 layout inside both the ZIP and unpacked plugin dir.
    with zipfile.ZipFile(out1 / build_release.PLUGIN_ZIP_FILENAME, "r") as zf:
        znames = set(zf.namelist())
        assert "plugin.json" in znames
        assert ".claude-plugin/plugin.json" in znames
        assert "skills/developing-with-streamlit/SKILL.md" in znames
        assert "skills/developing-with-streamlit/scripts/discover.py" in znames
        assert "skills/developing-with-streamlit/agents/openai.yaml" in znames
        openai_yaml = zf.read(
            "skills/developing-with-streamlit/agents/openai.yaml"
        ).decode("utf-8")
        assert 'display_name: "Developing with Streamlit"' in openai_yaml
        assert "$developing-with-streamlit" in openai_yaml
        root_manifest = json.loads(zf.read("plugin.json").decode("utf-8"))
        assert root_manifest["$schema"] == build_release.AGENT_PLUGINS_SCHEMA_URL
        assert set(root_manifest.keys()) <= build_release.AGENT_PLUGINS_ALLOWED_KEYS
        assert root_manifest["name"] == "streamlit"
        assert root_manifest["version"] == "1.1.0"
        assert "com.openai" in root_manifest["extensions"]

    assert (plug1 / "plugin.json").is_file()
    assert (plug1 / ".claude-plugin" / "plugin.json").is_file()
    assert (plug1 / "skills" / "developing-with-streamlit" / "SKILL.md").is_file()


def test_real_repo_skill_and_catalog_config(tmp_path: Path) -> None:
    rc = build_release.main(
        [
            "--skill-dir",
            str(REPO_ROOT / "developing-with-streamlit"),
            "--upstream-json",
            str(REPO_ROOT / "upstream.json"),
            "--output-dir",
            str(tmp_path / "dist"),
            "--plugin-dir",
            str(tmp_path / "plugin"),
            "--verify",
        ]
    )
    assert rc == 0

    catalog = json.loads(
        (REPO_ROOT / "skills.sh.json").read_text(encoding="utf-8")
    )
    assert catalog["$schema"] == "https://skills.sh/schemas/skills.sh.schema.json"
    assert "template-skill" in catalog["hidden"]
    assert catalog["redirects"]
    assert set(catalog["redirects"].values()) == {"developing-with-streamlit"}
