"""Behavioral boundaries for the isolated review checkout (no project execution)."""

import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "skills/brainstorming/scripts/story-workspace.py"


def helper():
    assert HELPER.is_file(), "isolated review workspace helper has not been implemented"
    spec = importlib.util.spec_from_file_location("story_workspace", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(project, *args):
    return subprocess.check_output(
        ["git", "-C", str(project), *args], stderr=subprocess.STDOUT, text=True
    ).strip()


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "project"
    path.mkdir()
    git(path, "init", "-q")
    git(path, "config", "user.email", "test@example.invalid")
    git(path, "config", "user.name", "Workspace test")
    (path / ".gitignore").write_text(".env\nnode_modules/\n")
    (path / "package.json").write_text(json.dumps({
        "scripts": {"build-storybook": "touch MUST-NOT-RUN"},
        "devDependencies": {"storybook": "8.6.0"},
        "packageManager": "pnpm@10.0.0",
    }))
    (path / ".storybook").mkdir()
    (path / ".storybook/main.ts").write_text("export default {};\n")
    git(path, "add", ".")
    git(path, "commit", "-qm", "clean project")
    return path


def test_inspection_reports_evidence_without_running_or_mutating(project):
    module = helper()
    (project / ".env").write_text("SECRET=not-for-the-review\n")
    before = git(project, "status", "--porcelain")
    evidence = module.inspect(project)
    assert evidence["git"]["revision"] == git(project, "rev-parse", "HEAD")
    assert evidence["git"]["clean"] is True
    assert evidence["storybook"]["config"] == [".storybook/main.ts"]
    assert evidence["package"]["scripts"]["build-storybook"] == "touch MUST-NOT-RUN"
    assert not (project / "MUST-NOT-RUN").exists()
    assert git(project, "status", "--porcelain") == before


def test_prepare_is_detached_independent_and_excludes_ignored_files(project, tmp_path):
    module = helper()
    (project / ".env").write_text("SECRET=private\n")
    (project / "node_modules").mkdir()
    (project / "node_modules/private.txt").write_text("ignored")
    dest = tmp_path / "review"
    revision = git(project, "rev-parse", "HEAD")
    evidence = module.prepare(project, dest)
    assert evidence["revision"] == revision
    assert git(dest, "rev-parse", "HEAD") == revision
    assert git(dest, "branch", "--show-current") == ""
    assert (dest / ".git").is_dir()
    assert not (dest / ".git/objects/info/alternates").exists()
    assert not (dest / ".env").exists()
    assert not (dest / "node_modules").exists()
    assert not (dest / "MUST-NOT-RUN").exists()
    (dest / "package.json").write_text("{}")
    assert "build-storybook" in (project / "package.json").read_text()
    assert git(project, "status", "--porcelain") == ""


@pytest.mark.parametrize("dirty", ["unstaged", "staged", "untracked"])
def test_dirty_inputs_fail_without_creating_destination(project, tmp_path, dirty):
    module = helper()
    if dirty == "untracked":
        (project / "draft.tsx").write_text("unapproved")
    else:
        (project / "package.json").write_text("{}")
        if dirty == "staged":
            git(project, "add", "package.json")
    dest = tmp_path / "review"
    assert module.inspect(project)["git"]["clean"] is False
    with pytest.raises(ValueError, match="clean"):
        module.prepare(project, dest)
    assert not dest.exists()


@pytest.mark.parametrize("existing", ["directory", "file", "dangling-link"])
def test_existing_destination_is_never_overwritten(project, tmp_path, existing):
    module = helper()
    dest = tmp_path / "review"
    if existing == "directory":
        dest.mkdir()
    elif existing == "file":
        dest.write_text("keep")
    else:
        dest.symlink_to(tmp_path / "absent")
    with pytest.raises(ValueError, match="exist"):
        module.prepare(project, dest)
    assert dest.exists() or dest.is_symlink()


def test_plain_project_can_be_inspected_but_requires_clean_snapshot(tmp_path):
    module = helper()
    project = tmp_path / "plain"
    project.mkdir()
    (project / "package.json").write_text("{}")
    assert module.inspect(project)["git"] is None
    with pytest.raises(ValueError, match="snapshot"):
        module.prepare(project, tmp_path / "copy")


def test_nested_project_is_not_silently_expanded_and_destination_cannot_be_inside(project):
    module = helper()
    nested = project / "app"
    nested.mkdir()
    with pytest.raises(ValueError, match="root"):
        module.prepare(nested, project.parent / "review")
    with pytest.raises(ValueError, match="inside"):
        module.prepare(project, project / "review")


def test_tracked_symlink_cannot_escape_isolation(project, tmp_path):
    module = helper()
    (project / "outside").symlink_to(tmp_path)
    git(project, "add", "outside")
    git(project, "commit", "-qm", "unsafe link")
    dest = tmp_path / "review"
    with pytest.raises(ValueError, match="symlink"):
        module.prepare(project, dest)
    assert not dest.exists()


def test_copy_failure_cleans_only_its_own_destination(project, tmp_path, monkeypatch):
    module = helper()
    original = module._git

    def fail_clone(path, *args):
        if "clone" in args:
            raise ValueError("copy failed")
        return original(path, *args)

    monkeypatch.setattr(module, "_git", fail_clone)
    dest = tmp_path / "review"
    with pytest.raises(ValueError, match="copy failed"):
        module.prepare(project, dest)
    assert not dest.exists()
    assert (project / "package.json").is_file()


def test_copy_does_not_inherit_source_object_dependencies(project, tmp_path):
    module = helper()
    shared = tmp_path / "shared"
    git(tmp_path, "clone", "--shared", str(project), str(shared))
    assert (shared / ".git/objects/info/alternates").is_file()
    dest = tmp_path / "review"
    module.prepare(shared, dest)
    assert not (dest / ".git/objects/info/alternates").exists()
    assert git(dest, "show", "HEAD:package.json") == (project / "package.json").read_text()


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_hidden_index_changes_cannot_masquerade_as_clean(project, tmp_path, flag):
    module = helper()
    git(project, "update-index", flag, "package.json")
    (project / "package.json").write_text("{}")
    assert git(project, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="index"):
        module.prepare(project, tmp_path / "review")


def test_even_tracked_ignored_secrets_are_not_copied(project, tmp_path):
    module = helper()
    (project / ".env").write_text("SECRET=private")
    git(project, "add", "--force", ".env")
    git(project, "commit", "-qm", "tracked ignored secret")
    with pytest.raises(ValueError, match="ignored"):
        module.prepare(project, tmp_path / "review")
    assert not (tmp_path / "review").exists()


def test_source_revision_changing_during_copy_invalidates_result(project, tmp_path, monkeypatch):
    module = helper()
    original = module._git

    def move_head(path, *args):
        result = original(path, *args)
        if "clone" in args:
            git(project, "commit", "--allow-empty", "-qm", "concurrent revision")
        return result

    monkeypatch.setattr(module, "_git", move_head)
    with pytest.raises(ValueError, match="changed during"):
        module.prepare(project, tmp_path / "review")
    assert not (tmp_path / "review").exists()


def test_inspection_never_follows_a_manifest_symlink(tmp_path):
    module = helper()
    project = tmp_path / "plain"
    project.mkdir()
    target = tmp_path / "private.json"
    target.write_text('{"secret":"not inspection evidence"}')
    (project / "package.json").symlink_to(target)
    with pytest.raises(ValueError, match="regular file"):
        module.inspect(project)


def test_cli_errors_are_one_json_object(tmp_path):
    helper()
    project = tmp_path / "plain"
    project.mkdir()
    result = subprocess.run(
        ["python3", str(HELPER), "prepare", str(project), str(tmp_path / "copy")],
        capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "snapshot" in json.loads(result.stdout)["error"]
    assert not result.stderr
