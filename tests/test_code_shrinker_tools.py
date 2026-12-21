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
    assert shrink_state.classify_path("src/acp/acp-protocol.generated.ts") == "generated"
    assert shrink_state.classify_path("web/api.generated.d.ts") == "generated"
    assert shrink_state.classify_path("src/Schema.GENERATED.ts") == "generated"
    assert shrink_state.classify_path("tests/api.generated.test.ts") == "generated"
    assert shrink_state.classify_path("docs/api.generated.md") == "generated"
    assert shrink_state.classify_path("config/schema.generated.json") == "generated"
    assert shrink_state.classify_path("src/generated-report.ts") == "source"
    assert shrink_state.classify_path("src/regenerated.ts") == "source"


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
    assert updated["summary"]["checks"] == {
        "passed": 4,
        "failed": 0,
        "total": 4,
        "differential_passed": 0,
        "differential_failed": 0,
        "differential_total": 0,
    }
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

    (repo / "src" / "schema.generated.ts").write_text("export const schema = 1;\n")

    st_paths = tmp_path / "paths.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st_paths), "--repo", str(repo), "--kind", "paths", "--target", "src"],
        check=True,
        capture_output=True,
        text=True,
    )
    doc_p = json.loads(st_paths.read_text())
    assert {c["name"] for c in doc_p["capabilities"]} == {"app.py", "billing.py", "extra.py", "schema.generated.ts"}
    generated = next(c for c in doc_p["capabilities"] if c["name"] == "schema.generated.ts")
    assert (generated["category"], generated["action"], generated["state"], generated["carry"]) == ("generated", "freeze", "kept", True)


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
            assert doc["status"] == "mapping"

        # Submit scope using legacy payload (backward-compatible)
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
            assert updated["stage"] == 4
            assert updated["execution_mode"] == "cleanroom"
            by_name = {c["name"]: c for c in updated["capabilities"]}
            assert by_name["billing.py"]["state"] == "kept"
            assert by_name["billing.py"]["action"] == "freeze"
            assert by_name["README.md"]["state"] == "out"
            assert by_name["README.md"]["action"] == "remove"
            assert scope_event.is_set()
    finally:
        server.shutdown()
        server.server_close()


def test_parse_pr_mr_ref_urls_and_ids() -> None:
    gl = shrink_state.parse_pr_mr_ref(
        "mr",
        "https://gitlab.rechargeapps.net/engineering/customcheckout/-/merge_requests/38461/diffs",
    )
    assert gl == {"host": "gitlab.rechargeapps.net", "repo_arg": "engineering/customcheckout", "iid": "38461"}
    assert shrink_state.parse_pr_mr_ref("mr", "!38461")["iid"] == "38461"

    gh = shrink_state.parse_pr_mr_ref("pr", "https://github.com/acme/widget/pull/42/files")
    assert gh == {"host": "github.com", "repo_arg": "acme/widget", "iid": "42"}
    assert shrink_state.parse_pr_mr_ref("pr", "#42")["iid"] == "42"


