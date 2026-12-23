#!/usr/bin/env python3
"""Pull-based upstream mirror sync for the developing-with-streamlit launcher.

Syncs the complete subtree at:
    streamlit/streamlit :: lib/streamlit/.agents/meta-skill/developing-with-streamlit
into:
    ./developing-with-streamlit
and records exact provenance + release version in ./upstream.json.

By default, tracks streamlit/streamlit's `develop` branch directly so launcher
updates roll out as soon as they land upstream, without modifying anything when
the launcher subtree bytes and file modes are unchanged.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

UPSTREAM_REPO = "streamlit/streamlit"
DEFAULT_UPSTREAM_REF = "develop"
UPSTREAM_SUBTREE_PATH = (
    "lib/streamlit/.agents/meta-skill/developing-with-streamlit"
)
GITHUB_API_BASE = "https://api.github.com"

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCAL_SKILL_DIR = REPO_ROOT / "developing-with-streamlit"
UPSTREAM_JSON = REPO_ROOT / "upstream.json"

_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_IGNORED_LOCAL_NAMES = {".DS_Store", "__pycache__"}


@dataclass(frozen=True)
class SyncedFile:
    rel_path: str
    content: bytes
    executable: bool


@dataclass(frozen=True)
class ResolvedUpstream:
    ref: str
    commit: str
    subtree_sha: str
    files: dict[str, SyncedFile]


def parse_semver(version: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Expected X.Y.Z semantic version, got {version!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump_patch(version: str) -> str:
    major, minor, patch = parse_semver(version)
    return f"{major}.{minor}.{patch + 1}"


def _github_get_json(url: str) -> Any:
    headers = {
        "User-Agent": "streamlit-agent-skills-sync",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"HTTP {exc.code} fetching {url}: {body[:400]}"
        ) from exc


def resolve_ref_to_commit(ref: str) -> str:
    """Resolve a branch, tag, or commit SHA in the fixed upstream repository."""
    encoded_ref = urllib.parse.quote(ref, safe="")
    data = _github_get_json(
        f"{GITHUB_API_BASE}/repos/{UPSTREAM_REPO}/commits/{encoded_ref}"
    )
    sha = data.get("sha")
    if not isinstance(sha, str) or len(sha) != 40:
        raise RuntimeError(f"Unexpected commit SHA for ref {ref!r}: {sha!r}")
    return sha


def fetch_upstream_subtree(commit_sha: str) -> tuple[str, dict[str, SyncedFile]]:
    """Fetch the exact Git tree SHA and all files of the upstream launcher subtree."""
    commit_data = _github_get_json(
        f"{GITHUB_API_BASE}/repos/{UPSTREAM_REPO}/git/commits/{commit_sha}"
    )
    tree_sha = commit_data["tree"]["sha"]

    # Walk path segments to locate the exact subtree SHA.
    for segment in UPSTREAM_SUBTREE_PATH.split("/"):
        tree_data = _github_get_json(
            f"{GITHUB_API_BASE}/repos/{UPSTREAM_REPO}/git/trees/{tree_sha}"
        )
        entry = next(
            (
                item
                for item in tree_data.get("tree", [])
                if item.get("path") == segment and item.get("type") == "tree"
            ),
            None,
        )
        if entry is None:
            raise RuntimeError(
                f"Upstream path {UPSTREAM_SUBTREE_PATH!r} not found at commit "
                f"{commit_sha} (missing segment {segment!r})."
            )
        tree_sha = entry["sha"]

    subtree_sha = tree_sha
    recursive = _github_get_json(
        f"{GITHUB_API_BASE}/repos/{UPSTREAM_REPO}/git/trees/{subtree_sha}?recursive=1"
    )
    if recursive.get("truncated"):
        raise RuntimeError(
            f"Upstream subtree {subtree_sha} listing was truncated by GitHub API."
        )

    files: dict[str, SyncedFile] = {}
    for entry in recursive.get("tree", []):
        entry_type = entry.get("type")
        rel_path = entry.get("path", "")
        mode = entry.get("mode", "")

        if entry_type == "tree":
            continue
        if entry_type != "blob" or mode not in {"100644", "100755"}:
            raise RuntimeError(
                f"Unsupported Git entry in upstream launcher subtree: "
                f"path={rel_path!r} type={entry_type!r} mode={mode!r}"
            )

        blob = _github_get_json(
            f"{GITHUB_API_BASE}/repos/{UPSTREAM_REPO}/git/blobs/{entry['sha']}"
        )
        if blob.get("encoding") != "base64":
            raise RuntimeError(
                f"Unexpected blob encoding {blob.get('encoding')!r} for {rel_path!r}"
            )
        raw_bytes = base64.b64decode(blob["content"])
        files[rel_path] = SyncedFile(
            rel_path=rel_path,
            content=raw_bytes,
            executable=(mode == "100755"),
        )

    if "SKILL.md" not in files:
        raise RuntimeError(
            f"Upstream subtree at {commit_sha} is missing SKILL.md."
        )

    return subtree_sha, files


def read_local_subtree(skill_dir: Path) -> dict[str, SyncedFile]:
    """Read all files currently in the local skill directory."""
    if not skill_dir.is_dir():
        return {}
    result: dict[str, SyncedFile] = {}
    for root, dirnames, filenames in os.walk(skill_dir):
        dirnames[:] = sorted(
            d for d in dirnames if d not in _IGNORED_LOCAL_NAMES
        )
        for filename in sorted(filenames):
            if filename in _IGNORED_LOCAL_NAMES or filename.endswith(".pyc"):
                continue
            full_path = Path(root) / filename
            rel_path = full_path.relative_to(skill_dir).as_posix()
            st = full_path.stat()
            is_exec = bool(
                st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            )
            result[rel_path] = SyncedFile(
                rel_path=rel_path,
                content=full_path.read_bytes(),
                executable=is_exec,
            )
    return result


def subtrees_equal(
    local: dict[str, SyncedFile],
    upstream: dict[str, SyncedFile],
    *,
    compare_modes: bool = os.name != "nt",
) -> bool:
    """Return True iff local and upstream subtrees have identical files and bytes."""
    if set(local.keys()) != set(upstream.keys()):
        return False
    for path, up_file in upstream.items():
        loc_file = local[path]
        if loc_file.content != up_file.content:
            return False
        if compare_modes and loc_file.executable != up_file.executable:
            return False
    return True


def write_local_subtree(skill_dir: Path, files: dict[str, SyncedFile]) -> None:
    """Sync files into skill_dir, preserving bytes/modes and removing stale files."""
    skill_dir.mkdir(parents=True, exist_ok=True)
    expected_paths = set(files.keys())

    # Remove stale files and empty directories first.
    for root, dirnames, filenames in os.walk(skill_dir, topdown=False):
        for filename in filenames:
            if filename in _IGNORED_LOCAL_NAMES:
                continue
            full_path = Path(root) / filename
            rel_path = full_path.relative_to(skill_dir).as_posix()
            if rel_path not in expected_paths:
                full_path.unlink()
        for dirname in dirnames:
            dir_path = Path(root) / dirname
            if dirname == "__pycache__":
                continue
            try:
                dir_path.rmdir()
            except OSError:
                pass

    # Write all upstream files with preserved bytes and permissions.
    for rel_path in sorted(files.keys()):
        synced = files[rel_path]
        dest = skill_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(synced.content)
        if os.name != "nt":
            dest.chmod(0o755 if synced.executable else 0o644)


def read_upstream_metadata(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_upstream_metadata(
    path: Path,
    *,
    resolved: ResolvedUpstream,
    mirror_version: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "repository": UPSTREAM_REPO,
        "ref": resolved.ref,
        "path": UPSTREAM_SUBTREE_PATH,
        "commit": resolved.commit,
        "subtree_sha": resolved.subtree_sha,
        "mirror_version": mirror_version,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def determine_next_mirror_version(
    existing_metadata: dict[str, Any] | None,
    explicit_version: str | None,
) -> str:
    if explicit_version is not None:
        parse_semver(explicit_version)
        return explicit_version
    if existing_metadata and existing_metadata.get("mirror_version"):
        return bump_patch(str(existing_metadata["mirror_version"]))
    return "1.1.0"


def _write_github_output(outputs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in outputs.items():
            fh.write(f"{key}={value}\n")


def resolve_upstream(ref: str = DEFAULT_UPSTREAM_REF) -> ResolvedUpstream:
    commit = resolve_ref_to_commit(ref)
    subtree_sha, files = fetch_upstream_subtree(commit)
    return ResolvedUpstream(
        ref=ref,
        commit=commit,
        subtree_sha=subtree_sha,
        files=files,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Mirror the upstream developing-with-streamlit launcher from "
            "streamlit/streamlit on GitHub."
        )
    )
    parser.add_argument(
        "--ref",
        default=DEFAULT_UPSTREAM_REF,
        help=(
            "Upstream Git ref (branch, tag, or commit SHA) in "
            f"{UPSTREAM_REPO}. Defaults to {DEFAULT_UPSTREAM_REF!r}."
        ),
    )
    parser.add_argument(
        "--mirror-version",
        default=None,
        help=(
            "Explicit next mirror version (X.Y.Z) when a change is detected. "
            "Defaults to bumping the patch version from upstream.json (or "
            "1.1.0 on initial bootstrap)."
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Verify that developing-with-streamlit/ matches the commit "
            "recorded in upstream.json without modifying any files."
        ),
    )
    parser.add_argument(
        "--skill-dir",
        type=Path,
        default=LOCAL_SKILL_DIR,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--metadata-file",
        type=Path,
        default=UPSTREAM_JSON,
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)

    existing = read_upstream_metadata(args.metadata_file)
    local_files = read_local_subtree(args.skill_dir)

    if args.check:
        target_commit = existing.get("commit") if existing else None
        if not target_commit:
            print(
                "ERROR: upstream.json is missing or has no commit SHA.",
                file=sys.stderr,
            )
            return 1
        resolved = resolve_upstream(str(target_commit))
        if not subtrees_equal(local_files, resolved.files):
            print(
                f"ERROR: {args.skill_dir} does not match upstream "
                f"{UPSTREAM_REPO}@{resolved.commit}.",
                file=sys.stderr,
            )
            return 1
        if existing and existing.get("subtree_sha") != resolved.subtree_sha:
            print(
                f"ERROR: upstream.json subtree_sha ({existing.get('subtree_sha')}) "
                f"does not match upstream ({resolved.subtree_sha}).",
                file=sys.stderr,
            )
            return 1
        print(
            f"OK: {args.skill_dir.name}/ matches {UPSTREAM_REPO}@{resolved.commit} "
            f"(subtree {resolved.subtree_sha[:12]})."
        )
        return 0

    resolved = resolve_upstream(args.ref)
    prev_commit = str(existing.get("commit", "")) if existing else ""

    # No-op when the launcher subtree bytes and modes are unchanged and provenance exists.
    if existing is not None and subtrees_equal(local_files, resolved.files):
        print(
            f"No launcher changes at {UPSTREAM_REPO}@{resolved.commit} "
            f"(ref {resolved.ref}, subtree {resolved.subtree_sha[:12]})."
        )
        _write_github_output(
            {
                "changed": "false",
                "ref": resolved.ref,
                "commit": resolved.commit,
                "prev_commit": prev_commit,
                "subtree_sha": resolved.subtree_sha,
                "mirror_version": str(existing.get("mirror_version", "")),
            }
        )
        return 0

    mirror_version = determine_next_mirror_version(existing, args.mirror_version)
    write_local_subtree(args.skill_dir, resolved.files)
    write_upstream_metadata(
        args.metadata_file,
        resolved=resolved,
        mirror_version=mirror_version,
    )

    print(
        f"Synced {len(resolved.files)} file(s) from "
        f"{UPSTREAM_REPO}@{resolved.commit} (ref {resolved.ref}) -> "
        f"mirror v{mirror_version}."
    )
    _write_github_output(
        {
            "changed": "true",
            "ref": resolved.ref,
            "commit": resolved.commit,
            "prev_commit": prev_commit,
            "subtree_sha": resolved.subtree_sha,
            "mirror_version": mirror_version,
            "mirror_tag": f"v{mirror_version}",
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
