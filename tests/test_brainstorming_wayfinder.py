"""Wayfinder contract tests with an isolated, stateful gh executable."""
import json
import os
from pathlib import Path
import pty
import runpy
import select
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

CLI = Path(__file__).resolve().parents[1] / "skills/brainstorming/scripts/wayfinder.py"
REPO = "example/designs"

FAKE_GH = r'''
import json, os, sys
from pathlib import Path
path = Path(os.environ['FAKE_GITHUB'])
s = json.loads(path.read_text())
args = sys.argv[1:]
assert args[:3] == ['api', '--hostname', 'github.com'], args
method = args[args.index('--method') + 1]
endpoint, = [a for a in args if a == 'user' or a.startswith('repos/')]
endpoint = endpoint.split('?')[0]
base = 'repos/example/designs'
if endpoint == 'user':
    print('{"login":"moderator"}')
    sys.exit()
assert endpoint.startswith(base), args
p = endpoint[len(base):].strip('/').split('/')
issues = s['issues']
issue = issues.get(p[1]) if len(p) > 1 else None
by_id = {v['id']: v for v in issues.values()}
data = json.load(sys.stdin) if '--input' in args else {}
if method == 'GET':
    if p == ['']:
        out = {'id': 17, 'full_name': 'example/designs', 'visibility': s['visibility'], 'has_issues': True}
    elif p == ['issues']:
        out = list(issues.values())
    elif len(p) == 2:
        out = issue
    elif p[2] == 'sub_issues':
        out = [by_id[i] for i in s['children'].get(p[1], [])]
    elif p[2:] == ['dependencies', 'blocked_by']:
        out = [by_id[i] for i in s['blockers'].get(p[1], [])]
    else:
        raise AssertionError(args)
    if '--slurp' in args:
        out = [out[:1], out[1:]]
else:
    s['writes'].append([method, endpoint, data])
    if s.get('reject') == endpoint:
        path.write_text(json.dumps(s))
        sys.exit('gh: simulated rejection (HTTP 403)')
    if p == ['issues']:
        n = len(issues) + 1
        out = issues[str(n)] = dict(data, id=100 + n, number=n, state='open', state_reason=None,
                                    assignees=[], updated_at='initial', comments=0, locked=False,
                                    html_url=f'https://github.com/example/designs/issues/{n}')
    elif len(p) == 2:
        state_changes = data.get('state', issue['state']) != issue['state']
        issue.update({k: v for k, v in data.items() if state_changes or k != 'state_reason'})
        out = issue
    elif p[2] == 'sub_issues':
        assert data.get('replace_parent') is False
        s['children'].setdefault(p[1], []).append(data['sub_issue_id'])
        out = issue
    elif p[2:] == ['dependencies', 'blocked_by']:
        s['blockers'].setdefault(p[1], []).append(data['issue_id'])
        out = by_id[data['issue_id']]
    elif p[2:4] == ['dependencies', 'blocked_by'] and method == 'DELETE':
        s['blockers'][p[1]].remove(int(p[4]))
        out = None
    else:
        raise AssertionError(args)
    path.write_text(json.dumps(s))
    if s.get('lose_create_result') and p == ['issues']:
        sys.exit('simulated connection loss after commit')
if out is not None:
    print(json.dumps(out))
'''


def install_fake_github(tmp_path):
    """Install a stateful local gh double; return subprocess environment and state path."""
    remote = tmp_path / "github.json"
    remote.write_text(json.dumps(dict(issues={}, children={}, blockers={}, writes=[], visibility="private")))
    gh = tmp_path / "gh"
    gh.write_text(f"#!{sys.executable}\n" + FAKE_GH)
    gh.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}", FAKE_GITHUB=str(remote))
    return env, remote


