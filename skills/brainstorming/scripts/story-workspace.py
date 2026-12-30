#!/usr/bin/env python3
"""Inspect local setup or copy a clean Git root for trusted Storybook review.

No project command, install, hook, remote fetch or source-tree write is performed.
Setup consent belongs to the calling skill; this helper is not a sandbox.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

MAX_TEXT = 1024 * 1024
MAX_GIT_OUTPUT = 16 * MAX_TEXT


def _git(path, *args):
    # Ignore inherited Git overrides and global filters/hooks. Never refresh the
    # source index or consult user templates when cloning.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    try:
        result = subprocess.run(
            ["git", "-c", "core.hooksPath=" + os.devnull,
             "-c", "core.fsmonitor=false", "-C", str(path), *args],
            env=env, capture_output=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Git unavailable or timed out") from exc
    if result.returncode:
        # Avoid leaking configuration, credentials or arbitrary Git diagnostics.
        raise ValueError("Git could not inspect or copy the local project")
    if len(result.stdout) > MAX_GIT_OUTPUT:
        raise ValueError("Git inventory exceeds the inspection limit")
    return result.stdout.decode("utf-8", errors="strict").strip("\n")


def _project(path):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_dir():
        raise ValueError("PROJECT must be a local directory")
    return path


def _manifest(project):
    path = project / "package.json"
    if not path.exists() and not path.is_symlink():
        return {}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_TEXT:
        raise ValueError("package.json must be a bounded local regular file")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("package.json must contain an object")
    for name in ("scripts", "dependencies", "devDependencies"):
        value = data.get(name, {})
        if not isinstance(value, dict) or not all(
                isinstance(key, str) and isinstance(item, str) for key, item in value.items()):
            raise ValueError("package.json has invalid " + name)
    return data


def _git_evidence(project):
    try:
        root = Path(_git(project, "rev-parse", "--show-toplevel")).resolve()
    except ValueError:
        return None
    try:
        revision = _git(project, "rev-parse", "--verify", "HEAD^{commit}")
    except ValueError:
        revision = None
    return {"root": str(root), "revision": revision,
            "clean": not bool(_git(root, "status", "--porcelain=v1", "--untracked-files=all"))}


def inspect(project):
    """Return evidence, not a promise that a build or named story is ready."""
    project = _project(project)
    package = _manifest(project)
    config_dir = project / ".storybook"
    configs = []
    if config_dir.is_dir() and not config_dir.is_symlink():
        for name in ("main.js", "main.cjs", "main.mjs", "main.ts", "main.cts", "main.mts"):
            candidate = config_dir / name
            if candidate.is_file() and not candidate.is_symlink():
                configs.append(".storybook/" + name)
    dependencies = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    return {
        "project": str(project), "git": _git_evidence(project),
        "package": {"scripts": package.get("scripts", {}),
                    "packageManager": package.get("packageManager"),
                    "lockfiles": [name for name in ("pnpm-lock.yaml", "package-lock.json", "yarn.lock")
                                  if (project / name).is_file() and not (project / name).is_symlink()]},
        "storybook": {"config": configs,
                      "dependencies": {key: value for key, value in dependencies.items()
                                       if key == "storybook" or key.startswith("@storybook/")}},
        "note": "Evidence only; no project scripts or installs ran. Verify local packages and story IDs before use.",
    }


def _clean_revision(project):
    evidence = _git_evidence(project)
    if not evidence or not evidence["revision"]:
        raise ValueError("An explicit user-approved clean Git snapshot is required; use offline review otherwise")
    if Path(evidence["root"]) != project:
        raise ValueError("PROJECT must be the Git root; do not silently copy a larger repository")
    if not evidence["clean"]:
        raise ValueError("PROJECT must be clean (including staged and untracked changes); approve a snapshot or use offline review")
    # Hidden index flags can make status lie about working-file changes.
    flags = _git(project, "ls-files", "-v", "-z").split("\0")
    if any(row and (row[0].islower() or row[0] == "S") for row in flags):
        raise ValueError("PROJECT must have a clean, fully visible index (no hidden file flags)")
    if _git(project, "ls-files", "-ci", "--exclude-standard", "-z"):
        raise ValueError("Tracked ignored files are not copied; approve a clean snapshot without ignored secrets")
    tree = _git(project, "ls-tree", "-rz", evidence["revision"])
    for row in tree.split("\0"):
        if row.startswith("120000 "):
            raise ValueError("Tracked symlinks are unsupported in an isolated review snapshot")
        if row.startswith("160000 "):
            raise ValueError("Submodules require an explicit self-contained clean snapshot")
    return evidence["revision"]


def prepare(project, dest):
    """Make an independent, detached copy; never choose which dirty edits to include."""
    project = _project(project)
    dest = Path(dest).expanduser().absolute()
    # lexists includes dangling links, which must never be followed or replaced.
    if os.path.lexists(dest):
        raise ValueError("DEST already exists")
    dest = dest.resolve()
    if dest == project or project in dest.parents:
        raise ValueError("DEST must be outside, not inside PROJECT")
    revision = _clean_revision(project)
    if not dest.parent.is_dir():
        raise ValueError("DEST parent must already exist")
    try:
        dest.mkdir()  # exclusive reservation; cleanup below only owns this directory
    except FileExistsError as exc:
        raise ValueError("DEST already exists") from exc
    try:
        _git(project, "clone", "--local", "--no-hardlinks", "--dissociate", "--no-checkout",
             "--template=", "--", str(project), str(dest))
        _git(dest, "checkout", "--detach", revision)
        # A copy is for review, not a way to push drafts back into the source.
        _git(dest, "remote", "remove", "origin")
        if _clean_revision(project) != revision:
            raise ValueError("PROJECT changed during preparation; retry from a clean snapshot")
        if _clean_revision(dest) != revision:
            raise ValueError("The detached copy did not preserve the clean revision")
    except BaseException:
        shutil.rmtree(dest)
        raise
    return {"project": str(project), "destination": str(dest), "revision": revision,
            "detached": True, "note": "No setup ran. Remove only this temporary copy after exporting approval and sources."}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    check = commands.add_parser("inspect", help="read local setup evidence without running the project")
    check.add_argument("project")
    copy = commands.add_parser("prepare", help="copy a user-approved clean revision, with no setup")
    copy.add_argument("project")
    copy.add_argument("dest")
    try:
        args = parser.parse_args()
        result = inspect(args.project) if args.command == "inspect" else prepare(args.project, args.dest)
    except (ValueError, OSError, UnicodeError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
