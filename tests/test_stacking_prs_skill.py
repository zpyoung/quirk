"""Structural checks for the stacking-prs skill router, its phase references and its trigger evals."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "stacking-prs"
SKILL_PATH = SKILL_DIR / "SKILL.md"
EVALS_PATH = SKILL_DIR / "evals" / "trigger-evals.json"
ANALYZE_TEST = REPO_ROOT / "tests" / "test_stacking_prs_analyze.py"
LAND_PATH = SKILL_DIR / "references" / "land.md"
MANAGE_PATH = SKILL_DIR / "references" / "manage.md"
SPLIT_PATH = SKILL_DIR / "references" / "split.md"

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
PLUGIN_PATH = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/(skills/[A-Za-z0-9_./-]+)")
MERGE_COMMANDS = ("gh pr merge", "gh stack merge", "glab mr merge")
OLD_NAME = "split" + "-branch"


def _frontmatter() -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", SKILL_PATH.read_text(), re.DOTALL)
    assert match is not None, "SKILL.md is missing YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        assert sep, f"unparseable frontmatter line: {line!r}"
        fields[key.strip()] = value.strip()
    return fields


def _markdown_files() -> list[Path]:
    return [SKILL_PATH, *sorted((SKILL_DIR / "references").glob("*.md"))]


def _skill_files() -> list[Path]:
    return sorted(p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def test_frontmatter_has_only_name_and_description() -> None:
    assert set(_frontmatter()) == {"name", "description"}


def test_frontmatter_name_equals_directory() -> None:
    assert _frontmatter()["name"] == SKILL_DIR.name == "stacking-prs"


def test_description_length_and_opening() -> None:
    description = _frontmatter()["description"]
    assert 50 <= len(description) <= 1024
    assert description.startswith("Use when")


def test_description_covers_split_manage_and_land() -> None:
    description = _frontmatter()["description"].lower()
    for phrase in ("split", "stack", "land"):
        assert phrase in description, phrase


@pytest.mark.parametrize("doc", _markdown_files(), ids=lambda p: p.name)
def test_every_relative_link_resolves(doc: Path) -> None:
    for target in LINK.findall(doc.read_text()):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0]
        assert (doc.parent / path).exists(), f"{doc.name}: broken link {target}"


def test_skill_links_the_three_references() -> None:
    body = SKILL_PATH.read_text()
    for name in ("split.md", "manage.md", "land.md"):
        assert f"](references/{name})" in body, name


def test_skill_body_stays_under_150_lines() -> None:
    text = SKILL_PATH.read_text()
    body = text.split("\n---\n", 1)[1]
    assert len(body.splitlines()) < 150


def test_script_paths_exist() -> None:
    found = 0
    for doc in _markdown_files():
        for rel in PLUGIN_PATH.findall(doc.read_text()):
            found += 1
            assert (REPO_ROOT / rel.rstrip(".,;:)")).exists(), f"{doc.name}: missing {rel}"
    assert found, "no ${CLAUDE_PLUGIN_ROOT} script paths found in the skill docs"


def test_docs_name_the_stack_and_restack_scripts() -> None:
    text = "\n".join(doc.read_text() for doc in _markdown_files())
    for name in ("stack.sh", "restack.sh", "analyze.sh", "extract.sh"):
        assert f"${{CLAUDE_PLUGIN_ROOT}}/skills/stacking-prs/scripts/{name}" in text, name


def test_no_skill_file_or_analyze_test_uses_the_old_name() -> None:
    for path in [*_skill_files(), ANALYZE_TEST]:
        assert OLD_NAME not in path.read_text(), path.relative_to(REPO_ROOT)


def test_evidence_strings_are_corrected() -> None:
    text = "\n".join(doc.read_text() for doc in _markdown_files())
    for stale in ("LinearB 2025", "<219", "70-90%"):
        assert stale not in text, stale
    for current in ("Kudrjavets", "LinearB 2026"):
        assert current in text, current


def test_merge_commands_appear_only_on_never_lines() -> None:
    for doc in _markdown_files():
        for number, line in enumerate(doc.read_text().splitlines(), start=1):
            if any(cmd in line for cmd in MERGE_COMMANDS):
                assert "never" in line.lower(), f"{doc.name}:{number} runs a merge command: {line}"


def test_land_states_the_never_merge_rule() -> None:
    lines = [
        line
        for line in LAND_PATH.read_text().splitlines()
        if "never" in line.lower() and any(cmd in line for cmd in MERGE_COMMANDS)
    ]
    assert lines


def test_land_covers_a_merged_anchor_with_several_children() -> None:
    text = LAND_PATH.read_text()
    assert "merged_parents" in text
    assert "branched_stack" in text
    assert "stack.sh --branch <child>" in text


def test_land_fork_flow_always_passes_branch_to_stack_sh() -> None:
    text = LAND_PATH.read_text()
    start = text.index("### Merged anchor with several open children")
    section = text[start : text.index("\n### ", start + 1)]
    runs = re.findall(r"`stack\.sh[^`]*`", section)
    assert runs
    assert all("--branch" in run for run in runs), runs
    assert "from its step 2" in section


def test_manage_fixup_commit_waits_for_plan_approval() -> None:
    text = MANAGE_PATH.read_text()
    start = text.index("### 2. ")
    section = text[start : text.index("\n### 3. ", start)]
    assert section.index("Get approval") < section.index("git commit --fixup")
    assert "git switch" not in section[: section.index("Get approval")]
    for var in ("LAYERS=(", "TS=$(", "MOVED=("):
        assert var in text, var
    assert text.index("LAYERS=(") < text.index("TS=$(") < text.index("MOVED=(")


def test_split_returns_a_retargeted_ready_pr_to_draft() -> None:
    text = SPLIT_PATH.read_text()
    assert re.search(r"gh pr ready \S+ --undo", text)


def test_manage_rebases_never_move_a_backup_branch() -> None:
    text = MANAGE_PATH.read_text()
    assert "GIT_SEQUENCE_EDITOR=:" not in text
    assert "(update-ref|u) refs\\/heads\\/backup\\/" in text
    rebases = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("git rebase") and "--update-refs" in line
    ]
    assert len(rebases) >= 2
    assert all(line.startswith("git rebase -i ") for line in rebases), rebases


def test_manage_backup_filter_deletes_long_and_abbreviated_update_refs() -> None:
    text = MANAGE_PATH.read_text()
    exprs = set(re.findall(r"sed -i\.bak (-E -e '[^']+')", text))
    assert len(exprs) == 1, exprs
    expr = re.fullmatch(r"-E -e '([^']+)'", exprs.pop()).group(1)
    todo = (
        "pick abc123 first\n"
        "update-ref refs/heads/backup/auth-api_20261020_141500\n"
        "u refs/heads/backup/auth-api_20261020_141500\n"
        "update-ref refs/heads/auth-api\n"
        "u refs/heads/auth-ui\n"
    )
    out = subprocess.run(
        ["sed", "-E", "-e", expr], input=todo, text=True, capture_output=True, check=True
    ).stdout
    assert out == (
        "pick abc123 first\nupdate-ref refs/heads/auth-api\nu refs/heads/auth-ui\n"
    )


@pytest.mark.parametrize("abbreviated", ["false", "true"])
def test_manage_documented_fixup_rebase_keeps_backups_in_place(tmp_path: Path, abbreviated: str) -> None:
    # runs manage.md's own command against real git, so the editor hookup is covered, not just the sed
    command = re.search(
        r'^(GIT_SEQUENCE_EDITOR=.*\\\n  git rebase -i --autosquash --update-refs "\$BASE")$',
        MANAGE_PATH.read_text(), re.M,
    )
    assert command is not None
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_EDITOR": "true",
    }

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=tmp_path, env=env, text=True, capture_output=True, check=True,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "commit.gpgsign", "false")
    git("config", "rebase.abbreviateCommands", abbreviated)
    git("commit", "-q", "--allow-empty", "-m", "base")
    for branch in ("lower", "upper"):
        git("switch", "-q", "-c", branch)
        (tmp_path / f"{branch}.txt").write_text("before\n")
        git("add", f"{branch}.txt")
        git("commit", "-q", "-m", branch)
    (tmp_path / "lower.txt").write_text("after\n")
    git("add", "lower.txt")
    git("commit", "-q", "--fixup=" + git("rev-parse", "lower"))
    old = {b: git("rev-parse", b) for b in ("lower", "upper")}
    for branch in old:
        git("branch", f"backup/{branch}_20261020_141500", branch)

    subprocess.run(
        ["bash", "-ec", command.group(1)], cwd=tmp_path,
        env={**env, "BASE": git("rev-parse", "main")}, capture_output=True, text=True, check=True,
    )

    for branch, sha in old.items():
        assert git("rev-parse", branch) != sha
        assert git("rev-parse", f"backup/{branch}_20261020_141500") == sha
    assert git("show", "lower:lower.txt") == "after"
    assert git("rev-list", "--count", "main..upper") == "2"


def test_router_sends_a_merged_parent_to_land_before_split() -> None:
    rows = [line for line in SKILL_PATH.read_text().splitlines() if line.startswith("| `")]
    merged = next(i for i, row in enumerate(rows) if "`merged_parents` is non-empty" in row)
    not_in_stack = next(i for i, row in enumerate(rows) if "`in_stack` is false" in row)
    assert merged < not_in_stack
    assert "land.md#post-merge-sync" in rows[merged]


def test_manage_ts_recovery_ignores_backups_of_prefix_sharing_branches(tmp_path: Path) -> None:
    text = MANAGE_PATH.read_text()
    assert text.count("re-derive") == 1
    para, _, rest = text[text.index("re-derive") :].partition("\n\n")
    block = re.match(r"```bash\n(.*?)```", rest, re.S) if para.endswith(":") else None
    if block:
        snippet = block.group(1)
    else:
        snippet = "\n".join(c for c in re.findall(r"`([^`]+)`", para) if "TS=" in c)
    assert snippet.count("for-each-ref") == 1, snippet

    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    }

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True, capture_output=True)

    def recover() -> str:
        return subprocess.run(
            ["bash", "-c", "LAYERS=(topic)\n" + snippet + '\nprintf %s "$TS"'],
            cwd=tmp_path, env=env, text=True, capture_output=True, check=True,
        ).stdout

    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "init")
    for name in (
        "topic_extra_20261021_120000",
        "topic_2_20261022_000000",
    ):
        git("branch", f"backup/{name}")
    assert recover() == ""
    for name in ("topic", "backup/topic_20261020_141500", "backup/topic_20261019_090000"):
        git("branch", name)
    assert recover() == "20261020_141500"


def test_split_step_4_rebase_ignores_rebase_update_refs() -> None:
    rebases = [
        line
        for line in SPLIT_PATH.read_text().splitlines()
        if line.startswith("git rebase --onto") or line.startswith("git rebase --no-update-refs --onto")
    ]
    assert len(rebases) == 1, rebases
    assert "--no-update-refs" in rebases[0]


def test_every_force_push_in_split_uses_force_if_includes() -> None:
    pushes = [
        line
        for line in SPLIT_PATH.read_text().splitlines()
        if "git push" in line and "--force-with-lease" in line
    ]
    assert pushes
    assert all("--force-if-includes" in line for line in pushes), pushes


def test_split_this_layer_section_restacks_the_layers_above() -> None:
    text = SPLIT_PATH.read_text()
    start = text.index("### Split this layer further")
    section = text[start : text.index("\n### ", start + 1)]
    assert "scripts/restack.sh" in section
    assert "--old-tip" in section


def test_trigger_evals_are_balanced() -> None:
    data = json.loads(EVALS_PATH.read_text())
    assert data["skill_name"] == "stacking-prs"
    queries = data["queries"]
    assert all(set(q) == {"query", "should_trigger"} for q in queries)
    assert all(isinstance(q["query"], str) and q["query"] for q in queries)
    assert sum(q["should_trigger"] is True for q in queries) >= 12
    assert sum(q["should_trigger"] is False for q in queries) >= 12
    assert len({q["query"] for q in queries}) == len(queries)


SEQUENCE_PATH = SKILL_DIR / "references" / "sequence.md"


def test_skill_links_the_sequence_reference() -> None:
    assert "](references/sequence.md" in SKILL_PATH.read_text()


def test_description_mentions_independent_mrs() -> None:
    assert "independent" in _frontmatter()["description"].lower()


def test_split_has_no_unbuilt_off_ramp_f() -> None:
    text = SPLIT_PATH.read_text()
    assert "not built by this skill" not in text
    assert "(F)" not in text


def test_sequence_reference_has_header_marker_and_kinds() -> None:
    text = SEQUENCE_PATH.read_text()
    assert "<!-- stacking-prs:sequence id=" in text
    for kind in ("refactor", "dark-code", "expand", "wiring"):
        assert kind in text, kind


def test_draft_until_bottom_rule_is_scoped_to_stacks() -> None:
    line = next(
        line for line in SKILL_PATH.read_text().splitlines() if "Draft until it's the bottom" in line
    )
    assert "stack" in line.lower()
    assert "sequence" in line.lower()


def test_evals_include_sequence_phrasing() -> None:
    queries = json.loads(EVALS_PATH.read_text())["queries"]
    hits = [
        q for q in queries
        if q["should_trigger"] is True
        and ("independent" in q["query"].lower() or "each target" in q["query"].lower())
    ]
    assert len(hits) >= 2
