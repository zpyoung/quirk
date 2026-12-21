#!/usr/bin/env python3
"""Local 127.0.0.1 run dashboard and offline HTML report exporter for quirk:code-shrinker.

Pure Python 3.9+ stdlib. Serves the nanolize-inspired star-sky dashboard with live
polling (`/api/state`) and scope submission (`POST /api/scope`), and exports a
zero-network self-contained HTML report (`export`).
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import secrets
import socketserver
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_HTML = SCRIPT_DIR.parent / "assets" / "dashboard.html"

sys.path.insert(0, str(SCRIPT_DIR))
import shrink_state  # noqa: E402


def _safe_json_for_script(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def render_html(state_doc: dict[str, Any], live_token: str | None = None) -> str:
    """Inject state JSON (and optional live polling token) into dashboard.html."""
    template = ASSET_HTML.read_text(encoding="utf-8")
    live_js = (
        f"window.__SHRINK_LIVE__ = {json.dumps({'token': live_token})};"
        if live_token
        else "window.__SHRINK_LIVE__ = null;"
    )
    html = template.replace("__SHRINK_STATE_JSON__", _safe_json_for_script(state_doc), 1)
    html = html.replace("__SHRINK_LIVE_CONFIG__", live_js, 1)
    return html


def apply_scope_decision(state_path: Path, decision: dict[str, Any]) -> dict[str, Any]:
    """Persist capability actions (reduce/redesign/freeze/remove), redesign approvals, and execution mode."""
    doc = json.loads(state_path.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in doc.get("capabilities", [])}
    mode = decision.get("mode", "cleanroom")
    if mode == "shrink":
        mode = "cleanroom"

    for item in decision.get("capabilities", []):
        cap = by_id.get(item.get("id"))
        if not cap:
            continue
        action = item.get("action")
        if action not in shrink_state.VALID_ACTIONS:
            in_scope = bool(item.get("in_scope", True))
            carry = bool(item.get("carry", False))
            action = "remove" if not in_scope else ("freeze" if carry else "reduce")
        cap["action"] = action
        cap["in_scope"] = action != "remove"
        cap["carry"] = action == "freeze"
        if "selected_option" in item:
            cap["selected_option"] = str(item.get("selected_option") or "")
        if action == "remove":
            cap["state"] = "out"
            cap["tokens_after"] = 0
            cap["lines_after"] = 0
        elif action == "freeze":
            cap["state"] = "kept"
            cap["carry_reason"] = cap.get("carry_reason") or "frozen by owner"
            cap["tokens_after"] = cap.get("tokens_before", 0)
            cap["lines_after"] = cap.get("lines_before", 0)
        else:
            cap["state"] = "dim"
            cap["tokens_after"] = None
            cap["lines_after"] = None

    if "selected_redesigns" in decision:
        approved = set(decision.get("selected_redesigns") or [])
        for r in doc.get("redesigns", []):
            r["selected"] = r.get("id") in approved

    doc["execution_mode"] = mode
    doc["scope_submitted"] = True
    doc["scope_decision"] = decision
    approved_n = sum(1 for r in doc.get("redesigns", []) if r.get("selected"))
    if mode == "audit_only":
        doc["status"] = "audit_only"
        doc["stage"] = 6
        doc["sentence"] = "Audit complete. Capability scope & redesign selections saved without rewriting code."
    elif mode == "direct":
        doc["status"] = "running"
        doc["stage"] = 4
        doc["sentence"] = f"Scope locked (direct refactor, {approved_n} redesigns approved). Freezing checks for surviving capabilities."
    else:
        doc["status"] = "running"
        doc["stage"] = 4
        doc["sentence"] = f"Scope locked (clean-room, {approved_n} redesigns approved). Freezing checks for surviving capabilities."
    counts = {a: sum(1 for c in doc.get("capabilities", []) if c.get("action") == a) for a in ("reduce", "redesign", "freeze", "remove")}
    doc.setdefault("activity", []).append({
        "at": shrink_state._utc_now(),
        "stage": doc["stage"],
        "kind": "ok",
        "text": (
            f"Scope submitted ({mode}): {counts['reduce']} reduce, {counts['redesign']} redesign, "
            f"{counts['freeze']} freeze, {counts['remove']} remove; {approved_n} redesign proposals approved."
        ),
    })
    shrink_state._save(state_path, doc)
    return doc


class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def create_server(state_path: Path, host: str = "127.0.0.1", port: int = 0, token: str | None = None):
    """Create a live dashboard HTTPServer bound to localhost."""
    auth_token = token or secrets.token_urlsafe(16)
    scope_event = threading.Event()
    shutdown_event = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _check_token(self) -> bool:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got = (qs.get("token") or [""])[0]
            return secrets.compare_digest(got, auth_token)

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if not self._check_token():
                self._send(403, b"Forbidden: missing or invalid token", "text/plain; charset=utf-8")
                return
            doc = json.loads(state_path.read_text(encoding="utf-8"))
            if parsed.path in {"/", "/index.html"}:
                html = render_html(doc, live_token=auth_token).encode("utf-8")
                self._send(200, html, "text/html; charset=utf-8")
            elif parsed.path == "/api/state":
                self._send(200, json.dumps(doc).encode("utf-8"), "application/json; charset=utf-8")
            else:
                self._send(404, b"Not found", "text/plain; charset=utf-8")

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if not self._check_token():
                self._send(403, b"Forbidden", "text/plain; charset=utf-8")
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if parsed.path == "/api/scope":
                try:
                    decision = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send(400, b"Invalid JSON", "text/plain; charset=utf-8")
                    return
                updated = apply_scope_decision(state_path, decision)
                scope_event.set()
                self._send(200, json.dumps(updated).encode("utf-8"), "application/json; charset=utf-8")
            elif parsed.path == "/api/shutdown":
                self._send(200, b'{"ok":true}', "application/json; charset=utf-8")
                shutdown_event.set()
            else:
                self._send(404, b"Not found", "text/plain; charset=utf-8")

    server = _ThreadedHTTPServer((host, port), Handler)
    return server, auth_token, scope_event, shutdown_event


def cmd_export(args: argparse.Namespace) -> int:
    state_path = Path(args.state).resolve()
    out_path = Path(args.out).resolve()
    doc = json.loads(state_path.read_text(encoding="utf-8"))
    shrink_state.recompute_summary(doc)
    html = render_html(doc, live_token=None)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(json.dumps({"out": str(out_path), "bytes": len(html.encode("utf-8")), "mode": "offline"}, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    state_path = Path(args.state).resolve()
    server, token, scope_event, shutdown_event = create_server(state_path, host=args.host, port=args.port)
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/?token={token}"
    info = {"url": url, "host": args.host, "port": actual_port, "token": token, "pid": os.getpid(), "state": str(state_path)}
    print(json.dumps(info), flush=True)

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    deadline = time.monotonic() + args.timeout if args.timeout > 0 else None
    try:
        while True:
            if shutdown_event.wait(0.2):
                break
            if args.wait_scope and scope_event.is_set():
                time.sleep(0.4)
                break
            if deadline is not None and time.monotonic() >= deadline:
                break
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve live code-shrinker dashboard or export offline HTML.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Render a single-file offline HTML report from state.json.")
    p_exp.add_argument("--state", required=True)
    p_exp.add_argument("--out", required=True)
    p_exp.set_defaults(func=cmd_export)

    p_srv = sub.add_parser("serve", help="Serve the live 127.0.0.1 dashboard.")
    p_srv.add_argument("--state", required=True)
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=0)
    p_srv.add_argument("--wait-scope", action="store_true", help="Exit automatically once scope is submitted.")
    p_srv.add_argument("--timeout", type=int, default=1800, help="Auto-shutdown timeout in seconds (0 = unlimited).")
    p_srv.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
