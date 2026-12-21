from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

import release

REPO = Path(__file__).resolve().parent.parent
VERSION_FILES = ("pyproject.toml", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json")


@pytest.mark.parametrize(
    ("current", "today", "expected"),
    [
        ("2026.9.25", date(2026, 10, 8), "2026.10.8"),
        ("2026.10.8", date(2026, 10, 8), "2026.10.8.1"),
        ("2026.10.8.3", date(2026, 10, 8), "2026.10.8.4"),
        ("2026.1.5.2", date(2026, 1, 6), "2026.1.6"),
        ("2026.12.31", date(2027, 1, 1), "2027.1.1"),
        ("5.1.0", date(2026, 7, 9), "2026.7.9"),
    ],
)
def test_next_version(current: str, today: date, expected: str) -> None:
    assert release.next_version(current, today) == expected


@pytest.fixture
def repo_copy(tmp_path: Path) -> Path:
    for rel in (*VERSION_FILES, "CHANGELOG.md"):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, dest)
    return tmp_path


def test_stamp_changes_only_version_strings(repo_copy: Path) -> None:
    current = release.read_version(repo_copy)
    before = {rel: (repo_copy / rel).read_text() for rel in VERSION_FILES}
    release.stamp(repo_copy, "2099.1.2.3")
    for rel in VERSION_FILES:
        after = (repo_copy / rel).read_text()
        assert after == before[rel].replace(current, "2099.1.2.3"), rel
    assert release.read_version(repo_copy) == "2099.1.2.3"
    assert json.loads((repo_copy / ".claude-plugin/plugin.json").read_text())["version"] == "2099.1.2.3"
    market = json.loads((repo_copy / ".claude-plugin/marketplace.json").read_text())
    assert market["plugins"][0]["version"] == "2099.1.2.3"


def test_stamp_raises_when_field_missing(repo_copy: Path) -> None:
    plugin = repo_copy / ".claude-plugin/plugin.json"
    plugin.write_text(plugin.read_text().replace('"version"', '"ver"'))
    with pytest.raises(release.ReleaseError, match="plugin.json"):
        release.stamp(repo_copy, "2099.1.2")


def _pr(**overrides: object) -> dict:
    pr = {
        "number": 44,
        "title": "Add release workflow",
        "body": "",
        "labels": [],
        "mergedAt": "2026-10-08T12:00:00Z",
        "mergeCommit": {"oid": "a" * 40},
    }
    pr.update(overrides)
    return pr


def test_entry_falls_back_to_title() -> None:
    entry = release.changelog_entry("2026.10.8", [_pr(body=None)])
    assert entry == "## 2026.10.8\n\n### Changes\n- Add release workflow (#44)\n"


def test_entry_uses_changelog_section_until_next_heading() -> None:
    body = (
        "Intro text.\n\n## Changelog\n- **New:** auto releases.\n  Wrapped line.\n"
        "- Second item.\n\n## Testing\n- not in changelog\n"
    )
    entry = release.changelog_entry("2026.10.8", [_pr(body=body)])
    assert entry == (
        "## 2026.10.8\n\n### Changes\n"
        "- **New:** auto releases.\n  Wrapped line.\n- Second item.\n"
    )


def test_entry_handles_crlf_body() -> None:
    body = "## Changelog\r\n- One.\r\n- Two.\r\n"
    entry = release.changelog_entry("2026.10.8", [_pr(body=body)])
    assert entry == "## 2026.10.8\n\n### Changes\n- One.\n- Two.\n"


def test_entry_with_empty_changelog_section_falls_back_to_title() -> None:
    entry = release.changelog_entry("2026.10.8", [_pr(body="## Changelog\n\n## Notes\nx\n")])
    assert "- Add release workflow (#44)" in entry


def test_breaking_label_moves_entry_under_breaking() -> None:
    entry = release.changelog_entry("2026.10.8", [_pr(labels=[{"name": "breaking"}])])
    assert entry == "## 2026.10.8\n\n### ⚠️ BREAKING\n- Add release workflow (#44)\n"


def test_entry_covers_every_pr_and_separates_breaking_ones() -> None:
    entry = release.changelog_entry(
        "2026.10.8",
        [
            _pr(number=1, title="One"),
            _pr(number=2, title="Two", labels=[{"name": "breaking"}]),
            _pr(number=3, title="Three", body="## Changelog\n- Third thing.\n"),
        ],
    )
    assert entry == (
        "## 2026.10.8\n\n### ⚠️ BREAKING\n- Two (#2)\n\n### Changes\n- One (#1)\n- Third thing.\n"
    )


