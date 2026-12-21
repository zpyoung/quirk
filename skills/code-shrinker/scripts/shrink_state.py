#!/usr/bin/env python3
"""Target resolver, token/line counter, and run-state manager for quirk:code-shrinker.

Pure Python 3.9+ stdlib. Counts source/config tokens using `nanolize count-tokens`
when available, falling back to `tiktoken` or a deterministic code-aware tokenizer.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

STAGES = [
    {"id": 1, "key": "map", "label": "Target & Capabilities"},
    {"id": 2, "key": "redesign", "label": "Redesign Pre-Pass"},
    {"id": 3, "key": "scope", "label": "Scope Gate"},
    {"id": 4, "key": "freeze", "label": "Freeze Checks"},
    {"id": 5, "key": "rewrite", "label": "Rewrite & Unify"},
    {"id": 6, "key": "deliver", "label": "Verify & Deliver"},
]

VALID_STATES = {"out", "dim", "ready", "wrote", "pass", "fail", "kept"}
VALID_ACTIONS = {"reduce", "redesign", "freeze", "remove"}

LOCKFILE_NAMES = {
    "uv.lock",
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "poetry.lock",
    "cargo.lock",
    "go.sum",
    "gemfile.lock",
    "composer.lock",
    "pipfile.lock",
}

BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2",
    ".ttf", ".otf", ".zip", ".gz", ".tar", ".wasm", ".mp4", ".mov", ".exe", ".so", ".dylib",
}

DOC_EXTS = {".md", ".rst", ".txt"}
CONFIG_EXTS = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml"}
TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|[^\sA-Za-z0-9_]")


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def classify_path(rel_path: str) -> str:
    """Classify a repo-relative path into source, config, test, generated, or docs."""
    p = rel_path.replace("\\", "/")
    low = p.lower()
    name = low.rsplit("/", 1)[-1]
    ext = Path(name).suffix

    if name in LOCKFILE_NAMES or ext in BINARY_EXTS or ".min." in name or ".generated." in name or "/dist/" in low or low.startswith("dist/"):
        return "generated"
    if (
        "/__tests__/" in f"/{low}"
        or "/tests/" in f"/{low}"
        or "/test/" in f"/{low}"
        or ".test." in name
        or ".spec." in name
        or name.startswith("test_")
        or name == "conftest.py"
        or "fixture" in name
        or "testfactories" in name
    ):
        return "test"
    if ext in DOC_EXTS:
        return "docs"
    if ext in CONFIG_EXTS or name in {"dockerfile", "makefile", "justfile"}:
        return "config"
    return "source"


def detect_tokenizer() -> str:
    """Return the active tokenizer backend name."""
    if shutil.which("nanolize"):
        return "nanolize"
    if importlib.util.find_spec("tiktoken") is not None:
        return "tiktoken"
    return "heuristic"


def count_text_tokens(text: str, backend: str = "heuristic") -> int:
    """Count tokens for text using nanolize, tiktoken, or deterministic code-aware fallback."""
    if not text:
        return 0
    if backend == "nanolize" and shutil.which("nanolize"):
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
                tf.write(text)
                tmp_path = tf.name
            out = subprocess.check_output(
                ["nanolize", "count-tokens", tmp_path],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            m = re.match(r"(\d+)\s+tokens", out.strip())
            if m:
                return int(m.group(1))
        except Exception:
            pass
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    if backend in {"tiktoken", "nanolize"}:
        try:
            import tiktoken  # type: ignore

            enc = tiktoken.get_encoding("cl100k_base")
            return len(enc.encode(text, disallowed_special=()))
        except Exception:
            pass
    # Split identifiers by camelCase/snake_case sub-pieces so counts track BPE closely.
    total = 0
    for tok in TOKEN_RE.findall(text):
        if len(tok) <= 4:
            total += 1
        else:
            parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|\d+", tok)
            total += max(1, len(parts))
    return total


def parse_pr_mr_ref(kind: str, spec: str) -> dict[str, str]:
    """Parse a GitLab MR or GitHub PR number or full URL into iid, repo_arg, and host."""
    raw = spec.strip()
    if kind == "mr":
        m = re.match(r"^https?://([^/]+)/(.+?)/-/merge_requests/(\d+)(?:/.*)?$", raw)
        if m:
            return {"host": m.group(1), "repo_arg": m.group(2), "iid": m.group(3)}
        return {"host": "", "repo_arg": "", "iid": raw.lstrip("!")}
    if kind == "pr":
        m = re.match(r"^https?://([^/]+)/([^/]+/[^/]+)/pull/(\d+)(?:/.*)?$", raw)
        if m:
            return {"host": m.group(1), "repo_arg": m.group(2), "iid": m.group(3)}
        return {"host": "", "repo_arg": "", "iid": raw.lstrip("#")}
    return {"host": "", "repo_arg": "", "iid": raw}


def _git_has_commit(repo: Path, rev: str) -> bool:
    if not rev:
        return False
    return subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{rev}^{{commit}}"],
        capture_output=True,
    ).returncode == 0


def _ensure_git_commits(repo: Path, *revs: str) -> bool:
    missing = [r for r in revs if r and not _git_has_commit(repo, r)]
    if not missing:
        return True
    proc = subprocess.run(
        ["git", "-C", str(repo), "fetch", "--no-tags", "origin", *missing],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and all(_git_has_commit(repo, r) for r in missing)


def _extract_hunk_lines(text: str, hunks: str) -> list[str]:
    """Extract 1-indexed line ranges like '10-25,40-52' from text."""
    lines = text.splitlines()
    picked: list[str] = []
    for part in hunks.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            lo = max(1, int(a_s))
            hi = min(len(lines), int(b_s))
            picked.extend(lines[lo - 1 : hi])
        else:
            idx = int(part)
            if 1 <= idx <= len(lines):
                picked.append(lines[idx - 1])
    return picked


def count_file_tokens(path: Path, backend: str) -> int:
    """Count tokens in a file on disk."""
    if not path.is_file() or path.suffix.lower() in BINARY_EXTS:
        return 0
    if backend == "nanolize":
        try:
            out = subprocess.check_output(
                ["nanolize", "count-tokens", str(path)],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            m = re.match(r"(\d+)\s+tokens", out.strip())
            if m:
                return int(m.group(1))
        except Exception:
            pass
    try:
        return count_text_tokens(path.read_text(errors="ignore"), backend="tiktoken" if backend == "tiktoken" else "heuristic")
    except OSError:
        return 0


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE)


def _git_file_text(repo: Path, rev: str, rel_path: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{rev}:{rel_path}"],
        capture_output=True,
        text=True,
    )
    return proc.stdout if proc.returncode == 0 else ""


def parse_unified_diff(patch_text: str) -> list[dict[str, Any]]:
    """Parse a unified git diff into per-file records with added/deleted lines."""
    files: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            if cur is not None:
                files.append(cur)
            m = re.match(r"diff --git a/(.*) b/(.*)", line)
            cur = {
                "old_path": m.group(1) if m else "",
                "path": m.group(2) if m else "",
                "added": [],
                "deleted": [],
                "new_file": False,
                "deleted_file": False,
                "renamed": False,
            }
        elif cur is not None:
            if line.startswith("new file mode"):
                cur["new_file"] = True
            elif line.startswith("deleted file mode"):
                cur["deleted_file"] = True
            elif line.startswith("rename from"):
                cur["renamed"] = True
            elif line.startswith(("+++ ", "--- ", "@@ ", "Binary files ")):
                continue
            elif line.startswith("+"):
                cur["added"].append(line[1:])
            elif line.startswith("-"):
                cur["deleted"].append(line[1:])
    if cur is not None:
        files.append(cur)
    return files


def extract_symbols(text: str, ext: str) -> list[str]:
    """Extract top-level exported or public class/function names for capability cards."""
    syms: list[str] = []
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs"}:
        for m in re.finditer(r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|type|interface)\s+([A-Za-z_]\w*)", text):
            syms.append(m.group(1))
    elif ext == ".py":
        for m in re.finditer(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z][A-Za-z0-9_]*)", text, re.M):
            if not m.group(1).startswith("_"):
                syms.append(m.group(1))
    elif ext in {".go", ".rs"}:
        for m in re.finditer(r"^(?:pub\s+)?(?:fn|func|struct|type)\s+([A-Za-z_]\w*)", text, re.M):
            syms.append(m.group(1))
    # Deduplicate preserving order
    seen: set[str] = set()
    return [s for s in syms if not (s in seen or seen.add(s))]


def find_duplicate_blocks(file_lines: dict[str, list[str]], block_size: int = 5) -> dict[str, int]:
    """Count non-empty lines participating in exact repeated blocks of >= block_size lines."""
    seen: dict[tuple[str, ...], str] = {}
    dup_counts: dict[str, int] = defaultdict(int)
    for path, raw_lines in file_lines.items():
        lines = [l.strip() for l in raw_lines if l.strip()]
        if len(lines) < block_size:
            continue
        hit = [False] * len(lines)
        for i in range(len(lines) - block_size + 1):
            blk = tuple(lines[i : i + block_size])
            if blk in seen:
                for j in range(i, i + block_size):
                    hit[j] = True
            else:
                seen[blk] = path
        if any(hit):
            dup_counts[path] = sum(hit)
    return dict(dup_counts)


def group_key_for_path(rel_path: str) -> tuple[str, str]:
    """Derive a sensible capability group id and label from a file path."""
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    if len(parts) <= 1:
        return "root", "Root"
    # Strip common boilerplate leading folders
    idx = 0
    while idx < len(parts) - 2 and parts[idx] in {"src", "app", "packages", "lib", "internal"}:
        idx += 1
    seg = parts[idx] if idx < len(parts) - 1 else parts[0]
    if idx + 1 < len(parts) - 1 and seg in {"routes", "components", "services", "features", "modules"}:
        seg = f"{seg}/{parts[idx + 1]}"
    gid = re.sub(r"[^a-zA-Z0-9_-]+", "-", seg.lower()).strip("-") or "core"
    return gid, seg


def _entries_from_range(repo: Path, base_ref: str, head_ref: str, backend: str) -> list[dict[str, Any]]:
    patch_text = _git(repo, "diff", f"{base_ref}..{head_ref}")
    entries: list[dict[str, Any]] = []
    for f in parse_unified_diff(patch_text):
        rel = f["path"]
        cat = classify_path(rel)
        added_text = "\n".join(f["added"])
        cur_text = _git_file_text(repo, head_ref, rel)
        prev_text = _git_file_text(repo, base_ref, f["old_path"] or rel)
        cur_tok = count_text_tokens(cur_text, backend)
        prev_tok = count_text_tokens(prev_text, backend)
        add_tok = count_text_tokens(added_text, backend)
        entries.append({
            "path": rel,
            "category": cat,
            "added_lines": len(f["added"]),
            "deleted_lines": len(f["deleted"]),
            "tokens_before": max(add_tok, max(0, cur_tok - prev_tok)),
            "net_tokens": cur_tok - prev_tok,
            "symbols": extract_symbols(added_text or cur_text, Path(rel).suffix.lower()),
            "lines_sample": f["added"],
            "renamed": f["renamed"],
        })
    return entries


def _resolve_target_files(
    repo: Path,
    target_kind: str,
    target_spec: str,
    base_ref: str | None,
    head_ref: str | None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Resolve any target (range, working tree, PR/MR patch or URL, or files/dirs) into normalized file entries."""
    meta = {"kind": target_kind, "spec": target_spec, "base": base_ref or "", "head": head_ref or ""}
    backend = detect_tokenizer()
    entries: list[dict[str, Any]] = []

    if target_kind in {"pr", "mr"}:
        ref = parse_pr_mr_ref(target_kind, target_spec)
        repo_flags = ["-R", ref["repo_arg"]] if ref["repo_arg"] else []
        resolved_base = base_ref or ""
        resolved_head = head_ref or ""
        if target_kind == "mr":
            try:
                view = json.loads(
                    subprocess.check_output(
                        ["glab", "mr", "view", ref["iid"], *repo_flags, "--output", "json"],
                        cwd=str(repo),
                        text=True,
                        stderr=subprocess.PIPE,
                    )
                )
                diff_refs = view.get("diff_refs") or {}
                resolved_base = resolved_base or diff_refs.get("base_sha") or ""
                resolved_head = resolved_head or diff_refs.get("head_sha") or view.get("sha") or ""
                if view.get("title"):
                    meta["title"] = str(view["title"])
            except Exception:
                pass
        else:
            try:
                view = json.loads(
                    subprocess.check_output(
                        ["gh", "pr", "view", ref["iid"], *repo_flags, "--json", "baseRefOid,headRefOid,title"],
                        cwd=str(repo),
                        text=True,
                        stderr=subprocess.PIPE,
                    )
                )
                resolved_base = resolved_base or view.get("baseRefOid") or ""
                resolved_head = resolved_head or view.get("headRefOid") or ""
                if view.get("title"):
                    meta["title"] = str(view["title"])
            except Exception:
                pass
        meta["base"], meta["head"] = resolved_base, resolved_head
        if resolved_base and resolved_head and _ensure_git_commits(repo, resolved_base, resolved_head):
            return _entries_from_range(repo, resolved_base, resolved_head, backend), meta
        # Fallback to CLI patch diff if commits are unavailable in local clone.
        if target_kind == "pr":
            patch_text = subprocess.check_output(["gh", "pr", "diff", ref["iid"], *repo_flags], cwd=str(repo), text=True)
        else:
            patch_text = subprocess.check_output(["glab", "mr", "diff", ref["iid"], *repo_flags, "--raw"], cwd=str(repo), text=True)
        for f in parse_unified_diff(patch_text):
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            deleted_text = "\n".join(f["deleted"])
            add_tok = count_text_tokens(added_text, backend)
            del_tok = count_text_tokens(deleted_text, backend)
            entries.append({
                "path": rel,
                "category": cat,
                "added_lines": len(f["added"]),
                "deleted_lines": len(f["deleted"]),
                "tokens_before": add_tok,
                "net_tokens": add_tok - del_tok,
                "symbols": extract_symbols(added_text, Path(rel).suffix.lower()),
                "lines_sample": f["added"],
                "renamed": f["renamed"],
            })
        return entries, meta

    if target_kind == "patch":
        patch_text = Path(target_spec).read_text(errors="ignore")
        for f in parse_unified_diff(patch_text):
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            deleted_text = "\n".join(f["deleted"])
            add_tok = count_text_tokens(added_text, backend)
            del_tok = count_text_tokens(deleted_text, backend)
            entries.append({
                "path": rel,
                "category": cat,
                "added_lines": len(f["added"]),
                "deleted_lines": len(f["deleted"]),
                "tokens_before": add_tok,
                "net_tokens": add_tok - del_tok,
                "symbols": extract_symbols(added_text, Path(rel).suffix.lower()),
                "lines_sample": f["added"],
                "renamed": f["renamed"],
            })
        return entries, meta

    if target_kind == "range":
        rng = target_spec
        if ".." in rng:
            parts = rng.split("...", 1) if "..." in rng else rng.split("..", 1)
            base_ref = base_ref or parts[0] or "HEAD~1"
            head_ref = head_ref or parts[1] or "HEAD"
        else:
            base_ref = base_ref or f"{rng}^"
            head_ref = head_ref or rng
        meta["base"], meta["head"] = base_ref, head_ref
        _ensure_git_commits(repo, base_ref, head_ref)
        return _entries_from_range(repo, base_ref, head_ref, backend), meta

    if target_kind == "working":
        patch_text = _git(repo, "diff", "HEAD")
        parsed = parse_unified_diff(patch_text)
        seen_paths = {f["path"] for f in parsed}
        untracked = _git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
        for f in parsed:
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            add_tok = count_text_tokens(added_text, backend)
            del_tok = count_text_tokens("\n".join(f["deleted"]), backend)
            entries.append({
                "path": rel,
                "category": cat,
                "added_lines": len(f["added"]),
                "deleted_lines": len(f["deleted"]),
                "tokens_before": add_tok,
                "net_tokens": add_tok - del_tok,
                "symbols": extract_symbols(added_text, Path(rel).suffix.lower()),
                "lines_sample": f["added"],
                "renamed": f["renamed"],
            })
        for rel in untracked:
            if not rel or rel in seen_paths:
                continue
            full = repo / rel
            if not full.is_file() or full.suffix.lower() in BINARY_EXTS:
                continue
            txt = full.read_text(errors="ignore")
            lines = txt.splitlines()
            tok = count_file_tokens(full, backend)
            entries.append({
                "path": rel,
                "category": classify_path(rel),
                "added_lines": len(lines),
                "deleted_lines": 0,
                "tokens_before": tok,
                "net_tokens": tok,
                "symbols": extract_symbols(txt, full.suffix.lower()),
                "lines_sample": lines,
                "renamed": False,
            })
        return entries, meta

    # target_kind == "paths": explicit files or directories
    raw_paths = [p.strip() for p in target_spec.split(",") if p.strip()]
    collected: list[Path] = []
    for raw in raw_paths:
        p = Path(raw)
        full = p if p.is_absolute() else (repo / p)
        if full.is_file():
            collected.append(full)
        elif full.is_dir():
            for child in sorted(full.rglob("*")):
                if child.is_file() and ".git" not in child.parts and "node_modules" not in child.parts and "__pycache__" not in child.parts:
                    collected.append(child)
    for full in collected:
        if full.suffix.lower() in BINARY_EXTS:
            continue
        try:
            rel = str(full.relative_to(repo))
        except ValueError:
            rel = str(full)
        txt = full.read_text(errors="ignore")
        lines = txt.splitlines()
        tok = count_file_tokens(full, backend)
        entries.append({
            "path": rel,
            "category": classify_path(rel),
            "added_lines": len(lines),
            "deleted_lines": 0,
            "tokens_before": tok,
            "net_tokens": tok,
            "symbols": extract_symbols(txt, full.suffix.lower()),
            "lines_sample": lines,
            "renamed": False,
        })
    return entries, meta


