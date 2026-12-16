"""Structure checks for the code-shrinker skill: frontmatter, links, evals, and sub-skill wiring."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
SKILL_DIR = SKILLS_DIR / "code-shrinker"
SKILL_PATH = SKILL_DIR / "SKILL.md"
REFERENCES_DIR = SKILL_DIR / "references"
EVALS_PATH = SKILL_DIR / "evals" / "trigger-evals.json"

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6} (.+)$", re.MULTILINE)
SUB_SKILL = re.compile(r"\*\*REQUIRED SUB-SKILL:\*\* Use quirk:([a-z0-9-]+)")
FORBIDDEN = ("recharge", "rechargeapps", "merchant-portal", "customcheckout", "PRO-", "!17872", "!18105")


def _frontmatter() -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", SKILL_PATH.read_text(), re.DOTALL)
    assert match, "SKILL.md is missing YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip().strip('"').strip("'")
    return fields


def _markdown_files() -> list[Path]:
    return [SKILL_PATH, *sorted(REFERENCES_DIR.glob("*.md"))]


def _anchor(heading: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", heading.strip().lower())
    return re.sub(r"\s", "-", slug)


def test_frontmatter_has_only_name_and_description() -> None:
    assert set(_frontmatter()) == {"name", "description"}


def test_frontmatter_name_equals_directory() -> None:
    assert _frontmatter()["name"] == SKILL_DIR.name == "code-shrinker"


def test_description_length_and_shape() -> None:
    description = _frontmatter()["description"]
    assert 50 <= len(description) <= 1024
    assert description.startswith("Use when")


def test_description_names_targets_and_neighbours() -> None:
    description = _frontmatter()["description"].lower()
    for token in ("pr", "mr", "branch", "file", "nanolize", "simplifying-safely", "full-code-review", "explaining-code"):
        assert token in description, token


@pytest.mark.parametrize("doc", _markdown_files(), ids=lambda p: p.name)
def test_relative_links_and_anchors_resolve(doc: Path) -> None:
    for target in LINK.findall(doc.read_text()):
        if target.startswith(("http://", "https://", "#")):
            continue
        file_part, _, anchor = target.partition("#")
        resolved = (doc.parent / file_part).resolve()
        assert resolved.is_file(), f"{doc.name} links to missing file {target}"
        if anchor:
            anchors = {_anchor(h) for h in HEADING.findall(resolved.read_text())}
            assert anchor in anchors, f"{doc.name} links to missing anchor {target}"


@pytest.mark.parametrize("doc", _markdown_files(), ids=lambda p: p.name)
def test_no_internal_vocabulary(doc: Path) -> None:
    text = doc.read_text().lower()
    for needle in FORBIDDEN:
        assert needle.lower() not in text, f"{doc.name} mentions {needle!r}"


def test_sub_skills_exist() -> None:
    names = set(SUB_SKILL.findall(SKILL_PATH.read_text()))
    assert names, "Expected at least one REQUIRED SUB-SKILL reference"
    for name in names:
        assert (SKILLS_DIR / name / "SKILL.md").is_file(), name


def test_no_links_into_other_skills_internals() -> None:
    for doc in _markdown_files():
        for target in LINK.findall(doc.read_text()):
            assert not target.startswith("../../"), f"{doc.name} links into another skill: {target}"


def test_references_have_contents_lists() -> None:
    refs = sorted(REFERENCES_DIR.glob("*.md"))
    assert len(refs) >= 2
    for ref in refs:
        assert "## Contents" in ref.read_text().splitlines()[:15], ref.name


def test_trigger_evals_shape_and_boundaries() -> None:
    data = json.loads(EVALS_PATH.read_text())
    assert data["skill"] == "code-shrinker"
    queries = data["queries"]
    assert len(queries) >= 10
    assert len({q["query"] for q in queries}) == len(queries)
    positives = [q for q in queries if q["should_trigger"] is True]
    negatives = [q for q in queries if q["should_trigger"] is False]
    assert len(positives) >= 5
    assert len(negatives) >= 5
