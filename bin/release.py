#!/usr/bin/env python3
"""Cut one quirk release covering every merged PR that has not been released yet.

Run by .github/workflows/release.yml. Reads merged PRs from --prs, writes the four
release files in --root, and prints the release commit message. Prints nothing and
leaves the files alone when there is nothing to release. Committing and pushing are
left to the caller.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

PYPROJECT = "pyproject.toml"
PLUGIN_JSON = ".claude-plugin/plugin.json"
MARKETPLACE_JSON = ".claude-plugin/marketplace.json"
CHANGELOG = "CHANGELOG.md"
BUMP_SUBJECT = "chore: bump version to "

_PYPROJECT_VERSION = re.compile(r'^version = "([^"]+)"', re.M)
_JSON_VERSION = re.compile(r'"version": "([^"]+)"')


class ReleaseError(Exception):
    """The repo is not in a state a release can be cut from safely."""


def today() -> date:
    return date.today()


def next_version(current: str, today: date) -> str:
    """Return the unpadded YYYY.M.D version for today, adding a micro on same-day re-releases."""
    cal = f"{today.year}.{today.month}.{today.day}"
    parts = current.split(".")
    if parts[:3] != cal.split("."):
        return cal
    micro = int(parts[3]) + 1 if len(parts) > 3 else 1
    return f"{cal}.{micro}"


def read_version(root: Path) -> str:
    """Return the current version from pyproject.toml, the same-day source of truth."""
    match = _PYPROJECT_VERSION.search((root / PYPROJECT).read_text())
    if not match:
        raise ReleaseError(f"{PYPROJECT}: no version line")
    return match.group(1)


def _replace_once(path: Path, pattern: re.Pattern[str], replacement: str) -> None:
    text = path.read_text()
    if len(pattern.findall(text)) != 1:
        raise ReleaseError(f"{path.name}: expected exactly one version field")
    path.write_text(pattern.sub(replacement, text))


def stamp(root: Path, version: str) -> None:
    """Write version into pyproject.toml, plugin.json and marketplace.json, leaving all else untouched."""
    _replace_once(root / PYPROJECT, _PYPROJECT_VERSION, f'version = "{version}"')
    _replace_once(root / PLUGIN_JSON, _JSON_VERSION, f'"version": "{version}"')
    _replace_once(root / MARKETPLACE_JSON, _JSON_VERSION, f'"version": "{version}"')


def _changelog_section(body: str) -> str:
    lines = body.replace("\r\n", "\n").split("\n")
    collected: list[str] = []
    inside = False
    for line in lines:
        if re.match(r"^##\s", line):
            if inside:
                break
            inside = line[2:].strip().lower() == "changelog"
            continue
        if inside:
            collected.append(line)
    return "\n".join(collected).strip()


def _labels(pr: dict) -> set[str]:
    return {label["name"] for label in pr.get("labels") or []}


def changelog_entry(version: str, prs: list[dict]) -> str:
    """Build one CHANGELOG section, taking each PR's '## Changelog' body section, else its title."""
    groups: dict[str, list[str]] = {"### ⚠️ BREAKING": [], "### Changes": []}
    for pr in prs:
        items = _changelog_section(pr.get("body") or "") or f"- {pr['title'].strip()} (#{pr['number']})"
        groups["### ⚠️ BREAKING" if "breaking" in _labels(pr) else "### Changes"].append(items)
    sections = [heading + "\n" + "\n".join(items) + "\n" for heading, items in groups.items() if items]
    return f"## {version}\n\n" + "\n".join(sections)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def unreleased(root: Path, prs: list[dict]) -> list[dict]:
    """Return the PRs merged into HEAD since the last version bump, oldest merge first.

    PRs labelled skip-release are left out. Raises ReleaseError when no bump commit
    exists, since every PR ever merged would otherwise look unreleased.
    """
    last_bump = _git(root, "log", "-1", f"--grep=^{BUMP_SUBJECT}", "--format=%H")
    if not last_bump:
        raise ReleaseError("no version bump commit in history")
    new_commits = set(_git(root, "rev-list", f"{last_bump}..HEAD").split())
    pending = [
        pr
        for pr in prs
        if (pr.get("mergeCommit") or {}).get("oid") in new_commits and "skip-release" not in _labels(pr)
    ]
    return sorted(pending, key=lambda pr: pr["mergedAt"])


def prepend_changelog(path: Path, entry: str) -> None:
    """Insert entry above the newest release, below the file's header paragraph."""
    text = path.read_text()
    match = re.search(r"^## ", text, re.M)
    cut = match.start() if match else len(text)
    path.write_text(f"{text[:cut]}{entry}\n{text[cut:]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--prs",
        type=Path,
        required=True,
        help="JSON from `gh pr list --json number,title,body,labels,mergedAt,mergeCommit`",
    )
    args = parser.parse_args(argv)

    prs = unreleased(args.root, json.loads(args.prs.read_text()))
    if not prs:
        return 0

    version = next_version(read_version(args.root), today())
    stamp(args.root, version)
    prepend_changelog(args.root / CHANGELOG, changelog_entry(version, prs))
    trailers = "\n".join(f"Release-PR: #{pr['number']}" for pr in prs)
    print(f"{BUMP_SUBJECT}{version}\n\n{trailers}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