def build_initial_state(
    project: str,
    repo: Path,
    target_kind: str,
    target_spec: str,
    base_ref: str | None = None,
    head_ref: str | None = None,
) -> dict[str, Any]:
    """Scan the target and build a nanolize-inspired run state JSON document."""
    entries, meta = _resolve_target_files(repo, target_kind, target_spec, base_ref, head_ref)
    backend = detect_tokenizer()

    # Detect exact 5-line duplicate blocks across non-generated files
    dup_input = {e["path"]: e["lines_sample"] for e in entries if e["category"] != "generated"}
    dup_map = find_duplicate_blocks(dup_input)

    # Group files into capability tree nodes
    groups_map: dict[str, dict[str, Any]] = {}
    capabilities: list[dict[str, Any]] = []

    for e in entries:
        rel = e["path"]
        cat = e["category"]
        gid, glabel = group_key_for_path(rel)
        if gid not in groups_map:
            groups_map[gid] = {"id": gid, "label": glabel, "children": []}

        cid = hashlib.sha1(rel.encode()).hexdigest()[:10]
        is_carry_default = cat in {"generated", "docs"}
        action = "freeze" if is_carry_default else "reduce"
        state = "kept" if is_carry_default else "dim"
        flags: list[str] = []
        if dup_map.get(rel, 0) > 0:
            flags.append(f"{dup_map[rel]} duplicated lines")
        if e["renamed"]:
            flags.append("renamed file")
        if cat == "generated":
            flags.append("generated / lockfile (frozen)")
        elif cat == "test":
            flags.append("test suite (freeze candidate)")

        cap = {
            "id": cid,
            "name": Path(rel).name,
            "path": rel,
            "files": [rel],
            "hunks": "",
            "granularity": "file",
            "group": gid,
            "category": cat,
            "description": f"{cat.title()} file at {rel}",
            "action": action,
            "state": state,
            "in_scope": True,
            "carry": is_carry_default,
            "carry_reason": "generated/lockfile" if cat == "generated" else ("documentation" if cat == "docs" else ""),
            "gap": cat == "source" and not any(x["category"] == "test" for x in entries),
            "locked": False,
            "lock_reason": "",
            "tokens_before": e["tokens_before"],
            "tokens_after": e["tokens_before"] if is_carry_default else None,
            "lines_before": e["added_lines"],
            "lines_after": e["added_lines"] if is_carry_default else None,
            "deleted_lines": e["deleted_lines"],
            "symbols": e["symbols"][:16],
            "depends_on": [],
            "options": [],
            "selected_option": "",
            "checks": {"passed": 0, "failed": 0, "total": 0},
            "flags": flags,
            "worker": "",
            "notes": "",
        }
        capabilities.append(cap)
        groups_map[gid]["children"].append(cid)

    file_baseline = [
        {
            "path": e["path"],
            "category": e["category"],
            "tokens_before": e["tokens_before"],
            "lines_before": e["added_lines"],
            "deleted_lines": e["deleted_lines"],
        }
        for e in entries
    ]

    run_id = hashlib.sha1(f"{project}:{target_kind}:{target_spec}:{time.time()}".encode()).hexdigest()[:8]
    now = _utc_now()
    state_doc: dict[str, Any] = {
        "schema_version": 2,
        "run_id": run_id,
        "project": project,
        "repo": str(repo),
        "target": meta,
        "tokenizer": backend,
        "started_at": now,
        "updated_at": now,
        "status": "mapping",
        "stage": 1,
        "stages": STAGES,
        "sentence": f"Mapped {len(capabilities)} files across {len(groups_map)} groups. Decompose capabilities and run Redesign Pre-Pass before Scope Gate.",
        "execution_mode": "cleanroom",
        "scope_submitted": False,
        "scope_decision": None,
        "file_baseline": file_baseline,
        "extra_files": [],
        "repo_delta": None,
        "redesigns": [],
        "groups": list(groups_map.values()),
        "capabilities": capabilities,
        "passes": [],
        "activity": [
            {"at": now, "stage": 1, "kind": "info", "text": f"Scanned {target_kind} target ({target_spec}) using {backend} tokenizer."},
        ],
    }
    return recompute_summary(state_doc)