@pytest.fixture
def box(tmp_path):
    env, remote = install_fake_github(tmp_path)
    session = tmp_path / "brainstorm"
    session.mkdir()
    example = {
        "map_id": "cancellation", "destination": "Define cancellation behavior",
        "notes": ["Only billing policy is shared"], "unknowns": [], "exclusions": ["Refunds"],
        "threads": [
            {"id": "access", "title": "Access after cancellation", "question": "When does access end?",
             "type": "discussion", "blocked_by": []},
            {"id": "restore", "title": "Restore renewal", "question": "Can Morgan restore renewal?",
             "type": "research", "blocked_by": ["access"]},
        ],
    }
    export = session / "map.json"
    export.write_text(json.dumps(example))
    events = session / "state/app-events"
    events.parent.mkdir()

    def run(command, *args, ok=True, where=session, input=None):
        result = subprocess.run([sys.executable, str(CLI), command, str(where), *args], env=env,
                                text=True, capture_output=True, input=input, timeout=10)
        if ok:
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)
        assert result.returncode != 0
        return result.stderr

    def answer(preview, selection="approve", kind="submit", step_doc=None):
        steps = session / "state/steps"
        steps.mkdir(exist_ok=True)
        seq = len(list(steps.iterdir())) + 1
        step = f"{seq:04d}-questions"
        (steps / f"{step}.json").write_text(json.dumps(
            preview["approval_step"] if step_doc is None else step_doc))
        event = dict(seq=seq, type=kind, step=step, client_id=f"user-click-{seq}", timestamp=time.time(),
                     payload={"answers": {f"share-{preview['preview_id']}": {"selected": [selection]}}})
        with events.open("a") as f:
            f.write(json.dumps(event) + "\n")

    return run, answer, remote, export, example


def test_decline_missing_and_nonterminal_input_never_write(box):
    run, answer, remote, _, _ = box
    preview = run("preview", "--repo", REPO)
    assert preview["repo"] == REPO and preview["visibility"] == "private"
    assert "When does access end?" in json.dumps(preview["operations"])
    pid = preview["preview_id"]
    answer(preview, kind="draft")
    answer(preview, step_doc={"kind": "questions", "questions": []})
    assert "approval" in run("apply", "--approved", pid, ok=False)
    assert "terminal" in run("apply", "--approved", pid, "--terminal", input=f"approve {pid}\n", ok=False)
    answer(preview)
    answer(preview, "decline")
    assert "declined" in run("apply", "--approved", pid, ok=False)
    assert not json.loads(remote.read_text())["writes"]
    assert run("preview", "--repo", REPO)["preview_id"] != pid


def test_interactive_terminal_confirmation(tmp_path):
    env, remote = install_fake_github(tmp_path)
    session = tmp_path / "session"
    session.mkdir()
    (session / "map.json").write_text(json.dumps({
        "map_id": "maintenance", "destination": "Maintenance window", "notes": [],
        "unknowns": [], "exclusions": [], "threads": [],
    }))
    cmd = [sys.executable, str(CLI)]
    preview = json.loads(subprocess.check_output(cmd + ["preview", str(session), "--repo", REPO], env=env))
    preview_id = preview["preview_id"]
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(cmd + ["apply", str(session), "--approved", preview_id, "--terminal"],
                              env=env, stdin=slave, stderr=slave, stdout=subprocess.PIPE) as proc:
            try:
                prompt = b""
                while not prompt.endswith(b": "):
                    assert select.select([master], [], [], 3)[0], prompt
                    prompt += os.read(master, 65536)
                assert b"Maintenance window" in prompt
                assert not json.loads(remote.read_text())["writes"]
                os.write(master, f"approve {preview_id}\n".encode())
                stdout, _ = proc.communicate(timeout=5)
                assert proc.returncode == 0 and json.loads(stdout)["map_url"].endswith("/issues/1")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def test_approved_sync_resume_and_invalidation(box, tmp_path):
    run, answer, remote, export, example = box

    def sync():
        preview = run("preview", "--repo", REPO)
        answer(preview)
        return run("apply", "--approved", preview["preview_id"])

    promoted = sync()
    assert promoted["map_url"].endswith("/issues/1")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    resumed = run("resume", "--map", promoted["map_url"], where=fresh)
    assert resumed["map_id"] == "cancellation"
    assert {t["id"]: t["ready"] for t in resumed["threads"]} == {"access": True, "restore": False}
    assert run("preview", "--repo", REPO)["operations"] == []
    before = json.loads(remote.read_text())["writes"]
    assert sync()["map_url"] == promoted["map_url"]
    assert json.loads(remote.read_text())["writes"] == before

    example["threads"][0].update(resolution="Access lasts through April", rationale="Morgan already paid")
    export.write_text(json.dumps(example))
    sync()
    resumed = run("resume", "--map", promoted["map_url"], "--thread", "access", where=fresh)
    assert "Morgan already paid" in resumed["thread"]["body"]
    assert {t["id"]: t["ready"] for t in resumed["threads"]}["restore"] is True

    del example["threads"][0]["resolution"], example["threads"][0]["rationale"]
    example["threads"][1].update(exclusion="Renewal is no longer a supported path", blocked_by=[])
    export.write_text(json.dumps(example))
    sync()
    saved = json.loads(remote.read_text())
    assert len(saved["issues"]) == 3
    assert saved["issues"]["2"]["state"] == "open"
    assert saved["issues"]["3"]["state_reason"] == "not_planned"
    assert saved["blockers"]["3"] == []

    example["threads"][0].update(resolution="Keep access to period end", rationale="Morgan already paid")
    example["complete"] = True
    export.write_text(json.dumps(example))
    sync()
    assert run("resume", "--map", promoted["map_url"], where=fresh)["index"]["state"] == "closed"