def test_prepend_keeps_header_and_puts_entry_on_top(repo_copy: Path) -> None:
    path = repo_copy / "CHANGELOG.md"
    original = path.read_text()
    first_heading = original.index("\n## ") + 1
    release.prepend_changelog(path, "## 2099.1.1\n\n### Changes\n- x (#1)\n")
    updated = path.read_text()
    assert updated.startswith(original[:first_heading])
    assert updated[first_heading:].startswith("## 2099.1.1\n\n### Changes\n- x (#1)\n\n## ")
    assert updated.endswith(original[first_heading:])


def _git(root: Path, *args: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    return subprocess.run(
        ["git", *identity, *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def git_repo(repo_copy: Path) -> Path:
    _git(repo_copy, "init", "-q", "-b", "main")
    _git(repo_copy, "add", "-A")
    _commit(repo_copy, "init")
    return repo_copy


def test_unreleased_prs_are_those_merged_since_the_last_bump_in_merge_order(git_repo: Path) -> None:
    released = _commit(git_repo, "Merge pull request #1")
    _commit(git_repo, "chore: bump version to 2026.10.7\n\nRelease-PR: #1")
    first = _commit(git_repo, "Merge pull request #3")
    second = _commit(git_repo, "Squashed (#2)")
    prs = [
        _pr(number=3, mergeCommit={"oid": first}, mergedAt="2026-10-08T01:00:00Z"),
        _pr(number=2, mergeCommit={"oid": second}, mergedAt="2026-10-08T02:00:00Z"),
        _pr(number=1, mergeCommit={"oid": released}, mergedAt="2026-10-07T01:00:00Z"),
    ]
    assert [pr["number"] for pr in release.unreleased(git_repo, prs[::-1])] == [3, 2]


def test_unreleased_finds_a_pr_merge_that_is_off_the_first_parent_line(git_repo: Path) -> None:
    _commit(git_repo, "chore: bump version to 2026.10.7")
    _git(git_repo, "switch", "-q", "-c", "upstream")
    merged = _commit(git_repo, "Merge pull request #5")
    _git(git_repo, "switch", "-q", "main")
    _commit(git_repo, "local work")
    _git(git_repo, "merge", "-q", "--no-ff", "-m", "Merge branch 'main' of origin", "upstream")
    assert [pr["number"] for pr in release.unreleased(git_repo, [_pr(number=5, mergeCommit={"oid": merged})])] == [5]


def test_unreleased_leaves_out_skip_release_prs(git_repo: Path) -> None:
    _commit(git_repo, "chore: bump version to 2026.10.7")
    merged = _commit(git_repo, "Merge pull request #5")
    pr = _pr(mergeCommit={"oid": merged}, labels=[{"name": "skip-release"}])
    assert release.unreleased(git_repo, [pr]) == []


def test_unreleased_refuses_to_guess_when_no_bump_commit_exists(git_repo: Path) -> None:
    with pytest.raises(release.ReleaseError, match="bump"):
        release.unreleased(git_repo, [])


def _run_main(root: Path, prs: list[dict], tmp: Path) -> int:
    prs_file = tmp / "prs.json"
    prs_file.write_text(json.dumps(prs))
    return release.main(["--root", str(root), "--prs", str(prs_file)])


def test_main_end_to_end(
    git_repo: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    _commit(git_repo, "chore: bump version to 2026.10.7")
    prs = [_pr(number=n, title=f"PR {n}", mergeCommit={"oid": _commit(git_repo, f"merge {n}")}) for n in (44, 45)]
    monkeypatch.setattr(release, "today", lambda: date(2099, 3, 4))
    scratch = tmp_path_factory.mktemp("prs")

    assert _run_main(git_repo, prs, scratch) == 0
    message = capsys.readouterr().out.strip()
    assert message == "chore: bump version to 2099.3.4\n\nRelease-PR: #44\nRelease-PR: #45"
    assert release.read_version(git_repo) == "2099.3.4"
    changelog = (git_repo / "CHANGELOG.md").read_text()
    assert "## 2099.3.4\n\n### Changes\n- PR 44 (#44)\n- PR 45 (#45)\n" in changelog

    _git(git_repo, "commit", "-qam", message)
    assert _run_main(git_repo, prs, scratch) == 0
    assert capsys.readouterr().out == ""
    assert _git(git_repo, "status", "--porcelain") == ""


def test_workflow_avoids_the_trigger_github_blocks_on_public_repos() -> None:
    workflow = (REPO / ".github/workflows/release.yml").read_text()
    assert "pull_request_target" not in workflow
    assert "  push:\n    branches: [main]\n" in workflow