def recompute_summary(doc: dict[str, Any]) -> dict[str, Any]:
    """Recompute aggregate counts and token/line totals from capability entries."""
    caps = doc.get("capabilities", [])
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "lines_before": 0, "lines_after": 0, "tokens_before": 0, "tokens_after": 0})
    state_counts: dict[str, int] = defaultdict(int)
    gap_count = 0
    checks_passed = checks_failed = checks_total = 0
    diff_passed = diff_failed = diff_total = 0

    for c in caps:
        st = c.get("state", "dim")
        state_counts[st] += 1
        if c.get("gap"):
            gap_count += 1
        cat = c.get("category", "source")
        b = by_cat[cat]
        b["files"] += 1
        lb = int(c.get("lines_before") or 0)
        tb = int(c.get("tokens_before") or 0)
        la = lb if c.get("lines_after") is None else int(c["lines_after"])
        ta = tb if c.get("tokens_after") is None else int(c["tokens_after"])
        if not c.get("in_scope", True):
            la = 0
            ta = 0
        b["lines_before"] += lb
        b["lines_after"] += la
        b["tokens_before"] += tb
        b["tokens_after"] += ta
        chk = c.get("checks") or {}
        checks_passed += int(chk.get("passed") or 0)
        checks_failed += int(chk.get("failed") or 0)
        checks_total += int(chk.get("total") or 0)
        dchk = chk.get("differential") or {}
        diff_passed += int(dchk.get("passed") or 0)
        diff_failed += int(dchk.get("failed") or 0)
        diff_total += int(dchk.get("total") or 0)

    # Nanolize-style rewrite-eligible denominator: source + config, excluding carried files.
    elig_tb = sum(int(c.get("tokens_before") or 0) for c in caps if c.get("category") in {"source", "config"} and c.get("in_scope", True) and not c.get("carry"))
    elig_ta = sum(
        int(c.get("tokens_before") or 0) if c.get("tokens_after") is None else int(c["tokens_after"])
        for c in caps
        if c.get("category") in {"source", "config"} and c.get("in_scope", True) and not c.get("carry")
    )
    elig_lb = sum(int(c.get("lines_before") or 0) for c in caps if c.get("category") in {"source", "config"} and c.get("in_scope", True) and not c.get("carry"))
    elig_la = sum(
        int(c.get("lines_before") or 0) if c.get("lines_after") is None else int(c["lines_after"])
        for c in caps
        if c.get("category") in {"source", "config"} and c.get("in_scope", True) and not c.get("carry")
    )

    tot_tb = sum(v["tokens_before"] for v in by_cat.values())
    tot_ta = sum(v["tokens_after"] for v in by_cat.values())
    tot_lb = sum(v["lines_before"] for v in by_cat.values())
    tot_la = sum(v["lines_after"] for v in by_cat.values())

    def pct_cut(before: int, after: int) -> float:
        return round(100.0 * (before - after) / before, 1) if before > 0 else 0.0

    action_counts: dict[str, int] = defaultdict(int)
    for c in caps:
        act = c.get("action") or ("remove" if not c.get("in_scope", True) else ("freeze" if c.get("carry") else "reduce"))
        c["action"] = act
        action_counts[act] += 1

    redesigns = doc.get("redesigns", [])
    selected_redesign_cut = sum(int(r.get("est_token_cut") or 0) for r in redesigns if r.get("selected"))
    has_tests = any(c.get("category") == "test" for c in caps) or any(f.get("category") == "test" for f in doc.get("file_baseline", []))
    fast_path_recommended = elig_lb <= 300 and not has_tests

    doc["summary"] = {
        "total_capabilities": len(caps),
        "selected_capabilities": sum(1 for c in caps if c.get("in_scope", True)),
        "carried_capabilities": sum(1 for c in caps if c.get("in_scope", True) and c.get("carry")),
        "action_counts": dict(action_counts),
        "state_counts": dict(state_counts),
        "gap_count": gap_count,
        "redesign_count": len(redesigns),
        "selected_redesign_cut": selected_redesign_cut,
        "fast_path_recommended": fast_path_recommended,
        "checks": {
            "passed": checks_passed,
            "failed": checks_failed,
            "total": checks_total,
            "differential_passed": diff_passed,
            "differential_failed": diff_failed,
            "differential_total": diff_total,
        },
        "eligible_source": {
            "tokens_before": elig_tb,
            "tokens_after": elig_ta,
            "token_cut_pct": pct_cut(elig_tb, elig_ta),
            "lines_before": elig_lb,
            "lines_after": elig_la,
            "line_cut_pct": pct_cut(elig_lb, elig_la),
        },
        "all_files": {
            "tokens_before": tot_tb,
            "tokens_after": tot_ta,
            "token_cut_pct": pct_cut(tot_tb, tot_ta),
            "lines_before": tot_lb,
            "lines_after": tot_la,
            "line_cut_pct": pct_cut(tot_lb, tot_la),
        },
        "net_repo_delta": doc.get("repo_delta"),
        "by_category": dict(by_cat),
    }
    doc["updated_at"] = _utc_now()
    return doc


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def _save(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    recompute_summary(doc)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n")
    os.replace(tmp, path)


def cmd_init(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    project = args.project or repo.name
    doc = build_initial_state(project, repo, args.kind, args.target, args.base, args.head)
    out = Path(args.state).resolve()
    _save(out, doc)
    print(json.dumps({"state": str(out), "run_id": doc["run_id"], "summary": doc["summary"]}, indent=2))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    path = Path(args.state).resolve()
    doc = _load(path)
    if args.stage is not None:
        doc["stage"] = args.stage
    if args.status:
        doc["status"] = args.status
    if args.sentence:
        doc["sentence"] = args.sentence
    if args.cap:
        matched = [c for c in doc["capabilities"] if c["id"] == args.cap or c["path"] == args.cap or c["name"] == args.cap]
        if not matched:
            print(f"Capability not found: {args.cap}", file=sys.stderr)
            return 2
        for c in matched:
            if args.cap_state:
                if args.cap_state not in VALID_STATES:
                    print(f"Invalid state: {args.cap_state}", file=sys.stderr)
                    return 2
                c["state"] = args.cap_state
            if args.tokens_after is not None:
                c["tokens_after"] = args.tokens_after
            if args.lines_after is not None:
                c["lines_after"] = args.lines_after
            if args.checks_passed is not None:
                c["checks"]["passed"] = args.checks_passed
            if args.checks_failed is not None:
                c["checks"]["failed"] = args.checks_failed
            if args.checks_total is not None:
                c["checks"]["total"] = args.checks_total
            if args.differential:
                raw_d = args.differential.strip()
                if raw_d.startswith("{"):
                    dobj = json.loads(raw_d)
                    tot = int(dobj.get("total", dobj.get("runs", 0)))
                    pas = int(dobj.get("passed", tot))
                    fld = int(dobj.get("failed", max(0, tot - pas)))
                    c["checks"]["differential"] = {
                        "passed": pas,
                        "failed": fld,
                        "total": tot,
                        "seed": dobj.get("seed", ""),
                        "engine": str(dobj.get("engine", "seeded-fuzz")),
                    }
                elif "/" in raw_d:
                    p_s, t_s = raw_d.split("/", 1)
                    pas, tot = int(p_s), int(t_s)
                    c["checks"]["differential"] = {
                        "passed": pas,
                        "failed": max(0, tot - pas),
                        "total": tot,
                        "seed": "",
                        "engine": "seeded-fuzz",
                    }
                else:
                    print(f"Invalid --differential value (use 'passed/total' or JSON): {raw_d}", file=sys.stderr)
                    return 2
            if args.gap is not None:
                c["gap"] = args.gap == "true"
            if args.worker is not None:
                c["worker"] = args.worker
            if args.note is not None:
                c["notes"] = args.note
    if args.log:
        doc.setdefault("activity", []).append({
            "at": _utc_now(),
            "stage": doc.get("stage", 1),
            "kind": args.log_kind,
            "text": args.log,
        })
    if args.add_pass:
        doc.setdefault("passes", []).append(json.loads(args.add_pass))
    _save(path, doc)
    print(json.dumps({"status": doc["status"], "stage": doc["stage"], "summary": doc["summary"]}, indent=2))
    return 0


def _load_json_arg(spec: str) -> Any:
    p = Path(spec)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(spec)


def cmd_set_capabilities(args: argparse.Namespace) -> int:
    """Replace file-level seed with semantic functional capabilities (optionally auto-counting hunks)."""
    path = Path(args.state).resolve()
    doc = _load(path)
    payload = _load_json_arg(args.spec)
    raw_caps = payload.get("capabilities", payload) if isinstance(payload, dict) else payload
    raw_groups = payload.get("groups") if isinstance(payload, dict) else None
    repo = Path(doc.get("repo", "."))
    backend = doc.get("tokenizer") or detect_tokenizer()
    head_ref = (doc.get("target") or {}).get("head") or ""

    groups_map: dict[str, dict[str, Any]] = {}
    if raw_groups:
        for g in raw_groups:
            groups_map[g["id"]] = {"id": g["id"], "label": g.get("label", g["id"]), "children": []}

    new_caps: list[dict[str, Any]] = []
    for item in raw_caps:
        rel = item.get("path") or (item.get("files") or [""])[0]
        hunks = str(item.get("hunks") or "")
        name = item["name"]
        cid = item.get("id") or hashlib.sha1(f"{name}:{rel}:{hunks}".encode()).hexdigest()[:10]
        gid = item.get("group") or "core"
        glabel = item.get("group_label") or gid.replace("-", " ").title()
        if gid not in groups_map:
            groups_map[gid] = {"id": gid, "label": glabel, "children": []}

        tb = item.get("tokens_before")
        lb = item.get("lines_before")
        if (tb is None or lb is None) and rel:
            src_text = _git_file_text(repo, head_ref, rel) if head_ref else ""
            if not src_text and (repo / rel).is_file():
                src_text = (repo / rel).read_text(errors="ignore")
            picked = _extract_hunk_lines(src_text, hunks) if hunks else src_text.splitlines()
            if lb is None:
                lb = len(picked)
            if tb is None:
                tb = count_text_tokens("\n".join(picked), backend)

        action = item.get("action") or ("freeze" if item.get("carry") else ("remove" if item.get("in_scope") is False else "reduce"))
        if action not in VALID_ACTIONS:
            print(f"Invalid capability action: {action}", file=sys.stderr)
            return 2
        in_scope = action != "remove"
        carry = action == "freeze"
        st = "out" if action == "remove" else ("kept" if action == "freeze" else "dim")
        norm_opts: list[dict[str, Any]] = []
        for opt_idx, opt in enumerate(item.get("options") or [], 1):
            if isinstance(opt, dict):
                oid = str(opt.get("id") or opt.get("label") or f"opt-{opt_idx}")
                olabel = str(opt.get("label") or oid)
                entry: dict[str, Any] = {"id": oid, "label": olabel}
                if opt.get("est_token_cut"):
                    entry["est_token_cut"] = int(opt["est_token_cut"])
                norm_opts.append(entry)
            elif str(opt).strip():
                text = str(opt).strip()
                norm_opts.append({"id": text, "label": text})
        cap = {
            "id": cid,
            "name": name,
            "path": rel,
            "files": item.get("files") or ([rel] if rel else []),
            "hunks": hunks,
            "granularity": item.get("granularity") or ("capability" if hunks or item.get("files") else "capability"),
            "group": gid,
            "category": item.get("category") or (classify_path(rel) if rel else "source"),
            "description": item.get("description") or name,
            "action": action,
            "state": st,
            "in_scope": in_scope,
            "carry": carry,
            "carry_reason": item.get("carry_reason") or "",
            "gap": bool(item.get("gap", False)),
            "locked": bool(item.get("locked", False)),
            "lock_reason": item.get("lock_reason") or "",
            "tokens_before": int(tb or 0),
            "tokens_after": 0 if not in_scope else (int(tb or 0) if carry else None),
            "lines_before": int(lb or 0),
            "lines_after": 0 if not in_scope else (int(lb or 0) if carry else None),
            "deleted_lines": int(item.get("deleted_lines") or 0),
            "symbols": list(item.get("symbols") or [])[:16],
            "depends_on": list(item.get("depends_on") or []),
            "options": norm_opts,
            "selected_option": str(item.get("selected_option") or ""),
            "checks": item.get("checks") or {"passed": 0, "failed": 0, "total": 0},
            "flags": list(item.get("flags") or []),
            "worker": "",
            "notes": str(item.get("notes") or ""),
        }
        new_caps.append(cap)
        groups_map[gid]["children"].append(cid)

    doc["groups"] = [g for g in groups_map.values() if g["children"]]
    doc["capabilities"] = new_caps
    doc["stage"] = max(doc.get("stage", 1), 2)
    doc["status"] = "redesign_prepass"
    doc["sentence"] = f"Decomposed target into {len(new_caps)} functional capabilities across {len(doc['groups'])} groups. Running Redesign Pre-Pass."
    doc.setdefault("activity", []).append({
        "at": _utc_now(),
        "stage": 1,
        "kind": "ok",
        "text": f"Mapped {len(new_caps)} functional capabilities across {len(doc['groups'])} groups.",
    })
    _save(path, doc)
    print(json.dumps({"capabilities": len(new_caps), "groups": len(doc["groups"]), "summary": doc["summary"]}, indent=2))
    return 0


def cmd_set_redesigns(args: argparse.Namespace) -> int:
    """Record Redesign Pre-Pass proposals and advance run state to Stage 3 (Scope Gate)."""
    path = Path(args.state).resolve()
    doc = _load(path)
    payload = _load_json_arg(args.spec)
    raw_items = payload.get("redesigns", payload) if isinstance(payload, dict) else payload
    proposals: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items, 1):
        kind = item.get("kind", "parity")
        rec = bool(item.get("recommended", kind == "parity"))
        pros = [str(x).strip() for x in (item.get("pros") or []) if str(x).strip()]
        cons = [str(x).strip() for x in (item.get("cons") or []) if str(x).strip()]
        default_tradeoff = "" if (pros or cons) else "None (100% behavior & coverage parity)"
        proposals.append({
            "id": item.get("id") or f"redesign-{idx}",
            "title": item["title"],
            "kind": kind if kind in {"parity", "tradeoff"} else "parity",
            "capabilities": list(item.get("capabilities") or []),
            "est_token_cut": int(item.get("est_token_cut") or 0),
            "est_line_cut": int(item.get("est_line_cut") or 0),
            "approach": str(item.get("approach") or ""),
            "pros": pros,
            "cons": cons,
            "tradeoff": str(item.get("tradeoff") or default_tradeoff),
            "coverage_impact": str(item.get("coverage_impact") or "Preserves all checks"),
            "recommended": rec,
            "selected": bool(item.get("selected", rec and kind == "parity")),
        })
    doc["redesigns"] = proposals
    doc["stage"] = 3
    doc["status"] = "awaiting_scope"
    parity_n = sum(1 for p in proposals if p["kind"] == "parity")
    trade_n = sum(1 for p in proposals if p["kind"] == "tradeoff")
    doc["sentence"] = (
        f"Redesign Pre-Pass proposed {parity_n} parity + {trade_n} tradeoff redesigns. "
        "Choose what functionality to reduce, redesign, freeze, or remove."
    )
    doc.setdefault("activity", []).append({
        "at": _utc_now(),
        "stage": 2,
        "kind": "ok",
        "text": f"Redesign Pre-Pass generated {len(proposals)} proposals ({parity_n} parity, {trade_n} tradeoff).",
    })
    doc.setdefault("activity", []).append({
        "at": _utc_now(),
        "stage": 3,
        "kind": "wait",
        "text": "Waiting for capability-level scope & redesign decisions.",
    })
    _save(path, doc)
    print(json.dumps({"redesigns": len(proposals), "stage": doc["stage"], "summary": doc["summary"]}, indent=2))
    return 0


def cmd_remeasure(args: argparse.Namespace) -> int:
    """Re-measure a clean-room or target worktree consistently with init and record a pass."""
    path = Path(args.state).resolve()
    doc = _load(path)
    worktree = Path(args.worktree).resolve()
    backend = doc.get("tokenizer") or detect_tokenizer()
    target = doc.get("target") or {}
    kind = target.get("kind", "working")
    base_ref = target.get("base") or "HEAD"

    file_after: dict[str, dict[str, Any]] = {}
    if kind in {"range", "mr", "pr"} and base_ref:
        patch_text = _git(worktree, "diff", base_ref)
        for f in parse_unified_diff(patch_text):
            rel = f["path"]
            added_text = "\n".join(f["added"])
            deleted_text = "\n".join(f["deleted"])
            cur_file = worktree / rel
            cur_text = cur_file.read_text(errors="ignore") if cur_file.is_file() else ""
            prev_text = _git_file_text(worktree, base_ref, f["old_path"] or rel)
            add_tok = count_text_tokens(added_text, backend)
            del_tok = count_text_tokens(deleted_text, backend)
            net_tok = count_text_tokens(cur_text, backend) - count_text_tokens(prev_text, backend)
            add_ln = len(f["added"])
            del_ln = len(f["deleted"])
            file_after[rel] = {
                "tokens": max(add_tok, max(0, net_tok)),
                "tokens_added": add_tok,
                "tokens_deleted": del_tok,
                "tokens_net": net_tok,
                "lines": add_ln,
                "lines_deleted": del_ln,
                "lines_net": add_ln - del_ln,
                "category": classify_path(rel),
            }
        # Include untracked new files inside worktree
        for rel in _git(worktree, "ls-files", "--others", "--exclude-standard").splitlines():
            if not rel or rel in file_after:
                continue
            full = worktree / rel
            if full.is_file() and full.suffix.lower() not in BINARY_EXTS:
                tok = count_file_tokens(full, backend)
                ln = len(full.read_text(errors="ignore").splitlines())
                file_after[rel] = {
                    "tokens": tok,
                    "tokens_added": tok,
                    "tokens_deleted": 0,
                    "tokens_net": tok,
                    "lines": ln,
                    "lines_deleted": 0,
                    "lines_net": ln,
                    "category": classify_path(rel),
                }
    else:
        tracked = {c.get("path") for c in doc.get("capabilities", []) if c.get("path")}
        tracked |= {f.get("path") for f in doc.get("file_baseline", []) if f.get("path")}
        for rel in sorted(tracked):
            full = worktree / rel
            if full.is_file() and full.suffix.lower() not in BINARY_EXTS:
                tok = count_file_tokens(full, backend)
                ln = len(full.read_text(errors="ignore").splitlines())
                file_after[rel] = {
                    "tokens": tok,
                    "tokens_added": tok,
                    "tokens_deleted": 0,
                    "tokens_net": tok,
                    "lines": ln,
                    "lines_deleted": 0,
                    "lines_net": ln,
                    "category": classify_path(rel),
                }
            else:
                file_after[rel] = {
                    "tokens": 0,
                    "tokens_added": 0,
                    "tokens_deleted": 0,
                    "tokens_net": 0,
                    "lines": 0,
                    "lines_deleted": 0,
                    "lines_net": 0,
                    "category": classify_path(rel),
                }

    cap_override: dict[str, dict[str, int]] = {}
    if args.cap_metrics:
        raw_ov = _load_json_arg(args.cap_metrics)
        if isinstance(raw_ov, dict):
            cap_override = raw_ov

    # Group capabilities by file path so sub-file capabilities can roll up proportionally if no override given.
    caps_by_path: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in doc.get("capabilities", []):
        if c.get("path"):
            caps_by_path[c["path"]].append(c)

    for rel, clist in caps_by_path.items():
        measured = file_after.get(rel, {"tokens": 0, "lines": 0})
        if len(clist) == 1:
            c = clist[0]
            if c["id"] in cap_override:
                c["tokens_after"] = int(cap_override[c["id"]].get("tokens", measured["tokens"]))
                c["lines_after"] = int(cap_override[c["id"]].get("lines", measured["lines"]))
            elif c.get("in_scope", True) and not c.get("carry"):
                c["tokens_after"] = measured["tokens"]
                c["lines_after"] = measured["lines"]
        else:
            # Distribute measured file total across surviving sub-file capabilities proportionally unless overridden.
            active = [c for c in clist if c.get("in_scope", True)]
            fixed_tok = sum(int(c.get("tokens_before") or 0) for c in active if c.get("carry"))
            fixed_ln = sum(int(c.get("lines_before") or 0) for c in active if c.get("carry"))
            rem_tok = max(0, measured["tokens"] - fixed_tok)
            rem_ln = max(0, measured["lines"] - fixed_ln)
            flex = [c for c in active if not c.get("carry") and c["id"] not in cap_override]
            flex_tb = sum(int(c.get("tokens_before") or 0) for c in flex)
            flex_lb = sum(int(c.get("lines_before") or 0) for c in flex)

            def _allocate(total: int, weights: list[float]) -> list[int]:
                if not weights:
                    return []
                raw = [total * w for w in weights]
                base = [int(x) for x in raw]
                leftover = total - sum(base)
                order = sorted(range(len(raw)), key=lambda i: (raw[i] - base[i]), reverse=True)
                for i in order[:max(0, leftover)]:
                    base[i] += 1
                return base

            tok_weights = [(int(c.get("tokens_before") or 0) / flex_tb) if flex_tb > 0 else (1.0 / len(flex)) for c in flex]
            ln_weights = [(int(c.get("lines_before") or 0) / flex_lb) if flex_lb > 0 else (1.0 / len(flex)) for c in flex]
            alloc_tok = dict(zip([c["id"] for c in flex], _allocate(rem_tok, tok_weights)))
            alloc_ln = dict(zip([c["id"] for c in flex], _allocate(rem_ln, ln_weights)))

            for c in clist:
                if c["id"] in cap_override:
                    c["tokens_after"] = int(cap_override[c["id"]].get("tokens", c.get("tokens_before") or 0))
                    c["lines_after"] = int(cap_override[c["id"]].get("lines", c.get("lines_before") or 0))
                elif not c.get("in_scope", True):
                    c["tokens_after"] = 0
                    c["lines_after"] = 0
                elif c.get("carry"):
                    c["tokens_after"] = c.get("tokens_before", 0)
                    c["lines_after"] = c.get("lines_before", 0)
                else:
                    c["tokens_after"] = alloc_tok.get(c["id"], 0)
                    c["lines_after"] = alloc_ln.get(c["id"], 0)

    if args.cap_state:
        for c in doc.get("capabilities", []):
            if c.get("in_scope", True) and not c.get("carry"):
                c["state"] = args.cap_state

    baseline_paths = set(caps_by_path.keys()) | {f.get("path") for f in doc.get("file_baseline", []) if f.get("path")}
    extra_files: list[dict[str, Any]] = []
    for rel in sorted(file_after):
        if rel not in baseline_paths:
            m = file_after[rel]
            extra_files.append({
                "path": rel,
                "category": m.get("category", classify_path(rel)),
                "lines_added": int(m.get("lines", 0)),
                "lines_deleted": int(m.get("lines_deleted", 0)),
                "lines_net": int(m.get("lines_net", 0)),
                "tokens_added": int(m.get("tokens_added", m.get("tokens", 0))),
                "tokens_deleted": int(m.get("tokens_deleted", 0)),
                "tokens_net": int(m.get("tokens_net", m.get("tokens", 0))),
            })
    doc["extra_files"] = extra_files

    if kind in {"range", "mr", "pr"}:
        base_net = sum(int(f.get("lines_before", 0)) - int(f.get("deleted_lines", 0)) for f in doc.get("file_baseline", []))
        if base_net == 0 and not doc.get("file_baseline"):
            base_net = sum(int(c.get("lines_before", 0)) - int(c.get("deleted_lines", 0)) for c in doc.get("capabilities", []))
        tot_add = sum(int(m.get("lines", 0)) for m in file_after.values())
        tot_del = sum(int(m.get("lines_deleted", 0)) for m in file_after.values())
        tot_net = tot_add - tot_del
        src_net = sum(int(m.get("lines_net", 0)) for m in file_after.values() if m.get("category") in {"source", "config"})
        test_add = sum(int(m.get("lines", 0)) for m in file_after.values() if m.get("category") == "test")
        net_cut_pct = round(100.0 * (base_net - tot_net) / base_net, 1) if base_net > 0 else 0.0
        doc["repo_delta"] = {
            "baseline_lines_net": base_net,
            "lines_added": tot_add,
            "lines_deleted": tot_del,
            "lines_net": tot_net,
            "source_lines_net": src_net,
            "test_lines_added": test_add,
            "net_cut_pct": net_cut_pct,
            "extra_files_count": len(extra_files),
        }

    recompute_summary(doc)
    el = doc["summary"]["eligible_source"]
    rd = doc.get("repo_delta")
    if args.pass_label:
        pass_entry: dict[str, Any] = {
            "label": args.pass_label,
            "tokens": el["tokens_after"],
            "lines": el["lines_after"],
            "cut_pct": el["token_cut_pct"],
            "tests": args.tests or f"{doc['summary']['checks']['passed']}/{doc['summary']['checks']['total']}",
            "at": _utc_now(),
        }
        if rd:
            pass_entry["lines_net"] = rd["lines_net"]
            pass_entry["source_lines_net"] = rd["source_lines_net"]
            pass_entry["extra_files_count"] = rd["extra_files_count"]
        doc.setdefault("passes", []).append(pass_entry)
        net_note = ""
        if rd and (rd["lines_deleted"] > 0 or rd["extra_files_count"] > 0):
            sign = "+" if rd["lines_net"] >= 0 else ""
            net_note = f"; repo net {sign}{rd['lines_net']}L ({rd['net_cut_pct']}% net cut, {rd['extra_files_count']} sibling/test files)"
        doc.setdefault("activity", []).append({
            "at": _utc_now(),
            "stage": doc.get("stage", 5),
            "kind": "ok",
            "text": f"Remeasured {args.pass_label}: {el['tokens_after']} eligible tokens ({el['token_cut_pct']}% cut), {el['lines_after']} lines{net_note}.",
        })
    _save(path, doc)
    print(json.dumps({"files": file_after, "extra_files": extra_files, "summary": doc["summary"]}, indent=2))
    return 0


def cmd_count(args: argparse.Namespace) -> int:
    backend = detect_tokenizer()
    results = []
    tot_tokens = 0
    tot_lines = 0
    for raw in args.paths:
        p = Path(raw).resolve()
        files = [p] if p.is_file() else [c for c in sorted(p.rglob("*")) if c.is_file() and ".git" not in c.parts and "node_modules" not in c.parts]
        for f in files:
            if f.suffix.lower() in BINARY_EXTS:
                continue
            tok = count_file_tokens(f, backend)
            ln = len(f.read_text(errors="ignore").splitlines())
            cat = classify_path(str(f))
            tot_tokens += tok
            tot_lines += ln
            results.append({"path": str(f), "category": cat, "lines": ln, "tokens": tok})
    print(json.dumps({"tokenizer": backend, "total_lines": tot_lines, "total_tokens": tot_tokens, "files": results}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze targets and manage code-shrinker run state.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Analyze a target (range, working, paths, patch, PR/MR id or URL) and write state JSON.")
    p_init.add_argument("--state", required=True, help="Output path for state JSON.")
    p_init.add_argument("--repo", default=".", help="Repository root.")
    p_init.add_argument("--project", default="", help="Display name for the project.")
    p_init.add_argument("--kind", choices=["range", "working", "paths", "patch", "pr", "mr"], required=True)
    p_init.add_argument("--target", required=True, help="Git range, comma-separated paths, patch file, or PR/MR id or URL.")
    p_init.add_argument("--base", default=None)
    p_init.add_argument("--head", default=None)
    p_init.set_defaults(func=cmd_init)

    p_caps = sub.add_parser("set-capabilities", help="Replace file seed with functional capabilities (JSON file or inline JSON).")
    p_caps.add_argument("--state", required=True)
    p_caps.add_argument("--spec", required=True, help="Path to JSON file or inline JSON array/object of capabilities.")
    p_caps.set_defaults(func=cmd_set_capabilities)

    p_red = sub.add_parser("set-redesigns", help="Record Redesign Pre-Pass proposals and advance to Scope Gate.")
    p_red.add_argument("--state", required=True)
    p_red.add_argument("--spec", required=True, help="Path to JSON file or inline JSON array/object of redesign proposals.")
    p_red.set_defaults(func=cmd_set_redesigns)

    p_rem = sub.add_parser("remeasure", help="Re-measure worktree tokens/lines consistently with init and record a pass.")
    p_rem.add_argument("--state", required=True)
    p_rem.add_argument("--worktree", required=True, help="Path to clean-room or target worktree.")
    p_rem.add_argument("--pass-label", default="", help="Pass label to append (e.g. 'Pass 1 (Clean-Room)').")
    p_rem.add_argument("--tests", default="", help="Test summary string (e.g. '91/91').")
    p_rem.add_argument("--cap-state", choices=sorted(VALID_STATES), help="Optional state to set on active capabilities.")
    p_rem.add_argument("--cap-metrics", default="", help="Optional JSON mapping cap_id -> {tokens, lines}.")
    p_rem.set_defaults(func=cmd_remeasure)

    p_upd = sub.add_parser("update", help="Update stage, status, capability states, or activity log.")
    p_upd.add_argument("--state", required=True)
    p_upd.add_argument("--stage", type=int)
    p_upd.add_argument("--status")
    p_upd.add_argument("--sentence")
    p_upd.add_argument("--cap", help="Capability id, path, or filename.")
    p_upd.add_argument("--cap-state", choices=sorted(VALID_STATES))
    p_upd.add_argument("--tokens-after", type=int)
    p_upd.add_argument("--lines-after", type=int)
    p_upd.add_argument("--checks-passed", type=int)
    p_upd.add_argument("--checks-failed", type=int)
    p_upd.add_argument("--checks-total", type=int)
    p_upd.add_argument("--differential", help="Differential property test result: 'passed/total' or JSON {passed,total,seed,engine}.")
    p_upd.add_argument("--gap", choices=["true", "false"])
    p_upd.add_argument("--worker")
    p_upd.add_argument("--note")
    p_upd.add_argument("--log")
    p_upd.add_argument("--log-kind", default="info", choices=["info", "ok", "warn", "fail", "wait"])
    p_upd.add_argument("--add-pass", help="JSON object recording a completed pass (label, tokens, lines, tests).")
    p_upd.set_defaults(func=cmd_update)

    p_cnt = sub.add_parser("count", help="Count tokens and lines for files or directories.")
    p_cnt.add_argument("paths", nargs="+")
    p_cnt.set_defaults(func=cmd_count)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
