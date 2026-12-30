#!/usr/bin/env python3
"""Preview, publish or read a selected brainstorming decision map via GitHub Issues."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import html
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unicodedata


REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}")
ISSUE_URL = re.compile(r"https://github\.com/([^/]+/[^/]+)/issues/([1-9][0-9]{0,15})")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
PREVIEW_ID = re.compile(r"[a-f0-9]{16}")
MARKER = re.compile(r"<!-- quirk-wayfinder:1:([a-z0-9-]+):([a-z0-9-]+) -->")
INDEX = "map"
RESOLUTIONS = "\n\n## Completed decisions\n\n"
NEW_LINK = re.compile(r"\]\(wayfinder-new:([a-z0-9-]+)#resolution\)$", re.MULTILINE)
THREAD_TYPES = {"discussion", "research", "prototype", "prerequisite"}
EVENT_LOG = Path("state/app-events")
MAX_EXPORT = 256 * 1024


class WayfinderError(Exception):
    pass


class GitHubError(WayfinderError):
    def __init__(self, method, path, detail, status=None):
        super().__init__(f"{method} {path}: {detail}")
        self.status = status


def dumps(value):
    # JSON escape controls and bidi characters even when the output goes straight to a terminal.
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise WayfinderError("duplicate JSON object key")
        obj[key] = value
    return obj


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def write(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(dumps(value) + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def text(value, field, limit=8000, *, single=False):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs"}
                   and not (c == "\n" and not single) for c in value)):
        raise WayfinderError(f"invalid {field}: expected nonempty plain text (up to {limit} characters)")
    return value


def slug(value, field):
    if not isinstance(value, str) or not SLUG.fullmatch(value):
        raise WayfinderError(f"invalid {field}: expected a lowercase letter/digit/hyphen ID")
    return value


def keys(obj, required, optional, field):
    if not isinstance(obj, dict) or not required <= obj.keys() or obj.keys() - required - optional:
        raise WayfinderError(f"invalid {field}: missing required or unrecognized fields")


def export(session):
    path = session / "map.json"
    if path.stat().st_size > MAX_EXPORT:
        raise WayfinderError("map.json exceeds 256 KiB; share only selected summaries")
    doc = load(path)
    keys(doc, {"map_id", "destination", "notes", "unknowns", "exclusions", "threads"},
         {"complete"}, "map.json")
    slug(doc["map_id"], "map_id")
    text(doc["destination"], "destination", 220, single=True)
    for field in ("notes", "unknowns", "exclusions"):
        if not isinstance(doc[field], list):
            raise WayfinderError(f"{field} must be an array of plain-text summaries")
        for note in doc[field]:
            text(note, field)
    if type(doc.get("complete", False)) is not bool:
        raise WayfinderError("complete must be a boolean")
    if doc.get("complete") and doc["unknowns"]:
        raise WayfinderError("cannot close the map while there are unknowns")
    if not isinstance(doc["threads"], list) or len(doc["threads"]) > 100:
        raise WayfinderError("threads must be an array of up to 100 selected threads")
    threads = {}
    for t in doc["threads"]:
        keys(t, {"id", "title", "question", "type", "blocked_by"},
             {"resolution", "rationale", "exclusion"}, "thread")
        tid = slug(t["id"], "thread id")
        if tid == INDEX or tid in threads:
            raise WayfinderError(f"reserved or duplicate thread id: {tid}")
        threads[tid] = t
        text(t["title"], "thread title", 250, single=True)
        text(t["question"], "question")
        if not isinstance(t["type"], str) or t["type"] not in THREAD_TYPES:
            raise WayfinderError(f"invalid type for {tid}")
        if not isinstance(t["blocked_by"], list):
            raise WayfinderError(f"blocked_by for {tid} must be an array of thread IDs")
        for blocker in t["blocked_by"]:
            slug(blocker, "blocker id")
        if len(set(t["blocked_by"])) != len(t["blocked_by"]):
            raise WayfinderError(f"duplicate blocker for {tid}")
        if ("resolution" in t) != ("rationale" in t) or ("exclusion" in t and "resolution" in t):
            raise WayfinderError(f"{tid} needs both resolution and rationale, or an exclusion")
        for field in ("resolution", "rationale", "exclusion"):
            if field in t:
                text(t[field], field)
        if doc.get("complete") and not settled(t):
            raise WayfinderError(f"cannot close map while {tid} is open")

    visiting, visited = set(), set()

    def visit(tid):
        if tid not in threads or tid in visiting:
            raise WayfinderError(f"missing or cyclic blocker: {tid}")
        if tid not in visited:
            visiting.add(tid)
            for blocker in threads[tid]["blocked_by"]:
                visit(blocker)
            visiting.remove(tid)
            visited.add(tid)

    for tid in threads:
        visit(tid)
    return doc


def settled(thread):
    return "resolution" in thread or "exclusion" in thread


def repo_name(value):
    if not isinstance(value, str) or not REPO.fullmatch(value) or value.split("/")[1] in {".", ".."}:
        raise WayfinderError("repository must be a GitHub OWNER/REPO")
    return value


def api(path, method="GET", *, data=None, pages=False):
    cmd = ["gh", "api", "--hostname", "github.com", "--method", method]
    if pages:
        cmd += ["--paginate", "--slurp"]
    cmd.append(path)
    if data is not None:
        cmd += ["--input", "-"]
    try:
        result = subprocess.run(cmd, input=dumps(data) if data is not None else "",
                                text=True, capture_output=True, timeout=30,
                                env={**os.environ, "GH_PROMPT_DISABLED": "1"})
    except FileNotFoundError as exc:
        raise GitHubError(method, path, "install and authenticate the gh CLI") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(method, path, "timed out; the result is unknown") from exc
    if result.returncode:
        match = re.search(r"\(HTTP ([1-5][0-9]{2})\)", result.stderr)
        status = int(match[1]) if match else None
        detail = f"GitHub returned HTTP {status}" if status else "gh failed; check authentication and connectivity"
        raise GitHubError(method, path, detail, status)
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else None
        if pages:
            if not isinstance(payload, list) or not all(isinstance(page, list) for page in payload):
                raise ValueError("invalid pages")
            return [item for page in payload for item in page]
        return payload
    except ValueError as exc:
        raise GitHubError(method, path, "unexpected response; the result is unknown") from exc


def issue(raw, repo=None):
    if not isinstance(raw, dict):
        raise WayfinderError("unexpected GitHub issue response")
    number, identity, url = raw.get("number"), raw.get("id"), raw.get("html_url")
    match = ISSUE_URL.fullmatch(url) if isinstance(url, str) else None
    if (type(number) is not int or type(identity) is not int or identity <= 0 or not match
            or int(match[2]) != number or (repo and match[1].lower() != repo.lower())
            or raw.get("state") not in ("open", "closed") or "pull_request" in raw):
        raise WayfinderError("unexpected GitHub issue identity or state")
    repo_name(match[1])
    return {"id": identity, "number": number, "url": url, "state": raw["state"],
            "state_reason": raw.get("state_reason"), "title": raw["title"], "body": raw.get("body") or "",
            "assignees": sorted(a["login"].lower() for a in raw["assignees"]),
            "updated_at": raw["updated_at"], "comments": raw["comments"], "locked": raw["locked"]}


def marker(body):
    match = MARKER.fullmatch(body.split("\n", 1)[0])
    return match.groups() if match else (None, None)


class Repository:
    def __init__(self, name):
        self.name = repo_name(name)
        self.base = f"repos/{self.name}"
        self.issues = f"{self.base}/issues"

    def identity(self):
        info = api(self.base)
        if (info["full_name"].lower() != self.name.lower() or type(info["id"]) is not int
                or info["visibility"] not in {"public", "private", "internal"} or not info["has_issues"]):
            raise WayfinderError("repository identity changed or Issues are disabled")
        return {"id": info["id"], "repo": info["full_name"], "visibility": info["visibility"]}

    def get(self, number):
        current = issue(api(f"{self.issues}/{number}"), self.name)
        if current["number"] != number:
            raise WayfinderError("GitHub issue number changed")
        return current

    def related(self, number, relation):
        return sorted((issue(raw) for raw in
                       api(f"{self.issues}/{number}/{relation}?per_page=100", pages=True)),
                      key=lambda entry: entry["id"])

    def discover(self, map_id):
        found = {}
        for raw in api(f"{self.issues}?state=all&per_page=100", pages=True):
            key, tid = marker(raw.get("body") or "")
            if key == map_id and "pull_request" not in raw:
                if tid in found:
                    raise WayfinderError(f"ambiguous remote marker for {tid}; reconcile duplicates before syncing")
                found[tid] = issue(raw, self.name)
        if found and INDEX not in found:
            raise WayfinderError("thread markers exist but their map index is missing")
        children = self.related(found[INDEX]["number"], "sub_issues") if found else []
        by_id = {i["id"]: i for i in found.values()}
        for child in children:
            if child["id"] in by_id and child != by_id[child["id"]]:
                raise WayfinderError("remote changed during discovery; preview again")
        blockers = {tid: self.related(entry["number"], "dependencies/blocked_by")
                    for tid, entry in found.items() if tid != INDEX}
        return found, children, blockers


def fenced(value):
    # Plain text in GitHub: no arbitrary Markdown, mentions or embedded images.
    longest = max((len(run) for run in re.findall(r"`+", value)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{value}\n{fence}"


def desired(doc):
    def entry(key, title, blocks, reason=None):
        body = f"<!-- quirk-wayfinder:1:{doc['map_id']}:{key} -->\n\n" + "\n\n".join(blocks)
        text(body, "rendered issue body", 65000)
        return {"title": title, "body": body, "state": "closed" if reason else "open", "state_reason": reason}

    index = ["## Destination", fenced(doc["destination"])]
    for field in ("notes", "unknowns", "exclusions"):
        if doc[field]:
            index.extend([f"## {field.capitalize()}", fenced("\n\n".join(doc[field]))])
    out = {INDEX: entry(INDEX, f"Decision map: {doc['destination']}", index,
                        "completed" if doc.get("complete") else None)}
    for t in doc["threads"]:
        blocks = [f"Thread type: {t['type']}", "## Decision question", fenced(t["question"])]
        reason = None
        if "resolution" in t:
            reason = "completed"
            blocks.extend(["[Read the resolution](#resolution)", "## Resolution", fenced(t["resolution"]),
                           "## Rationale", fenced(t["rationale"])])
        elif "exclusion" in t:
            reason = "not_planned"
            blocks.extend(["## Exclusion", fenced(t["exclusion"])])
        out[t["id"]] = entry(t["id"], t["title"], blocks, reason)
    return out


def target(found, tid):
    return found[tid]["url"] if tid in found else f"new issue ({tid})"


def resolution_links(doc, found):
    selected = {t["id"] for t in doc["threads"]}
    links = [(t["title"], found[t["id"]]["url"] if t["id"] in found else f"wayfinder-new:{t['id']}")
             for t in doc["threads"] if "resolution" in t]
    old_section = found.get(INDEX, {}).get("body", "").rpartition(RESOLUTIONS)[2].splitlines()
    if old_section and all(line.startswith("- [") and line.endswith("#resolution)") for line in old_section):
        # Omission is not a request to remove a previously indexed decision. Only keep
        # links to verified Wayfinder issues, never copy arbitrary remote Markdown.
        for tid, entry in sorted(found.items()):
            if tid != INDEX and tid not in selected and entry["state"] == "closed" and entry["state_reason"] == "completed":
                if any(line.endswith(f"]({entry['url']}#resolution)") for line in old_section):
                    links.append((entry["title"], entry["url"]))
    return "\n".join(f"- [{link_label(title)}]({url}#resolution)" for title, url in links)


def link_label(title):
    # Escape link labels, including Markdown, images and literal mention syntax.
    return re.sub(r"[!\"#$%&'()*+,\-./:;<=>?\[\\\]^_`{|}~]", r"\\\g<0>", title).replace("@", "&#64;")


def plan(doc, desired_issues, found, children, blockers):
    creates, early, ops, status_ops, index_ops = [], [], [], [], []
    links = resolution_links(doc, found)
    new_links = NEW_LINK.findall(links)
    for tid, wanted in desired_issues.items():
        current = found.get(tid)
        link = target(found, tid)

        def patch(destination, data, before):
            if data:
                operation = dict(action="update", target=tid, issue=link, data=data,
                                 before={k: before[k] for k in data})
                if tid == INDEX and new_links and "body" in data:
                    operation["bind_issue_urls"] = new_links
                destination.append(operation)

        content = {k: wanted[k] for k in ("title", "body")}
        if current is None:
            creates.append(dict(action="create", target=tid, issue=link, data=content))
            current = dict(content, state="open", state_reason=None)
        if tid == INDEX and links:
            # Issue URLs are at most 183 characters under REPO and ISSUE_URL.
            largest = NEW_LINK.sub(f"]({'x' * 183}#resolution)", links) if new_links else links
            text(content["body"] + RESOLUTIONS + largest, "rendered issue body", 65000)
            content = dict(content, body=content["body"] + RESOLUTIONS + links)
        data = {k: v for k, v in content.items() if v != current[k]}
        state, reason = current["state"], current["state_reason"]
        desired_reason = wanted["state_reason"]
        if state == "closed" and (wanted["state"] == "open" or desired_reason != reason):
            reopen = dict(data, state="open", state_reason="reopened")
            patch(early if tid == INDEX else ops, reopen, current)
            current = {**current, **reopen}
            data = {}
        if desired_reason and current["state"] == "open":
            patch(index_ops if tid == INDEX else status_ops,
                  dict(data, state="closed", state_reason=desired_reason), current)
        else:
            patch(index_ops if tid == INDEX else ops, data, current)

    attached = {i["id"] for i in children}
    if len(attached | {found[t]["id"] for t in desired_issues if t != INDEX and t in found}) + sum(
            t not in found for t in desired_issues if t != INDEX) > 100:
        raise WayfinderError("selected threads would exceed GitHub's sub-issue limit")
    managed = {i["id"]: tid for tid, i in found.items() if tid != INDEX}
    if doc.get("complete") and (
            any(tid != INDEX and tid not in desired_issues and i["state"] == "open" for tid, i in found.items())
            or any(i["state"] == "open" and managed.get(i["id"]) not in desired_issues for i in children)):
        raise WayfinderError("cannot close the map with other open threads or children")
    plans_by_tid = {t["id"]: t for t in doc["threads"]}
    for tid in plans_by_tid:
        if tid not in found or found[tid]["id"] not in attached:
            ops.append(dict(action="attach", target=INDEX, issue=target(found, INDEX),
                            related=tid, link=target(found, tid)))
    dependency_ops = []
    for tid, t in plans_by_tid.items():
        current = {managed[i["id"]] for i in blockers.get(tid, []) if i["id"] in managed}
        unresolved = [i["url"] for i in blockers.get(tid, [])
                      if i["id"] not in managed and not satisfied(i)]
        if "resolution" in t and unresolved:
            raise WayfinderError(f"cannot resolve {tid} while external blockers are unresolved: {', '.join(unresolved)}")
        if "resolution" in t and any("resolution" not in plans_by_tid[item] for item in t["blocked_by"]):
            raise WayfinderError(f"cannot resolve {tid} before its blockers are resolved")
        intended = set(t["blocked_by"])
        for action, changed in (("unblock", current - intended), ("block", intended - current)):
            dependency_ops.extend(dict(action=action, target=tid, issue=target(found, tid),
                                       related=related, link=target(found, related)) for related in sorted(changed))
    # Remove outdated edges before adding new ones. Close the map only after its children.
    return (creates + early + ops + sorted(dependency_ops, key=lambda op: op["action"] == "block")
            + status_ops + index_ops)


def satisfied(entry):
    return entry["state"] == "closed" and entry["state_reason"] != "not_planned"


def involved(op):
    return [op["target"]] + ([op["related"]] if "related" in op else [])


def check_claims(ops, found):
    claimed = {part for op in ops for part in involved(op) if part in found and found[part]["assignees"]}
    if claimed:
        login = api("user")["login"].lower()
        if any(set(found[tid]["assignees"]) - {login} for tid in claimed):
            raise WayfinderError("an issue in this change set is claimed by another assignee; coordinate before syncing")
    if any(found[tid]["locked"] for op in ops for tid in involved(op) if tid in found):
        raise WayfinderError("an issue in this change set is locked")


def verify_record(record, found):
    for tid, remote in record["issues"].items():
        if tid not in found or remote != issue_ids(found[tid]):
            raise WayfinderError(f"recorded issue for {tid} is missing or its identity changed; reconcile before syncing")


def journal(path, identity, doc, found):
    entries = load(path) if path.exists() else {}
    key = f"{identity['id']}:{doc['map_id']}"
    record = entries.setdefault(key, {"issues": {}, "pending": None})
    verify_record(record, found)
    pending = record["pending"]
    if pending and pending not in found:
        raise WayfinderError(f"uncertain create for {pending}; check GitHub for its marker before retrying")
    record["pending"] = None
    record["issues"].update({tid: issue_ids(entry) for tid, entry in found.items()})
    return entries, record


def issue_ids(entry):
    return {k: entry[k] for k in ("id", "number", "url")}


def snapshot(repo, identity, doc):
    found, children, blockers = repo.discover(doc["map_id"])
    operations = plan(doc, desired(doc), found, children, blockers)
    check_claims(operations, found)
    return found, children, blockers, operations, digest([identity, found, children, blockers])


def display(preview):
    return {k: preview[k] for k in ("preview_id", "repo", "visibility", "destination", "operations")}


def approval_step(preview):
    # Show Unicode as it will appear on GitHub; never let authored strings become HTML.
    plain = json.dumps(display(preview), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
    plain = "".join(json.dumps(c)[1:-1] if c != "\n" and unicodedata.category(c) in {"Cc", "Cf", "Cs"}
                    else c for c in plain)
    return {"v": 1, "kind": "questions", "stage": "questions", "title": "Share decision map?",
            "questions": [{"id": f"share-{preview['preview_id']}", "type": "single",
                           "prompt": "Publish this exact change set to GitHub?",
                           "content_html": f"<pre>{html.escape(plain)}</pre>",
                           "options": [{"id": "approve", "label": "Publish this change set"},
                                       {"id": "decline", "label": "Keep working locally"}]}]}


def event_position(session):
    path = session / EVENT_LOG
    return path.stat().st_size if path.exists() else 0


def consent(session, preview):
    path = session / EVENT_LOG
    if not path.is_file():
        return None
    expected = approval_step(preview)
    question_id = expected["questions"][0]["id"]
    votes = []
    with path.open("rb") as events:
        events.seek(preview["event_offset"])
        for line in events:
            if not line.endswith(b"\n"):
                break  # An unrelated event may still be appending.
            event = json.loads(line, object_pairs_hook=unique_object)
            if (event.get("type") != "submit" or type(event.get("seq")) is not int
                    or not event.get("client_id") or event.get("timestamp", 0) < preview["started_at"]):
                continue
            step = event.get("step")
            if not isinstance(step, str) or not re.fullmatch(r"[0-9]{4,}-questions", step):
                continue
            answers = event.get("payload", {}).get("answers")
            if not isinstance(answers, dict) or set(answers) != {question_id}:
                continue
            step_path = session / "state/steps" / f"{step}.json"
            if not step_path.is_file() or load(step_path) != expected:
                continue
            selected = answers[question_id]
            if selected == {"selected": ["decline"]}:
                return "decline"
            votes.append(selected)
    return "approve" if votes == [{"selected": ["approve"]}] else None


def check_consent(session, preview, preview_path, terminal):
    verdict = consent(session, preview)
    if verdict == "decline":
        preview_path.unlink()
        raise WayfinderError("approval was declined; no issues changed")
    if not terminal and verdict != "approve":
        raise WayfinderError("missing matching approval from a submitted companion preview")


def stale(preview_path, reason):
    preview_path.unlink()
    raise WayfinderError(f"approval is stale: {reason}; preview again")


def terminal_confirm(preview):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise WayfinderError("terminal approval requires a user-controlled interactive terminal")
    print(dumps(display(preview)), file=sys.stderr)
    answer = f"approve {preview['preview_id']}"
    print(f"Type {answer} to publish these exact changes, or press Enter to decline: ",
          file=sys.stderr, end="", flush=True)
    return sys.stdin.readline().rstrip("\r\n") == answer


def recheck(repo, identity, map_id, op, found, children, blockers):
    action, tid = op["action"], op["target"]
    by_id = {i["id"]: i for i in found.values()}

    def expected(entries):
        return sorted((by_id.get(i["id"], i) for i in entries), key=lambda i: i["id"])

    if tid == INDEX and op.get("data", {}).get("state") == "closed":
        # Re-discover even unattached threads: an interrupted or concurrent publish
        # can leave a marked issue outside the native child list.
        latest, latest_children, latest_blockers = repo.discover(map_id)
        if (latest != found or latest_children != expected(children)
                or any(entries != expected(blockers.get(part, [])) for part, entries in latest_blockers.items())):
            raise WayfinderError("map issues or relationships changed after approval; preview again")
    elif action == "attach":
        if repo.related(found[INDEX]["number"], "sub_issues") != expected(children):
            raise WayfinderError("map children changed after approval; preview again")
    elif tid != INDEX and tid in found:
        if repo.related(found[tid]["number"], "dependencies/blocked_by") != expected(blockers.get(tid, [])):
            raise WayfinderError(f"blockers for {tid} changed after approval; preview again")
    if repo.identity() != identity:
        raise WayfinderError("repository identity or visibility changed during apply")
    # Compare the mutation target last, after the slower relationship/identity reads.
    # GitHub's PATCH does not provide a documented compare-and-set precondition.
    for part in reversed(involved(op)):
        if part in found and repo.get(found[part]["number"]) != found[part]:
            raise WayfinderError(f"issue for {part} changed after approval; preview again")


def bound_payload(op, found):
    data = op["data"]
    if "bind_issue_urls" not in op:
        return data
    base, heading, links = data["body"].rpartition(RESOLUTIONS)
    return dict(data, body=base + heading + NEW_LINK.sub(
        lambda m: f"]({found[m[1]]['url']}#resolution)", links))


def perform(repo, identity, map_id, op, found, children, blockers, record, local_path, entries):
    tid, action = op["target"], op["action"]

    def guard():
        recheck(repo, identity, map_id, op, found, children, blockers)

    if action == "create":
        record["pending"] = tid
        write(local_path, entries)  # A crash before receiving a result may have created this marker.
        try:
            guard()
        except WayfinderError:
            record["pending"] = None
            write(local_path, entries)
            raise
        try:
            current = issue(api(repo.issues, "POST", data=op["data"]), repo.name)
        except GitHubError as exc:
            if exc.status in {400, 401, 403, 404, 410, 422, 429}:
                record["pending"] = None
                write(local_path, entries)
            raise
        if any(current[k] != v for k, v in op["data"].items()) or current["state"] != "open":
            raise WayfinderError("created issue differs from the approved payload")
        found[tid] = current
        record["pending"] = None
        record["issues"][tid] = issue_ids(current)
    else:
        endpoint = f"{repo.issues}/{found[tid]['number']}"
        if action == "update":
            data = bound_payload(op, found)
            before = found[tid]
            guard()
            current = issue(api(endpoint, "PATCH", data=data), repo.name)
            unchanged = {k: v for k, v in before.items() if k not in data and k != "updated_at"}
            if (any(current[k] != v for k, v in unchanged.items())
                    or any(current[k] != v for k, v in data.items())):
                raise WayfinderError("updated issue differs from the approved change")
            found[tid] = current
        else:
            related = found[op["related"]]
            guard()
            if action == "attach":
                api(f"{endpoint}/sub_issues", "POST", data={"sub_issue_id": related["id"], "replace_parent": False})
                children.append(related)
                children.sort(key=lambda i: i["id"])
                relation, expected = "sub_issues", children
            else:
                relation, expected = "dependencies/blocked_by", blockers.setdefault(tid, [])
                endpoint += f"/{relation}"
                if action == "block":
                    api(endpoint, "POST", data={"issue_id": related["id"]})
                    expected.append(related)
                else:
                    api(f"{endpoint}/{related['id']}", "DELETE")
                    expected[:] = [i for i in expected if i["id"] != related["id"]]
            actual_ids = [i["id"] for i in repo.related(found[tid]["number"], relation)]
            if actual_ids != sorted(i["id"] for i in expected):
                raise WayfinderError("native GitHub relationship differs from the approved change")
            # Native relationship writes can advance either issue timestamp.
            for part in involved(op):
                old = found[part]
                now = repo.get(old["number"])
                if any(now[k] != v for k, v in old.items() if k != "updated_at"):
                    raise WayfinderError(f"issue for {part} changed during the relationship write")
                found[part] = now
    write(local_path, entries)


def preview_command(args, preview_path):
    doc = export(args.session)
    repo = Repository(args.repo)
    identity = repo.identity()
    found, _, _, operations, baseline = snapshot(repo, identity, doc)
    local_path = preview_path.parent / "issues.json"
    entries, _ = journal(local_path, identity, doc, found)
    if found or local_path.exists():
        write(local_path, entries)
    preview = {**identity, "preview_id": secrets.token_hex(8), "destination": doc["destination"],
               "operations": operations, "baseline": baseline, "payload": digest(doc),
               "event_offset": event_position(args.session), "started_at": time.time()}
    write(preview_path, preview)
    return {**display(preview), "approval_step": approval_step(preview)}


def apply_command(args, preview_path):
    if not PREVIEW_ID.fullmatch(args.approved) or not preview_path.is_file():
        raise WayfinderError("approval requires a current preview ID")
    preview = load(preview_path)
    if preview["preview_id"] != args.approved:
        raise WayfinderError("approval is stale; use the current preview")
    doc = export(args.session)
    if digest(doc) != preview["payload"]:
        stale(preview_path, "map.json changed")
    check_consent(args.session, preview, preview_path, args.terminal)
    if args.terminal and not terminal_confirm(preview):
        preview_path.unlink()
        raise WayfinderError("approval was declined; no issues changed")
    repo = Repository(preview["repo"])
    identity = repo.identity()
    if identity != {k: preview[k] for k in identity}:
        stale(preview_path, "repository identity or visibility changed")
    found, children, blockers, operations, baseline = snapshot(repo, identity, doc)
    if baseline != preview["baseline"] or operations != preview["operations"]:
        stale(preview_path, "GitHub issues or relationships changed")
    if digest(export(args.session)) != preview["payload"]:
        stale(preview_path, "map.json changed")
    check_consent(args.session, preview, preview_path, args.terminal)
    local_path = preview_path.parent / "issues.json"
    entries, record = journal(local_path, identity, doc, found)
    write(local_path, entries)
    # Consume approval before the first write. Recovery always works from a new preview.
    preview_path.unlink()
    for op in operations:
        try:
            perform(repo, identity, doc["map_id"], op, found, children, blockers, record, local_path, entries)
        except (WayfinderError, OSError, KeyError, TypeError, ValueError) as exc:
            known = ", ".join(i["url"] for i in record["issues"].values()) or "none confirmed"
            raise WayfinderError(f"paused at {op['action']} {op['target']}: {exc}; known issues: {known}. "
                                 "Check GitHub and preview remaining changes before applying again.") from exc
    return {"repo": repo.name, "map_url": found[INDEX]["url"], "issues": record["issues"]}


def resume(args):
    map_url = args.map_url
    local_record = None
    if map_url is None:
        # Local resume needs no new export. A session may have synced more than one map.
        path = args.session / "wayfinder/issues.json"
        records = load(path) if path.exists() else {}
        choices = [(key, record) for key, record in records.items() if INDEX in record["issues"]]
        if len(choices) != 1:
            raise WayfinderError("pass --map with the GitHub issue URL for the map to resume")
        local_key, local_record = choices[0]
        map_url = local_record["issues"][INDEX]["url"]
    match = ISSUE_URL.fullmatch(map_url)
    if not match:
        raise WayfinderError("map URL must be https://github.com/OWNER/REPO/issues/NUMBER")
    repo = Repository(match[1])
    index = repo.get(int(match[2]))
    map_id, kind = marker(index["body"])
    if kind != INDEX:
        raise WayfinderError("this URL is not a Wayfinder map index")
    if local_record is not None:
        identity = repo.identity()
        if local_key != f"{identity['id']}:{map_id}" or local_record["issues"][INDEX] != issue_ids(index):
            raise WayfinderError("recorded issue or map identity changed; reconcile before resuming")
        found, children, known_blockers = repo.discover(map_id)
        verify_record(local_record, found)
        if found[INDEX] != index:
            raise WayfinderError("map index changed while resuming; try again")
    else:
        children = repo.related(index["number"], "sub_issues")
        known_blockers = {}
    threads, detail, seen = [], None, set()
    login = None
    for child in children:
        child_map, tid = marker(child["body"])
        if child_map != map_id or tid == INDEX or ISSUE_URL.fullmatch(child["url"])[1].lower() != repo.name.lower():
            continue
        if tid in seen:
            raise WayfinderError("ambiguous thread markers in map")
        seen.add(tid)
        if child["state"] != "open" and args.thread != tid:
            continue
        blockers = known_blockers.get(tid)
        if blockers is None:
            blockers = repo.related(child["number"], "dependencies/blocked_by")
        blocked_by = [{k: b[k] for k in ("url", "title", "state")} for b in blockers]
        summary = {k: child[k] for k in ("url", "title", "state", "assignees")}
        ready = child["state"] == "open" and all(satisfied(b) for b in blockers)
        if ready and child["assignees"]:
            if login is None:
                login = api("user")["login"].lower()
            ready = all(assignee == login for assignee in child["assignees"])
        summary.update(id=tid, blocked_by=blocked_by, ready=ready)
        if child["state"] == "open":
            threads.append(summary)
        if args.thread == tid:
            detail = {**summary, "body": child["body"], "state_reason": child["state_reason"]}
    if args.thread and detail is None:
        raise WayfinderError("requested thread is not attached to this map")
    return {"repo": repo.name, "map_url": index["url"], "map_id": map_id,
            "index": {k: index[k] for k in ("title", "body", "state")}, "threads": threads,
            **({"thread": detail} if detail else {})}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    preview = sub.add_parser("preview", help="show exact outgoing changes without writing to GitHub")
    preview.add_argument("session", type=Path)
    preview.add_argument("--repo", required=True)
    apply = sub.add_parser("apply", help="publish an explicitly approved preview")
    apply.add_argument("session", type=Path)
    apply.add_argument("--approved", required=True, metavar="PREVIEW_ID")
    apply.add_argument("--terminal", action="store_true", help="prompt in a user-controlled terminal")
    restore = sub.add_parser("resume", help="read a shared map and its open questions")
    restore.add_argument("session", type=Path)
    restore.add_argument("--map", dest="map_url", metavar="URL")
    restore.add_argument("--thread", metavar="ID", help="include one thread's body, even if closed")
    args = p.parse_args()
    try:
        if args.command == "resume":
            result = resume(args)
        else:
            path = args.session / "wayfinder"
            path.mkdir(mode=0o700, exist_ok=True)
            with os.fdopen(os.open(path / "lock", os.O_CREAT | os.O_RDWR, 0o600), "r+") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                run = preview_command if args.command == "preview" else apply_command
                result = run(args, path / "preview.json")
        print(dumps(result))
        return 0
    except (WayfinderError, KeyError, TypeError, ValueError, OSError) as exc:
        # JSON escaping keeps untrusted error text inert in terminals and consumers.
        print("Wayfinder: " + json.dumps(str(exc), ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
