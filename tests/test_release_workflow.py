"""Run the release workflow's own shell steps against a throwaway remote and a stub gh."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parent.parent
WORKFLOW = yaml.safe_load((REPO / ".github/workflows/release.yml").read_text())
RELEASE_FILES = (
    "pyproject.toml", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "CHANGELOG.md", "bin/release.py",
)
GH_STUB = """#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
n=$(wc -l < "$STUB/calls" | tr -d ' ')
[ -f "$STUB/response-$n" ] || n=last
if [ "$(cat "$STUB/response-$n")" = error ]; then echo '{"message":"Server Error"}'; exit 1; fi
while [ "$1" != --jq ]; do shift; done
jq -c "$2" "$STUB/response-$n"
"""

needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")


def _pull(**overrides: object) -> dict:
    pull = {
        "number": 44, "title": "Add $(touch pwned) `id` \"quotes\"", "body": "", "labels": [],
        "merged_at": "2027-01-02T00:00:00Z", "base": {"ref": "main"},
    }
    pull.update(overrides)
    return pull


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Runner:
    """One checkout of a throwaway remote, able to run the workflow's run steps in order."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.origin, self.work, self.stub = tmp / "origin.git", tmp / "work", tmp / "stub"
        self.temp = tmp / "runner-temp"
        for path in (self.work, self.stub, self.temp):
            path.mkdir()
        (self.stub / "gh").write_text(GH_STUB)
        (self.stub / "sleep").write_text("#!/bin/sh\n")
        for name in ("gh", "sleep"):
            (self.stub / name).chmod(0o755)
        for rel in RELEASE_FILES:
            (self.work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.work / rel)
        _git(tmp, "init", "-q", "--bare", str(self.origin))
        _git(self.work, "init", "-q")
        _git(self.work, "checkout", "-q", "-b", "main")
        _git(self.work, "config", "user.name", "t")
        _git(self.work, "config", "user.email", "t@example.com")
        _git(self.work, "add", ".")
        _git(self.work, "commit", "-q", "-m", "merge")
        _git(self.work, "remote", "add", "origin", str(self.origin))
        _git(self.work, "push", "-q", "origin", "main")

    def respond(self, *responses: object) -> None:
        """Queue API responses; the last one repeats."""
        for index, response in enumerate(responses, 1):
            text = response if isinstance(response, str) else json.dumps(response)
            name = "last" if index == len(responses) else str(index)
            (self.stub / f"response-{name}").write_text(text)

    def run(self) -> subprocess.CompletedProcess:
        """Run the lookup step, then the release step only when its condition would allow it."""
        steps = {step["id"]: step for step in WORKFLOW["jobs"]["release"]["steps"] if "id" in step}
        output = self.tmp / "github-output"
        output.write_text("")
        env = {
            **os.environ, "PATH": f"{self.stub}{os.pathsep}{os.environ['PATH']}", "STUB": str(self.stub),
            "RUNNER_TEMP": str(self.temp), "GITHUB_OUTPUT": str(output), "GITHUB_REPOSITORY": "o/r",
            "GITHUB_SHA": _git(self.work, "rev-parse", "HEAD"),
        }
        result = self._bash(steps["pr"]["run"], env)
        outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
        assert steps["release"]["if"] == "steps.pr.outputs.number"
        if result.returncode or not outputs.get("number"):
            return result
        return self._bash(steps["release"]["run"], {**env, "PR_NUMBER": outputs["number"]})

    def _bash(self, script: str, env: dict) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-e", "-c", script], cwd=self.work, env=env, capture_output=True, text=True)

    def released(self) -> list[str]:
        log = _git(self.origin, "log", "main", "--format=%(trailers:key=Release-PR,valueonly)")
        return [line for line in log.splitlines() if line]


@pytest.fixture
def runner(tmp_path: Path) -> Runner:
    return Runner(tmp_path)


def test_runs_on_push_to_main_with_a_write_token() -> None:
    """GitHub refuses to start pull_request_target workflows in public repositories by default."""
    # yaml 1.1 reads the bare key `on` as True
    assert WORKFLOW[True] == {"push": {"branches": ["main"]}}
    assert WORKFLOW["permissions"] == {"contents": "write", "pull-requests": "read"}


@needs_jq
def test_merged_pr_is_released_once(runner: Runner) -> None:
    runner.respond([_pull()])
    for _ in range(2):
        result = runner.run()
        assert result.returncode == 0, result.stderr
    assert runner.released() == ["#44"]
    changelog = _git(runner.origin, "show", "main:CHANGELOG.md")
    assert "- Add $(touch pwned) `id` \"quotes\" (#44)" in changelog
    assert not (runner.work / "pwned").exists()


@needs_jq
def test_lookup_retries_until_the_merge_is_visible(runner: Runner) -> None:
    runner.respond("error", [], [_pull(merged_at=None)], [_pull()])
    result = runner.run()
    assert result.returncode == 0, result.stderr
    assert runner.released() == ["#44"]


@needs_jq
@pytest.mark.parametrize(
    "pulls",
    [[], [_pull(base={"ref": "other"})], [_pull(labels=[{"name": "skip-release"}])]],
    ids=["direct-push", "other-base", "skip-release"],
)
def test_nothing_to_release_succeeds_without_a_commit(runner: Runner, pulls: list) -> None:
    runner.respond(pulls)
    result = runner.run()
    assert result.returncode == 0, result.stderr
    assert runner.released() == []


@needs_jq
def test_api_outage_fails_instead_of_skipping_the_release(runner: Runner) -> None:
    runner.respond("error")
    assert runner.run().returncode != 0
    assert runner.released() == []


@needs_jq
def test_second_merge_during_a_release_gets_its_own_version(runner: Runner) -> None:
    runner.respond([_pull(number=44)])
    assert runner.run().returncode == 0
    first = _git(runner.origin, "show", "main:pyproject.toml")
    runner.respond([_pull(number=45)])
    assert runner.run().returncode == 0
    assert runner.released() == ["#45", "#44"]
    assert _git(runner.origin, "show", "main:pyproject.toml") != first
