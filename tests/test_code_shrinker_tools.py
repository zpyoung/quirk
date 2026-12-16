"""Functional tests for code-shrinker scripts: shrink_state.py and dashboard.py."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "code-shrinker" / "scripts"
SHRINK_STATE = SCRIPTS_DIR / "shrink_state.py"
DASHBOARD = SCRIPTS_DIR / "dashboard.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import dashboard  # noqa: E402
import shrink_state  # noqa: E402


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _init_sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Tester")

    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    # Feature commit touching source, test, lockfile, and docs
    dup_block = "\n".join([
        "def helper_a(x):",
        "    a = x + 1",
        "    b = a * 2",
        "    c = b - 3",
        "    d = c + 4",
        "    return d * 5",
        "",
        "def helper_b(x):",
        "    a = x + 1",
        "    b = a * 2",
        "    c = b - 3",
        "    d = c + 4",
        "    return d * 5",
    ])
    (repo / "src" / "billing.py").write_text(dup_block + "\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_billing.py").write_text("def test_helper_a():\n    assert True\n")
    (repo / "uv.lock").write_text('version = 1\nname = "demo"\n' * 20)
    (repo / "README.md").write_text("# Sample\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "feat: add billing")
    return repo


def test_classify_path_buckets() -> None:
    assert shrink_state.classify_path("src/billing.ts") == "source"
    assert shrink_state.classify_path("deploy/values.yml") == "config"
    assert shrink_state.classify_path("src/__tests__/billing.test.ts") == "test"
    assert shrink_state.classify_path("tests/test_billing.py") == "test"
    assert shrink_state.classify_path("uv.lock") == "generated"
    assert shrink_state.classify_path("packages/app/pnpm-lock.yaml") == "generated"
    assert shrink_state.classify_path("docs/guide.md") == "docs"


def test_init_range_and_update_lifecycle(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path)
    state_path = tmp_path / "state.json"

    res = subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(state_path), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    out = json.loads(res.stdout)
    assert out["summary"]["total_capabilities"] == 4
    doc = json.loads(state_path.read_text())

    by_name = {c["name"]: c for c in doc["capabilities"]}
    assert by_name["uv.lock"]["carry"] is True
    assert by_name["uv.lock"]["state"] == "kept"
    assert by_name["README.md"]["carry"] is True
    assert by_name["billing.py"]["category"] == "source"
    assert by_name["billing.py"]["state"] == "dim"
    assert "helper_a" in by_name["billing.py"]["symbols"]
    assert any("duplicated lines" in f for f in by_name["billing.py"]["flags"])
    assert by_name["test_billing.py"]["category"] == "test"

    # Eligible source excludes uv.lock, README.md, and test_billing.py
    assert doc["summary"]["eligible_source"]["tokens_before"] == by_name["billing.py"]["tokens_before"]
    assert doc["summary"]["all_files"]["tokens_before"] > doc["summary"]["eligible_source"]["tokens_before"]

    # Update capability to pass with reduced tokens/lines + record pass
    subprocess.run(
        [
            sys.executable, str(SHRINK_STATE), "update",
            "--state", str(state_path),
            "--stage", "5", "--status", "succeeded",
            "--cap", "src/billing.py", "--cap-state", "pass",
            "--tokens-after", "10", "--lines-after", "5",
            "--checks-passed", "4", "--checks-total", "4",
            "--gap", "false",
            "--log", "Pass 2 verified",
            "--add-pass", json.dumps({"label": "Pass 2", "tokens": 10, "lines": 5, "cut_pct": 50.0, "tests": "4/4"}),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    updated = json.loads(state_path.read_text())
    assert updated["status"] == "succeeded"
    assert updated["summary"]["eligible_source"]["tokens_after"] == 10
    assert updated["summary"]["eligible_source"]["token_cut_pct"] > 0
    assert updated["summary"]["checks"] == {"passed": 4, "failed": 0, "total": 4}
    assert len(updated["passes"]) == 1


def test_init_paths_and_working_tree(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path)
    (repo / "src" / "extra.py").write_text("def extra_fn():\n    return 42\n")

    st_working = tmp_path / "working.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st_working), "--repo", str(repo), "--kind", "working", "--target", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    doc_w = json.loads(st_working.read_text())
    assert [c["name"] for c in doc_w["capabilities"]] == ["extra.py"]

    st_paths = tmp_path / "paths.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st_paths), "--repo", str(repo), "--kind", "paths", "--target", "src"],
        check=True,
        capture_output=True,
        text=True,
    )
    doc_p = json.loads(st_paths.read_text())
    assert {c["name"] for c in doc_p["capabilities"]} == {"app.py", "billing.py", "extra.py"}


def test_offline_html_export_is_self_contained_and_escapes_script_tags(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path)
    state_path = tmp_path / "state.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(state_path), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    # Inject a closing script tag inside notes to ensure safe escaping
    doc = json.loads(state_path.read_text())
    doc["capabilities"][0]["notes"] = "avoid </script><script>alert(1)</script>"
    state_path.write_text(json.dumps(doc))

    out_html = tmp_path / "report.html"
    subprocess.run(
        [sys.executable, str(DASHBOARD), "export", "--state", str(state_path), "--out", str(out_html)],
        check=True,
        capture_output=True,
        text=True,
    )
    html = out_html.read_text(encoding="utf-8")
    assert "window.__SHRINK_LIVE__ = null;" in html
    assert "__SHRINK_STATE_JSON__" not in html
    assert "</script><script>alert(1)" not in html
    # Zero external http(s) script/link references
    assert not re.search(r'<script[^>]+src=["\']https?://', html, re.I)
    assert not re.search(r'<link[^>]+href=["\']https?://', html, re.I)
    # Embedded JSON parses cleanly back to state
    m = re.search(r'<script id="shrink-bootstrap" type="application/json">(.*?)</script>', html, re.S)
    assert m is not None
    parsed = json.loads(m.group(1).replace("<\\/", "</"))
    assert parsed["project"] == "sample-repo"


def test_live_server_auth_state_and_scope_submission(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path)
    state_path = tmp_path / "state.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(state_path), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    server, token, scope_event, _ = dashboard.create_server(state_path, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # Reject missing/wrong token
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"{base}/api/state")
        assert exc.value.code == 403

        # Valid HTML + state
        with urllib.request.urlopen(f"{base}/?token={token}") as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
            assert token in body

        with urllib.request.urlopen(f"{base}/api/state?token={token}") as resp:
            doc = json.loads(resp.read().decode("utf-8"))
            assert doc["status"] == "awaiting_scope"

        # Submit scope: carry billing.py, drop README.md
        caps = {c["name"]: c["id"] for c in doc["capabilities"]}
        payload = json.dumps({
            "mode": "shrink",
            "capabilities": [
                {"id": caps["billing.py"], "in_scope": True, "carry": True},
                {"id": caps["README.md"], "in_scope": False, "carry": False},
            ],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/scope?token={token}",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            updated = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert updated["scope_submitted"] is True
            assert updated["status"] == "running"
            assert updated["stage"] == 3
            by_name = {c["name"]: c for c in updated["capabilities"]}
            assert by_name["billing.py"]["state"] == "kept"
            assert by_name["README.md"]["state"] == "out"
            assert scope_event.is_set()
    finally:
        server.shutdown()
        server.server_close()