def test_capabilities_redesign_prepass_actions_and_remeasure(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path)
    state_path = tmp_path / "state.json"

    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(state_path), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )

    # Decompose src/billing.py into two functional capabilities using hunk auto-counting + keep dead/frozen items
    caps_spec = tmp_path / "caps.json"
    caps_spec.write_text(json.dumps({
        "groups": [
            {"id": "pricing", "label": "Pricing Calculation"},
            {"id": "legacy", "label": "Legacy / Lock"},
        ],
        "capabilities": [
            {
                "id": "cap-a",
                "name": "Primary billing math",
                "path": "src/billing.py",
                "hunks": "1-6",
                "group": "pricing",
                "description": "Computes primary invoice formula",
                "options": [
                    "Keep shared formula",
                    {"id": "opt-unify", "label": "Unify with secondary helper", "est_token_cut": 25},
                ],
            },
            {
                "id": "cap-b",
                "name": "Secondary duplicated math",
                "path": "src/billing.py",
                "hunks": "8-13",
                "group": "pricing",
                "description": "Identical formula duplicated under helper_b",
            },
            {
                "id": "cap-lock",
                "name": "Dependency lockfile",
                "path": "uv.lock",
                "group": "legacy",
                "category": "generated",
                "action": "freeze",
            },
            {
                "id": "cap-dead",
                "name": "Unused readme stub",
                "path": "README.md",
                "group": "legacy",
                "category": "docs",
                "action": "remove",
            },
        ],
    }))
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "set-capabilities", "--state", str(state_path), "--spec", str(caps_spec)],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(state_path.read_text())
    assert doc["stage"] == 2
    assert len(doc["capabilities"]) == 4
    by_id = {c["id"]: c for c in doc["capabilities"]}
    assert by_id["cap-a"]["lines_before"] == 6
    assert by_id["cap-a"]["tokens_before"] > 0
    assert by_id["cap-a"]["options"][0] == {"id": "Keep shared formula", "label": "Keep shared formula"}
    assert by_id["cap-a"]["options"][1]["est_token_cut"] == 25
    assert by_id["cap-b"]["lines_before"] == 6
    assert by_id["cap-dead"]["action"] == "remove"

    # Stage 2: Redesign Pre-Pass
    rd_spec = tmp_path / "redesigns.json"
    rd_spec.write_text(json.dumps([
        {
            "id": "rd-merge",
            "title": "Unify helper_a and helper_b into one formula",
            "kind": "parity",
            "capabilities": ["cap-a", "cap-b"],
            "est_token_cut": 25,
            "est_line_cut": 6,
            "approach": "Extract _calc(x) shared by both exports.",
            "pros": ["Removes duplicated formula", "Zero behavior change"],
            "cons": [],
            "recommended": True,
        },
        {
            "id": "rd-drop-b",
            "title": "Remove helper_b alias entirely",
            "kind": "tradeoff",
            "capabilities": ["cap-b"],
            "est_token_cut": 30,
            "est_line_cut": 7,
            "approach": "Callers import helper_a directly.",
            "pros": ["Deletes extra export"],
            "cons": ["Breaks callers importing helper_b"],
            "recommended": False,
        },
    ]))
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "set-redesigns", "--state", str(state_path), "--spec", str(rd_spec)],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(state_path.read_text())
    assert doc["stage"] == 3
    assert doc["status"] == "awaiting_scope"
    assert len(doc["redesigns"]) == 2
    assert doc["redesigns"][0]["selected"] is True
    assert doc["redesigns"][0]["pros"] == ["Removes duplicated formula", "Zero behavior change"]
    assert doc["redesigns"][0]["cons"] == []
    assert doc["redesigns"][1]["selected"] is False
    assert doc["redesigns"][1]["cons"] == ["Breaks callers importing helper_b"]
    rendered = dashboard.render_html(doc)
    assert "renderProsCons" in rendered
    assert "syncRedesignLocks" in rendered
    assert "redesigned + reduced" in rendered
    assert "Removes duplicated formula" in rendered

    # Stage 3: Apply 4-way capability actions + redesign approval + direct execution mode
    updated = dashboard.apply_scope_decision(state_path, {
        "mode": "direct",
        "selected_redesigns": ["rd-merge"],
        "capabilities": [
            {"id": "cap-a", "action": "redesign", "selected_option": "opt-unify"},
            {"id": "cap-b", "action": "reduce"},
            {"id": "cap-lock", "action": "freeze"},
            {"id": "cap-dead", "action": "remove"},
        ],
    })
    assert updated["execution_mode"] == "direct"
    assert updated["stage"] == 4
    by_id = {c["id"]: c for c in updated["capabilities"]}
    assert by_id["cap-a"]["action"] == "redesign"
    assert by_id["cap-a"]["selected_option"] == "opt-unify"
    assert by_id["cap-b"]["action"] == "reduce"
    assert by_id["cap-lock"]["action"] == "freeze"
    assert by_id["cap-dead"]["action"] == "remove"

    # Stage 5: Shrink src/billing.py in the repo and run `remeasure`
    (repo / "src" / "billing.py").write_text("def helper_a(x):\n    return (x + 1) * 10 - 11\nhelper_b = helper_a\n")
    res = subprocess.run(
        [
            sys.executable, str(SHRINK_STATE), "remeasure",
            "--state", str(state_path),
            "--worktree", str(repo),
            "--pass-label", "Direct Refactor",
            "--tests", "1/1",
            "--cap-state", "pass",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    rem = json.loads(res.stdout)
    assert rem["summary"]["eligible_source"]["lines_after"] == 3
    assert rem["summary"]["eligible_source"]["token_cut_pct"] > 0
    final_doc = json.loads(state_path.read_text())
    assert len(final_doc["passes"]) == 1
    assert final_doc["passes"][0]["label"] == "Direct Refactor"


def test_fast_path_recommended_flag(tmp_path: Path) -> None:
    repo = tmp_path / "tiny-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Tester")
    (repo / "a.py").write_text("x = 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    (repo / "a.py").write_text("x = 1\ny = 2\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "small untested change")

    st = tmp_path / "tiny.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(st.read_text())
    assert doc["summary"]["fast_path_recommended"] is True


def test_remeasure_tracks_net_deletions_and_extra_sibling_files(tmp_path: Path) -> None:
    repo = tmp_path / "seam-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Tester")
    (repo / "ui.js").write_text("\n".join(f"const oldRule{i} = {i};" for i in range(10)) + "\n")
    (repo / "routes.py").write_text("def upload():\n    return 200\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")

    # Original MR duplicates 8 lines of validation in ui.js only
    (repo / "ui.js").write_text(
        "\n".join(f"const oldRule{i} = {i};" for i in range(10)) + "\n"
        + "\n".join(f"const dupRule{i} = {i};" for i in range(8)) + "\n"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "mr adding duplicated js rules")

    st = tmp_path / "seam.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st), "--repo", str(repo), "--kind", "range", "--target", "HEAD~1..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )

    # Cross-boundary redesign: delete all 10 pre-existing + 8 new rules from ui.js (replace with 2-line fetch),
    # add a 3-line /validate endpoint to sibling routes.py, and add a 4-line new test file.
    (repo / "ui.js").write_text("async function validate(p) {\n  return fetch('/validate', { body: p });\n}\n")
    (repo / "routes.py").write_text("def upload():\n    return 200\n\ndef validate():\n    return {'errors': []}\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_validate.py").write_text(
        "def test_validate_ok():\n    assert True\n\ndef test_validate_err():\n    assert True\n"
    )

    res = subprocess.run(
        [
            sys.executable, str(SHRINK_STATE), "remeasure",
            "--state", str(st),
            "--worktree", str(repo),
            "--pass-label", "Pass 3 (POST /validate)",
            "--tests", "2/2",
            "--cap-state", "pass",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    out = json.loads(res.stdout)
    doc = json.loads(st.read_text())

    extra_by_path = {f["path"]: f for f in doc["extra_files"]}
    assert set(extra_by_path.keys()) == {"routes.py", "tests/test_validate.py"}
    assert extra_by_path["routes.py"]["category"] == "source"
    assert extra_by_path["routes.py"]["lines_net"] == 3
    assert extra_by_path["tests/test_validate.py"]["category"] == "test"
    assert extra_by_path["tests/test_validate.py"]["lines_added"] == 5

    rd = doc["summary"]["net_repo_delta"]
    assert rd["baseline_lines_net"] == 8
    assert rd["lines_deleted"] == 10
    assert rd["lines_added"] == 11  # 3 in ui.js + 3 in routes.py + 5 in test_validate.py
    assert rd["lines_net"] == 1
    assert rd["source_lines_net"] == -4  # ui.js (3-10=-7) + routes.py (+3)
    assert rd["test_lines_added"] == 5
    assert rd["net_cut_pct"] == 87.5
    assert rd["extra_files_count"] == 2

    assert doc["passes"][-1]["lines_net"] == 1
    assert doc["passes"][-1]["extra_files_count"] == 2
    assert out["extra_files"] == doc["extra_files"]

    html = dashboard.render_html(doc)
    assert "Outside-baseline sibling &amp; test files" in html
    assert "Repo-wide net delta" in html
    assert "Direct Refactor (Recommended)" in html


def test_update_differential_property_checks(tmp_path: Path) -> None:
    repo = tmp_path / "diff-repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def calc(x):\n    return x * 2\n")
    st = tmp_path / "diff.json"
    subprocess.run(
        [sys.executable, str(SHRINK_STATE), "init", "--state", str(st), "--repo", str(repo), "--kind", "paths", "--target", "calc.py"],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            sys.executable, str(SHRINK_STATE), "update",
            "--state", str(st),
            "--cap", "calc.py",
            "--checks-passed", "4",
            "--checks-total", "4",
            "--differential", json.dumps({"passed": 250, "total": 250, "seed": 42, "engine": "hypothesis"}),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(st.read_text())
    cap = doc["capabilities"][0]
    assert cap["checks"]["differential"] == {
        "passed": 250,
        "failed": 0,
        "total": 250,
        "seed": 42,
        "engine": "hypothesis",
    }
    assert doc["summary"]["checks"]["differential_passed"] == 250
    assert doc["summary"]["checks"]["differential_failed"] == 0
    assert doc["summary"]["checks"]["differential_total"] == 250

    html = dashboard.render_html(doc)
    assert "differential fuzz" in html
    assert "diff fuzz" in html
