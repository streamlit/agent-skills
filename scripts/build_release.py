#!/usr/bin/env python3
"""Build deterministic release assets for the developing-with-streamlit mirror.

Generates three assets in the output directory from the checked-out skill folder:
  1. developing-with-streamlit.tar.gz — deterministic tar.gz with SKILL.md at root
  2. index.json — Agent Skills Discovery v0.2.0 index referencing the archive
  3. streamlit-plugin.zip — deterministic Agent Plugins 1.1.0 portable plugin
     bundle (root plugin.json + .claude-plugin/plugin.json + skills/...)

Optionally writes the unpacked plugin directory tree with --plugin-dir so CI can
publish it to the dedicated `plugin` distribution branch.

Pure Python stdlib so it runs in any Python 3.10+ environment with no installs.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL_DIR = REPO_ROOT / "developing-with-streamlit"
DEFAULT_UPSTREAM_JSON = REPO_ROOT / "upstream.json"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "dist"
DEFAULT_REPO = "streamlit/agent-skills"

DISCOVERY_SCHEMA_URL = (
    "https://schemas.agentskills.io/discovery/0.2.0/schema.json"
)
AGENT_PLUGINS_SCHEMA_URL = (
    "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json"
)
AGENT_PLUGINS_ALLOWED_KEYS = frozenset(
    {
        "$schema",
        "name",
        "displayName",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "privacyPolicyUrl",
        "termsOfServiceUrl",
        "keywords",
        "extensions",
    }
)

ARCHIVE_FILENAME = "developing-with-streamlit.tar.gz"
INDEX_FILENAME = "index.json"
PLUGIN_ZIP_FILENAME = "streamlit-plugin.zip"
PLUGIN_NAME = "streamlit"

DEFAULT_OPENAI_SKILL_YAML = (
    "interface:\n"
    '  display_name: "Developing with Streamlit"\n'
    '  short_description: "Build Streamlit apps with version-matched docs"\n'
    '  brand_color: "#FF4B4B"\n'
    '  default_prompt: "Use $developing-with-streamlit to build or improve my Streamlit app."\n'
)

_IGNORED_NAMES = {".DS_Store", "__pycache__"}
_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_XML_TAG_RE = re.compile(r"<[^>]+>")


def parse_frontmatter(skill_md_text: str) -> dict[str, str]:
    """Parse top-level scalar fields from SKILL.md YAML frontmatter."""
    lines = skill_md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md is missing opening YAML frontmatter '---'.")

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("SKILL.md is missing closing YAML frontmatter '---'.")

    fm_lines = lines[1:end_idx]
    fields: dict[str, str] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        # Skip blanks, comments, and indented nested mapping lines.
        if not line.strip() or line.lstrip().startswith("#") or line[0].isspace():
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, raw_value = line.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()

        # Handle YAML block scalars (|, |-, >, >-).
        if raw_value in {"|", "|-", "|+", ">", ">-", ">+"}:
            block_lines: list[str] = []
            i += 1
            while i < len(fm_lines) and (
                not fm_lines[i].strip() or fm_lines[i][0].isspace()
            ):
                block_lines.append(fm_lines[i])
                i += 1
            non_empty = [ln for ln in block_lines if ln.strip()]
            indent = (
                min(len(ln) - len(ln.lstrip()) for ln in non_empty)
                if non_empty
                else 0
            )
            stripped = [
                ln[indent:] if len(ln) >= indent else "" for ln in block_lines
            ]
            if raw_value.startswith(">"):
                value = " ".join(ln.strip() for ln in stripped if ln.strip())
            else:
                value = "\n".join(stripped).strip()
            fields[key] = value
            continue

        if raw_value.startswith('"') and raw_value.endswith('"') and len(raw_value) >= 2:
            fields[key] = json.loads(raw_value)
        elif raw_value.startswith("'") and raw_value.endswith("'") and len(raw_value) >= 2:
            fields[key] = raw_value[1:-1].replace("''", "'")
        else:
            fields[key] = raw_value
        i += 1

    return fields


def validate_skill_dir(skill_dir: Path) -> dict[str, str]:
    """Validate skill structure and frontmatter against Agent Skills rules."""
    if not skill_dir.is_dir():
        raise ValueError(f"Skill directory does not exist: {skill_dir}")

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        raise ValueError(f"Missing SKILL.md in {skill_dir}")

    fields = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    name = fields.get("name", "")
    description = fields.get("description", "")

    if not name:
        raise ValueError("SKILL.md frontmatter is missing 'name'.")
    if name != skill_dir.name:
        raise ValueError(
            f"Frontmatter name {name!r} does not match directory name {skill_dir.name!r}."
        )
    if len(name) > 64 or not _NAME_RE.match(name):
        raise ValueError(f"Invalid skill name {name!r}.")
    if not description:
        raise ValueError("SKILL.md frontmatter is missing 'description'.")
    if len(description) > 1024:
        raise ValueError(
            f"Skill description exceeds 1024 characters ({len(description)})."
        )
    if _XML_TAG_RE.search(name) or _XML_TAG_RE.search(description):
        raise ValueError("Frontmatter name/description must not contain XML tags.")

    return fields


def _collect_skill_entries(
    skill_dir: Path,
) -> tuple[list[str], list[tuple[str, Path]]]:
    """Return sorted relative directory paths and (rel_path, full_path) file tuples."""
    dirs: list[str] = []
    files: list[tuple[str, Path]] = []
    for root, dirnames, filenames in os.walk(skill_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORED_NAMES)
        root_path = Path(root)
        for dirname in dirnames:
            rel_dir = (root_path / dirname).relative_to(skill_dir).as_posix()
            dirs.append(rel_dir)
        for filename in sorted(filenames):
            if filename in _IGNORED_NAMES or filename.endswith(".pyc"):
                continue
            full_path = root_path / filename
            rel_file = full_path.relative_to(skill_dir).as_posix()
            files.append((rel_file, full_path))
    dirs.sort()
    files.sort(key=lambda item: item[0])
    return dirs, files


def _is_executable(path: Path, data: bytes) -> bool:
    if os.name != "nt":
        st = path.stat()
        return bool(st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    return data.startswith(b"#!")


def build_deterministic_tar_gz(skill_dir: Path, *, mtime: int = 0) -> bytes:
    """Create a byte-deterministic tar.gz containing the contents of skill_dir."""
    dirs, files = _collect_skill_entries(skill_dir)

    raw_buf = io.BytesIO()
    with gzip.GzipFile(
        filename="", mode="wb", fileobj=raw_buf, mtime=mtime, compresslevel=9
    ) as gz:
        with tarfile.open(
            fileobj=gz, mode="w", format=tarfile.GNU_FORMAT
        ) as tar:
            for rel_dir in dirs:
                info = tarfile.TarInfo(name=rel_dir)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mtime = mtime
                tar.addfile(info)

            for rel_file, full_path in files:
                data = full_path.read_bytes()
                info = tarfile.TarInfo(name=rel_file)
                info.type = tarfile.REGTYPE
                info.size = len(data)
                info.mode = 0o755 if _is_executable(full_path, data) else 0o644
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mtime = mtime
                tar.addfile(info, io.BytesIO(data))

    return raw_buf.getvalue()


def build_index_payload(
    *,
    name: str,
    description: str,
    repo: str,
    tag: str,
    archive_bytes: bytes,
) -> dict[str, object]:
    digest = hashlib.sha256(archive_bytes).hexdigest()
    return {
        "$schema": DISCOVERY_SCHEMA_URL,
        "skills": [
            {
                "name": name,
                "type": "archive",
                "description": description,
                "url": (
                    f"https://github.com/{repo}/releases/download/"
                    f"{tag}/{ARCHIVE_FILENAME}"
                ),
                "digest": f"sha256:{digest}",
            }
        ],
    }


def build_plugin_manifests(
    *,
    version: str,
    repo: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """Build (root Agent Plugins 1.1.0 manifest, Claude Code plugin manifest)."""
    description = (
        "Build Streamlit apps with version-matched guidance from your "
        "project's installed Streamlit package."
    )
    repo_url = f"https://github.com/{repo}"
    keywords = [
        "streamlit",
        "python",
        "dashboard",
        "data-apps",
        "agent-skills",
    ]

    portable_manifest: dict[str, object] = {
        "$schema": AGENT_PLUGINS_SCHEMA_URL,
        "name": PLUGIN_NAME,
        "displayName": "Streamlit",
        "version": version,
        "description": description,
        "author": {
            "name": "Streamlit",
            "url": "https://streamlit.io",
        },
        "homepage": "https://streamlit.io/agents",
        "repository": repo_url,
        "license": "Apache-2.0",
        "privacyPolicyUrl": "https://streamlit.io/privacy-policy",
        "termsOfServiceUrl": "https://streamlit.io/terms-of-use",
        "keywords": keywords,
        "extensions": {
            "com.openai": {
                "interface": {
                    "displayName": "Streamlit",
                    "shortDescription": (
                        "Build Streamlit apps with version-matched guidance."
                    ),
                    "longDescription": (
                        "Discovers and loads version-matched Streamlit "
                        "development docs, references, and starter templates "
                        "bundled inside your project's installed Streamlit "
                        "package (>=1.57), with automatic fallback to online "
                        "docs."
                    ),
                    "developerName": "Streamlit",
                    "category": "Coding",
                    "capabilities": ["Read"],
                    "websiteURL": "https://streamlit.io/agents",
                    "privacyPolicyURL": "https://streamlit.io/privacy-policy",
                    "termsOfServiceURL": "https://streamlit.io/terms-of-use",
                    "brandColor": "#FF4B4B",
                }
            }
        },
    }

    claude_manifest: dict[str, object] = {
        "name": PLUGIN_NAME,
        "displayName": "Streamlit",
        "version": version,
        "description": description,
        "author": {
            "name": "Streamlit",
            "url": "https://streamlit.io",
        },
        "homepage": "https://streamlit.io/agents",
        "repository": repo_url,
        "license": "Apache-2.0",
        "documentationUrl": (
            "https://docs.streamlit.io/develop/concepts/ai-agents/coding-agents"
        ),
        "supportUrl": (
            "https://github.com/streamlit/streamlit/issues/new"
            "?template=docs_improvement.yml"
        ),
        "privacyPolicyUrl": "https://streamlit.io/privacy-policy",
        "termsOfServiceUrl": "https://streamlit.io/terms-of-use",
        "keywords": keywords,
    }

    return portable_manifest, claude_manifest


def collect_plugin_files(
    *,
    skill_dir: Path,
    version: str,
    repo: str,
) -> list[tuple[str, bytes, bool]]:
    """Return sorted (rel_path, content_bytes, is_executable) for the plugin bundle."""
    portable_manifest, claude_manifest = build_plugin_manifests(
        version=version, repo=repo
    )
    entries: dict[str, tuple[bytes, bool]] = {
        "plugin.json": (
            (json.dumps(portable_manifest, indent=2, ensure_ascii=False) + "\n").encode(
                "utf-8"
            ),
            False,
        ),
        ".claude-plugin/plugin.json": (
            (json.dumps(claude_manifest, indent=2, ensure_ascii=False) + "\n").encode(
                "utf-8"
            ),
            False,
        ),
    }

    # Include mirrored skill under skills/<skill-name>/...
    _, skill_files = _collect_skill_entries(skill_dir)
    for rel_file, full_path in skill_files:
        data = full_path.read_bytes()
        plugin_rel = f"skills/{skill_dir.name}/{rel_file}"
        entries[plugin_rel] = (data, _is_executable(full_path, data))

    # Provide Codex skill picker metadata if upstream doesn't already ship one.
    openai_yaml_rel = f"skills/{skill_dir.name}/agents/openai.yaml"
    if openai_yaml_rel not in entries:
        entries[openai_yaml_rel] = (
            DEFAULT_OPENAI_SKILL_YAML.encode("utf-8"),
            False,
        )

    # Include README.md and LICENSE for marketplace submissions when available.
    for doc_name in ("README.md", "LICENSE"):
        for base in (skill_dir.parent, REPO_ROOT):
            candidate = base / doc_name
            if candidate.is_file():
                entries[doc_name] = (candidate.read_bytes(), False)
                break

    return [
        (path, entries[path][0], entries[path][1]) for path in sorted(entries)
    ]


def write_plugin_tree(
    plugin_dir: Path,
    entries: list[tuple[str, bytes, bool]],
) -> None:
    """Write a clean plugin directory tree to plugin_dir."""
    if plugin_dir.exists():
        shutil.rmtree(plugin_dir)
    plugin_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, data, is_exec in entries:
        dest = plugin_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if os.name != "nt":
            dest.chmod(0o755 if is_exec else 0o644)


def build_deterministic_plugin_zip(
    entries: list[tuple[str, bytes, bool]],
) -> bytes:
    """Create a byte-deterministic ZIP of the portable Agent Plugin."""
    raw_buf = io.BytesIO()
    with zipfile.ZipFile(
        raw_buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as zf:
        for rel_path, data, is_exec in entries:
            info = zipfile.ZipInfo(
                filename=rel_path, date_time=(1980, 1, 1, 0, 0, 0)
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix permissions
            mode = 0o100755 if is_exec else 0o100644
            info.external_attr = mode << 16
            zf.writestr(info, data)
    return raw_buf.getvalue()


def verify_release_assets(
    *,
    skill_dir: Path,
    archive_path: Path,
    index_path: Path,
    plugin_zip_path: Path | None = None,
    expected_version: str | None = None,
) -> None:
    """Verify archive digest, root-level SKILL.md layout, index.json, and plugin ZIP."""
    archive_bytes = archive_path.read_bytes()
    actual_digest = f"sha256:{hashlib.sha256(archive_bytes).hexdigest()}"

    index = json.loads(index_path.read_text(encoding="utf-8"))
    if index.get("$schema") != DISCOVERY_SCHEMA_URL:
        raise ValueError(f"Unexpected index $schema: {index.get('$schema')!r}")
    skills = index.get("skills")
    if not isinstance(skills, list) or len(skills) != 1:
        raise ValueError("index.json must contain exactly one skill entry.")

    entry = skills[0]
    if entry.get("name") != skill_dir.name:
        raise ValueError(f"index.json name mismatch: {entry.get('name')!r}")
    if entry.get("type") != "archive":
        raise ValueError(
            f"index.json type must be 'archive', got {entry.get('type')!r}"
        )
    url = entry.get("url", "")
    if (
        not isinstance(url, str)
        or not url.startswith("https://")
        or not url.endswith(f"/{ARCHIVE_FILENAME}")
    ):
        raise ValueError(f"Unexpected index.json archive url: {url!r}")
    if entry.get("digest") != actual_digest:
        raise ValueError(
            f"Digest mismatch: index.json has {entry.get('digest')}, "
            f"archive is {actual_digest}."
        )

    _, expected_files = _collect_skill_entries(skill_dir)
    expected_map = {rel: path.read_bytes() for rel, path in expected_files}

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with tarfile.open(archive_path, mode="r:gz") as tar:
            members = tar.getmembers()
            for member in members:
                if member.name.startswith("/") or ".." in Path(member.name).parts:
                    raise ValueError(f"Unsafe archive member path: {member.name!r}")
            try:
                tar.extractall(tmp_path, filter="data")
            except TypeError:
                tar.extractall(tmp_path)  # Python < 3.12 fallback

        extracted_skill_md = tmp_path / "SKILL.md"
        if not extracted_skill_md.is_file():
            raise ValueError("Archive does not contain SKILL.md at its root.")

        _, extracted_files = _collect_skill_entries(tmp_path)
        extracted_map = {rel: path.read_bytes() for rel, path in extracted_files}
        if extracted_map != expected_map:
            raise ValueError(
                "Extracted archive files do not match skill directory byte-for-byte."
            )

    if plugin_zip_path is not None:
        with zipfile.ZipFile(plugin_zip_path, "r") as zf:
            names = set(zf.namelist())
            for required in (
                "plugin.json",
                ".claude-plugin/plugin.json",
                f"skills/{skill_dir.name}/SKILL.md",
            ):
                if required not in names:
                    raise ValueError(
                        f"Plugin ZIP is missing required entry {required!r}."
                    )

            root_manifest = json.loads(zf.read("plugin.json").decode("utf-8"))
            unknown_keys = set(root_manifest.keys()) - AGENT_PLUGINS_ALLOWED_KEYS
            if unknown_keys:
                raise ValueError(
                    f"plugin.json contains disallowed keys for Agent Plugins 1.1.0: "
                    f"{sorted(unknown_keys)}"
                )
            if root_manifest.get("$schema") != AGENT_PLUGINS_SCHEMA_URL:
                raise ValueError(
                    f"Unexpected plugin.json $schema: {root_manifest.get('$schema')!r}"
                )
            if root_manifest.get("name") != PLUGIN_NAME:
                raise ValueError(
                    f"Unexpected plugin.json name: {root_manifest.get('name')!r}"
                )
            if expected_version and root_manifest.get("version") != expected_version:
                raise ValueError(
                    f"plugin.json version {root_manifest.get('version')!r} != {expected_version!r}"
                )

            claude_manifest = json.loads(
                zf.read(".claude-plugin/plugin.json").decode("utf-8")
            )
            if claude_manifest.get("name") != PLUGIN_NAME:
                raise ValueError("Claude plugin.json name mismatch.")
            if expected_version and claude_manifest.get("version") != expected_version:
                raise ValueError("Claude plugin.json version mismatch.")

            skill_prefix = f"skills/{skill_dir.name}/"
            zip_skill_map = {
                name[len(skill_prefix) :]: zf.read(name)
                for name in names
                if name.startswith(skill_prefix) and not name.endswith("/")
            }
            if "agents/openai.yaml" not in zip_skill_map:
                raise ValueError(
                    "Plugin ZIP is missing skills/<name>/agents/openai.yaml."
                )
            expected_plugin_skill_map = dict(expected_map)
            expected_plugin_skill_map.setdefault(
                "agents/openai.yaml", DEFAULT_OPENAI_SKILL_YAML.encode("utf-8")
            )
            if zip_skill_map != expected_plugin_skill_map:
                raise ValueError(
                    "Plugin ZIP skills/ directory does not match skill_dir byte-for-byte."
                )


def resolve_tag(explicit_tag: str | None, upstream_json: Path) -> str:
    if explicit_tag:
        return explicit_tag
    if not upstream_json.is_file():
        raise ValueError(
            f"No --tag provided and {upstream_json} does not exist."
        )
    data = json.loads(upstream_json.read_text(encoding="utf-8"))
    version = data.get("mirror_version")
    if not version:
        raise ValueError(f"{upstream_json} is missing 'mirror_version'.")
    return f"v{version}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Build deterministic skill release archive, discovery index, and "
            "portable Agent Plugin package."
        )
    )
    parser.add_argument(
        "--tag",
        default=None,
        help="Mirror release tag (e.g. v1.1.0). Defaults to v<mirror_version> from upstream.json.",
    )
    parser.add_argument(
        "--skill-dir",
        type=Path,
        default=DEFAULT_SKILL_DIR,
        help="Path to the skill directory to archive.",
    )
    parser.add_argument(
        "--upstream-json",
        type=Path,
        default=DEFAULT_UPSTREAM_JSON,
        help="Path to upstream.json.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory where release assets will be written.",
    )
    parser.add_argument(
        "--plugin-dir",
        type=Path,
        default=None,
        help="Optional directory where the unpacked Agent Plugin tree will be written.",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help="GitHub repository slug (owner/name) for release download URLs.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify the generated archive, index.json, and plugin ZIP after building.",
    )
    args = parser.parse_args(argv)

    fields = validate_skill_dir(args.skill_dir)
    tag = resolve_tag(args.tag, args.upstream_json)
    version = tag.lstrip("v")

    archive_bytes = build_deterministic_tar_gz(args.skill_dir)
    index_payload = build_index_payload(
        name=fields["name"],
        description=fields["description"],
        repo=args.repo,
        tag=tag,
        archive_bytes=archive_bytes,
    )
    plugin_entries = collect_plugin_files(
        skill_dir=args.skill_dir,
        version=version,
        repo=args.repo,
    )
    plugin_zip_bytes = build_deterministic_plugin_zip(plugin_entries)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = args.output_dir / ARCHIVE_FILENAME
    index_path = args.output_dir / INDEX_FILENAME
    plugin_zip_path = args.output_dir / PLUGIN_ZIP_FILENAME

    archive_path.write_bytes(archive_bytes)
    index_path.write_text(
        json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    plugin_zip_path.write_bytes(plugin_zip_bytes)

    if args.plugin_dir is not None:
        write_plugin_tree(args.plugin_dir, plugin_entries)

    if args.verify:
        verify_release_assets(
            skill_dir=args.skill_dir,
            archive_path=archive_path,
            index_path=index_path,
            plugin_zip_path=plugin_zip_path,
            expected_version=version,
        )

    digest = index_payload["skills"][0]["digest"]  # type: ignore[index]
    plugin_digest = f"sha256:{hashlib.sha256(plugin_zip_bytes).hexdigest()}"
    print(f"Built {archive_path} ({len(archive_bytes)} bytes, {digest})")
    print(f"Built {index_path} (tag {tag})")
    print(
        f"Built {plugin_zip_path} ({len(plugin_zip_bytes)} bytes, {plugin_digest})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
