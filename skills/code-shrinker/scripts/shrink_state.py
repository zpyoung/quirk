#!/usr/bin/env python3
"""Target resolver, token/line counter, and run-state manager for quirk:code-shrinker.

Pure Python 3.9+ stdlib. Counts source/config tokens using `nanolize count-tokens`
when available, falling back to `tiktoken` or a deterministic code-aware tokenizer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

STAGES = [
    {"id": 1, "key": "map", "label": "Target & Map"},
    {"id": 2, "key": "scope", "label": "Scope Gate"},
    {"id": 3, "key": "freeze", "label": "Freeze Checks"},
    {"id": 4, "key": "rewrite", "label": "Clean-Room Rewrite"},
    {"id": 5, "key": "verify", "label": "Verify & Unify"},
    {"id": 6, "key": "deliver", "label": "Deliver"},
]

VALID_STATES = {"out", "dim", "ready", "wrote", "pass", "fail", "kept"}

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

    if name in LOCKFILE_NAMES or ext in BINARY_EXTS or ".min." in name or "/dist/" in low or low.startswith("dist/"):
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
    try:
        import tiktoken  # type: ignore # noqa: F401
        return "tiktoken"
    except Exception:
        return "heuristic"


def count_text_tokens(text: str, backend: str = "heuristic") -> int:
    """Count tokens for text using tiktoken or deterministic code-aware fallback."""
    if not text:
        return 0
    if backend == "tiktoken":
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


def _resolve_target_files(
    repo: Path,
    target_kind: str,
    target_spec: str,
    base_ref: str | None,
    head_ref: str | None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Resolve any target (range, working tree, PR/MR patch, or files/dirs) into normalized file entries."""
    meta = {"kind": target_kind, "spec": target_spec, "base": base_ref or "", "head": head_ref or ""}
    backend = detect_tokenizer()
    tok_fallback = "tiktoken" if backend == "tiktoken" else "heuristic"
    entries: list[dict[str, Any]] = []

    if target_kind in {"patch", "pr", "mr"}:
        if target_kind == "patch":
            patch_text = Path(target_spec).read_text(errors="ignore")
        elif target_kind == "pr":
            patch_text = subprocess.check_output(["gh", "pr", "diff", target_spec], cwd=str(repo), text=True)
        else:
            patch_text = subprocess.check_output(["glab", "mr", "diff", target_spec, "--raw"], cwd=str(repo), text=True)
        for f in parse_unified_diff(patch_text):
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            deleted_text = "\n".join(f["deleted"])
            add_tok = count_text_tokens(added_text, tok_fallback)
            del_tok = count_text_tokens(deleted_text, tok_fallback)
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
        patch_text = _git(repo, "diff", f"{base_ref}..{head_ref}")
        for f in parse_unified_diff(patch_text):
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            cur_text = _git_file_text(repo, head_ref, rel)
            prev_text = _git_file_text(repo, base_ref, f["old_path"] or rel)
            cur_tok = count_text_tokens(cur_text, tok_fallback)
            prev_tok = count_text_tokens(prev_text, tok_fallback)
            add_tok = count_text_tokens(added_text, tok_fallback)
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
        return entries, meta

    if target_kind == "working":
        patch_text = _git(repo, "diff", "HEAD")
        parsed = parse_unified_diff(patch_text)
        seen_paths = {f["path"] for f in parsed}
        untracked = _git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
        for f in parsed:
            rel = f["path"]
            cat = classify_path(rel)
            added_text = "\n".join(f["added"])
            add_tok = count_text_tokens(added_text, tok_fallback)
            del_tok = count_text_tokens("\n".join(f["deleted"]), tok_fallback)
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
        state = "kept" if is_carry_default else "dim"
        flags: list[str] = []
        if dup_map.get(rel, 0) > 0:
            flags.append(f"{dup_map[rel]} duplicated lines")
        if e["renamed"]:
            flags.append("renamed file")
        if cat == "generated":
            flags.append("generated / lockfile (carried)")
        elif cat == "test":
            flags.append("test suite (freeze candidate)")

        cap = {
            "id": cid,
            "name": Path(rel).name,
            "path": rel,
            "group": gid,
            "category": cat,
            "description": f"{cat.title()} file at {rel}",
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
            "checks": {"passed": 0, "failed": 0, "total": 0},
            "flags": flags,
            "worker": "",
            "notes": "",
        }
        capabilities.append(cap)
        groups_map[gid]["children"].append(cid)

    run_id = hashlib.sha1(f"{project}:{target_kind}:{target_spec}:{time.time()}".encode()).hexdigest()[:8]
    now = _utc_now()
    state_doc: dict[str, Any] = {
        "schema_version": 1,
        "run_id": run_id,
        "project": project,
        "repo": str(repo),
        "target": meta,
        "tokenizer": backend,
        "started_at": now,
        "updated_at": now,
        "status": "awaiting_scope",
        "stage": 2,
        "stages": STAGES,
        "sentence": f"Mapped {len(capabilities)} files across {len(groups_map)} groups. Review scope and choose what to shrink or carry.",
        "scope_submitted": False,
        "scope_decision": None,
        "groups": list(groups_map.values()),
        "capabilities": capabilities,
        "passes": [],
        "activity": [
            {"at": now, "stage": 1, "kind": "info", "text": f"Scanned {target_kind} target ({target_spec}) using {backend} tokenizer."},
            {"at": now, "stage": 2, "kind": "wait", "text": "Waiting for scope selection (keep, rewrite, or carry as original)."},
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

    doc["summary"] = {
        "total_capabilities": len(caps),
        "selected_capabilities": sum(1 for c in caps if c.get("in_scope", True)),
        "carried_capabilities": sum(1 for c in caps if c.get("in_scope", True) and c.get("carry")),
        "state_counts": dict(state_counts),
        "gap_count": gap_count,
        "checks": {"passed": checks_passed, "failed": checks_failed, "total": checks_total},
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

    p_init = sub.add_parser("init", help="Analyze a target and write initial state JSON.")
    p_init.add_argument("--state", required=True, help="Output path for state JSON.")
    p_init.add_argument("--repo", default=".", help="Repository root.")
    p_init.add_argument("--project", default="", help="Display name for the project.")
    p_init.add_argument("--kind", choices=["range", "working", "paths", "patch", "pr", "mr"], required=True)
    p_init.add_argument("--target", required=True, help="Git range, comma-separated paths, patch file, or PR/MR id.")
    p_init.add_argument("--base", default=None)
    p_init.add_argument("--head", default=None)
    p_init.set_defaults(func=cmd_init)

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