def sync_map(box):
    run, answer, *_ = box
    preview = run("preview", "--repo", REPO)
    answer(preview)
    return preview, run("apply", "--approved", preview["preview_id"])


@pytest.mark.parametrize("first, second", [("not_planned", "completed"), ("completed", "not_planned")])
def test_closed_reason_switch_previews_reopen_with_new_body_then_close(box, first, second):
    _, _, remote, export, example = box
    thread = example["threads"][0]

    def set_reason(reason):
        for key in ("resolution", "rationale", "exclusion"):
            thread.pop(key, None)
        if reason == "completed":
            thread.update(resolution="Keep access", rationale="Already paid")
        else:
            thread.update(exclusion="No active subscriptions")
        export.write_text(json.dumps(example))

    set_reason(first)
    sync_map(box)
    before = len(json.loads(remote.read_text())["writes"])
    set_reason(second)
    preview, _ = sync_map(box)
    patches = [op["data"] for op in preview["operations"] if op["target"] == "access"]
    assert [data["state"] for data in patches] == ["open", "closed"]
    assert ("## Resolution" if second == "completed" else "## Exclusion") in patches[0]["body"]
    assert patches[1] == {"state": "closed", "state_reason": second}
    saved = json.loads(remote.read_text())
    assert saved["issues"]["2"]["state_reason"] == second
    assert [data for method, endpoint, data in saved["writes"][before:]
            if method == "PATCH" and endpoint.endswith("/issues/2")] == patches


def test_index_previews_new_resolution_links_and_retains_omitted_link(box):
    run, _, remote, export, example = box
    example["threads"][0].update(title="Access [after] cancellation",
                                 resolution="Keep access", rationale="Already paid")
    literal_note = "[Literal note](wayfinder-new:access#resolution)"
    example["notes"] += [literal_note]
    export.write_text(json.dumps(example))
    preview, result = sync_map(box)
    index_ops = [op for op in preview["operations"] if op["target"] == "map"]
    assert any(op.get("bind_issue_urls") == ["access"] and "Access" in op["data"]["body"]
               and "wayfinder-new:access" in op["data"]["body"] for op in index_ops)
    url = result["issues"]["access"]["url"]
    link = rf"[Access \[after\] cancellation]({url}#resolution)"
    body = json.loads(remote.read_text())["issues"]["1"]["body"]
    assert link in body and literal_note in body
    example["threads"] = []
    example["notes"] = ["Updated scope"]
    export.write_text(json.dumps(example))
    sync_map(box)
    assert link in run("resume")["index"]["body"]


def test_map_cannot_complete_with_an_omitted_unattached_open_thread(box):
    run, _, remote, export, example = box
    sync_map(box)
    saved = json.loads(remote.read_text())
    saved["children"]["1"].remove(saved["issues"]["2"]["id"])
    remote.write_text(json.dumps(saved))
    example["threads"] = [dict(example["threads"][1], blocked_by=[], exclusion="No longer offered")]
    example["complete"] = True
    export.write_text(json.dumps(example))
    assert "open" in run("preview", "--repo", REPO, ok=False)
    assert json.loads(remote.read_text())["writes"] == saved["writes"]


def test_resume_marks_other_assignees_not_ready_and_checks_local_issue_ids(box):
    run, _, remote, _, _ = box
    _, result = sync_map(box)
    saved = json.loads(remote.read_text())
    saved["issues"]["2"]["assignees"] = [{"login": "another-user"}]
    remote.write_text(json.dumps(saved))
    assert {t["id"]: t["ready"] for t in run("resume")["threads"]}["access"] is False
    saved["issues"]["2"]["assignees"] = [{"login": "moderator"}]
    remote.write_text(json.dumps(saved))
    assert {t["id"]: t["ready"] for t in run("resume")["threads"]}["access"] is True
    saved["issues"]["1"]["id"] += 100
    remote.write_text(json.dumps(saved))
    assert run("resume", "--map", result["map_url"])["map_id"] == "cancellation"
    assert "recorded issue" in run("resume", ok=False)


@pytest.mark.parametrize("change", ["visibility", "concurrent body", "reject close"])
def test_mutation_rechecks_changes_and_leaves_reopened_body_on_interruption(box, monkeypatch, change):
    run, answer, remote, export, example = box
    thread = example["threads"][0]
    thread["exclusion"] = "No active subscriptions"
    export.write_text(json.dumps(example))
    sync_map(box)
    del thread["exclusion"]
    thread.update(resolution="Keep access", rationale="Already paid")
    export.write_text(json.dumps(example))
    preview = run("preview", "--repo", REPO)
    answer(preview)
    session = export.parent
    ns = runpy.run_path(str(CLI))["apply_command"].__globals__
    original_api = ns["api"]
    monkeypatch.setenv("PATH", f"{remote.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GITHUB", str(remote))
    reads = 0

    def api(path, method="GET", **kwargs):
        nonlocal reads
        if change == "reject close" and method == "PATCH" and kwargs["data"]["state"] == "closed":
            raise ns["GitHubError"](method, path, "simulated close interruption")
        result = original_api(path, method, **kwargs)
        if method == "GET" and path.startswith(f"repos/{REPO}/issues/2/dependencies/blocked_by"):
            reads += 1
            if reads == 2:  # After snapshot, during the last relationship check before PATCH.
                saved = json.loads(remote.read_text())
                if change == "visibility":
                    saved["visibility"] = "public"
                elif change == "concurrent body":
                    saved["issues"]["2"]["body"] += "\n\nA collaborator changed this"
                remote.write_text(json.dumps(saved))
        return result

    before = json.loads(remote.read_text())
    monkeypatch.setitem(ns, "api", api)
    message = {"visibility": "visibility changed", "concurrent body": "changed after approval",
               "reject close": "close interruption"}[change]
    with pytest.raises(ns["WayfinderError"], match=message):
        ns["apply_command"](SimpleNamespace(session=session, approved=preview["preview_id"], terminal=False),
                            session / "wayfinder/preview.json")
    after = json.loads(remote.read_text())
    if change == "reject close":
        assert after["issues"]["2"]["state"] == "open"
        assert "## Resolution" in after["issues"]["2"]["body"]
        assert len(after["writes"]) == len(before["writes"]) + 1
    else:
        assert after["writes"] == before["writes"]
        if change == "concurrent body":
            assert after["issues"]["2"]["body"].endswith("A collaborator changed this")


def test_claimed_issue_and_unsupported_native_write_pause(box):
    run, answer, remote, export, example = box
    saved = json.loads(remote.read_text())
    saved["reject"] = "repos/example/designs/issues/1/sub_issues"
    remote.write_text(json.dumps(saved))
    preview = run("preview", "--repo", REPO)
    answer(preview)
    message = run("apply", "--approved", preview["preview_id"], ok=False)
    assert "attach map" in message and "HTTP 403" in message and "/issues/3" in message
    saved = json.loads(remote.read_text())
    assert len(saved["issues"]) == 3
    del saved["reject"]
    saved["issues"]["2"]["assignees"] = [{"login": "another-user"}]
    remote.write_text(json.dumps(saved))
    assert "claimed" in run("preview", "--repo", REPO, ok=False)
    assert json.loads(remote.read_text())["writes"] == saved["writes"]


def test_preview_renders_authored_markup_as_text(box):
    run, _, remote, export, example = box
    example["threads"][0]["question"] = "</pre><script>alert(1)</script>\n```\n@maintainer"
    export.write_text(json.dumps(example))
    preview = run("preview", "--repo", REPO)
    body = next(op["data"]["body"] for op in preview["operations"] if op["target"] == "access")
    assert "````\n</pre>" in body
    approval_html = preview["approval_step"]["questions"][0]["content_html"]
    assert "<script>" not in approval_html and "&lt;script&gt;" in approval_html
    assert not json.loads(remote.read_text())["writes"]


@pytest.mark.parametrize("change", ["payload", "visibility", "issue"])
def test_stale_approval_never_writes(box, change):
    run, answer, remote, export, example = box
    initial = run("preview", "--repo", REPO)
    answer(initial)
    assert run("apply", "--approved", initial["preview_id"], ok=True)
    example["notes"].append("One approved note")
    export.write_text(json.dumps(example))
    preview = run("preview", "--repo", REPO)
    answer(preview)
    original_remote, original_export = remote.read_text(), export.read_text()
    saved = json.loads(original_remote)
    writes = list(saved["writes"])
    if change == "payload":
        example["destination"] = "Changed destination"
        export.write_text(json.dumps(example))
    elif change == "visibility":
        saved["visibility"] = "public"
    else:
        saved["issues"]["1"]["body"] += "\nConcurrent edit"
    remote.write_text(json.dumps(saved))
    assert "stale" in run("apply", "--approved", preview["preview_id"], ok=False)
    assert json.loads(remote.read_text())["writes"] == writes
    remote.write_text(original_remote)
    export.write_text(original_export)
    assert "preview" in run("apply", "--approved", preview["preview_id"], ok=False)
    assert json.loads(remote.read_text())["writes"] == writes


def test_lost_create_response_reconciles_without_duplicate(box):
    run, answer, remote, _, _ = box
    saved = json.loads(remote.read_text())
    saved["lose_create_result"] = True
    remote.write_text(json.dumps(saved))
    preview = run("preview", "--repo", REPO)
    answer(preview)
    assert "create" in run("apply", "--approved", preview["preview_id"], ok=False)
    saved = json.loads(remote.read_text())
    assert len(saved["issues"]) == 1
    del saved["lose_create_result"]
    remote.write_text(json.dumps(saved))
    assert "preview" in run("apply", "--approved", preview["preview_id"], ok=False)
    recovery = run("preview", "--repo", REPO)
    answer(recovery)
    assert run("apply", "--approved", recovery["preview_id"])["map_url"].endswith("/issues/1")
    assert len(json.loads(remote.read_text())["issues"]) == 3
    assert run("preview", "--repo", REPO)["operations"] == []


def test_export_rejects_a_dependency_cycle(box):
    run, _, remote, export, example = box
    example["threads"][0]["blocked_by"] = ["restore"]
    export.write_text(json.dumps(example))
    assert "cyclic blocker" in run("preview", "--repo", REPO, ok=False)
    assert not json.loads(remote.read_text())["writes"]


@pytest.mark.parametrize("url", ["https://github.com.evil.test/example/designs/issues/1",
                                 "https://github.com/example/designs/issues/1?next=evil"])
def test_resume_accepts_only_github_issue_urls(box, url):
    run, *_ = box
    assert "URL" in run("resume", "--map", url, ok=False)
