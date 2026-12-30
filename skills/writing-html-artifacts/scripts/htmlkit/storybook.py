"""Immutable local Storybook evidence and server-authored approval receipts.

No browser or project code runs here. The private copy, registration hashes, accepted
submit event and submit-time receipt are the trust boundary (not remote attestation).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import struct
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .appstate import AppState, AppStateError
from .fsutil import atomic_write

ID = re.compile(r"[a-z0-9-]{1,40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
STORY_ID = re.compile(r"[a-zA-Z0-9_-]+")
ORIGIN = re.compile(r"http://127\.0\.0\.1:([0-9]{1,5})")
PIN = re.compile(r"story:([a-z0-9-]{1,40})/([a-z0-9-]{1,40})/([a-z0-9-]{1,40})/x([0-9]{1,4})-y([0-9]{1,4})")
DEFAULTS = ({"id": "desktop", "width": 1440, "height": 900, "theme": "default"},
            {"id": "mobile", "width": 390, "height": 844, "theme": "default"})
CASE_KEYS = {"id", "screen", "state", "storyId", "ready", "proposed"}
JSON_LIMIT = 8 * 1024 * 1024
IMAGE_LIMIT = 32 * 1024 * 1024
TOTAL_LIMIT = 256 * 1024 * 1024


class StorybookError(AppStateError):
    def __init__(self, message: str, field: str = "revision"):
        super().__init__(field, message)


def require(ok, message, field="bundle"):
    if not ok:
        raise StorybookError(message, field)


def text(value, field, limit=4096):
    require(isinstance(value, str) and bool(value.strip()) and len(value) <= limit,
            f"{field} must be a nonblank bounded string", field)
    require(not any(ord(c) < 32 and c not in '\n\r\t' for c in value), f"{field} contains binary text", field)
    require(not re.search(r"https?://[^\s/]*@", value), f"{field} contains URL credentials", field)
    require(not re.search(r"(?:/Users/|/home/|[A-Za-z]:\\\\)", value), f"{field} contains an absolute root", field)
    return value


def ident(value):
    require(isinstance(value, str) and ID.fullmatch(value), "invalid revision or pair ID", "revision")
    return value


def keys(value, required, optional=()):
    require(isinstance(value, dict), "expected an object")
    require(required <= value.keys() and value.keys() <= required | set(optional), "missing or unknown fields")


def sequence(value, limit=1000, nonempty=False):
    require(isinstance(value, list) and len(value) <= limit and (value or not nonempty), "invalid array")
    return value


def integer(value, lo, hi):
    require(type(value) is int and lo <= value <= hi, "invalid integer")
    return value


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_file(root, rel, limit):
    """Only regular files within root; never follow a bundle symlink or read a FIFO."""
    root = Path(root)
    require(not root.is_symlink() and root.is_dir(), "bundle directory missing or symlinked")
    target = root
    for part in rel.split('/'):
        require(part not in ('', '.', '..') and '\\' not in part, "unsafe bundle path")
        target = target / part
        require(not target.is_symlink(), "symlinks are not evidence")
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "evidence is not a bounded regular file")
            data = stream.read(limit + 1)
            require(len(data) <= limit, "evidence is too large")
            return data
    except OSError as exc:
        raise StorybookError(f"missing or unreadable evidence: {rel}", "bundle") from exc


def parse(data):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, "duplicate JSON key")
            out[key] = value
        return out
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=unique,
                          parse_constant=lambda _: require(False, "invalid JSON number"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise StorybookError("invalid UTF-8 JSON", "bundle") from exc


def variant(raw):
    keys(raw, {"id", "width", "height", "theme"}, {"args", "globals", "themeReady"})
    ident(raw['id'])
    width, height = integer(raw['width'], 1, 16384), integer(raw['height'], 1, 16384)
    require(width * height <= 16 * 1024 * 1024, "viewport too large")
    text(raw['theme'], 'theme', 80)
    for key in ('args', 'globals', 'themeReady'):
        if key in raw:
            text(raw[key], key)
    if raw['theme'] != 'default':
        require('globals' in raw and 'themeReady' in raw, "non-default theme requires globals and themeReady")
    return raw


def story_path(case, view_variant):
    result = '/iframe.html?id=' + quote(case['storyId'], safe="~()*!.'-_") + '&viewMode=story'
    for key in ('args', 'globals'):
        if key in view_variant:
            result += '&' + key + '=' + quote(view_variant[key], safe="~()*!.'-_")
    return result


def inventory_pairs(inventory):
    pairs, seen_states, seen_ids = {}, set(), set()
    for case in sequence(inventory, 200, nonempty=True):
        keys(case, CASE_KEYS, {'variants'})
        ident(case['id'])
        require(case['id'] not in seen_ids, "duplicate case ID")
        seen_ids.add(case['id'])
        for key in ('screen', 'state', 'storyId', 'ready'):
            text(case[key], key)
        require(STORY_ID.fullmatch(case['storyId']), "invalid storyId")
        state = (case['screen'], case['state'])
        require(state not in seen_states, "duplicate screen/state")
        seen_states.add(state)
        for proposed in sequence(case['proposed'], 100):
            text(proposed, 'proposed')
        requested = sequence(case.get('variants', []), 40)
        defaults = {v['id']: v for v in DEFAULTS}
        supplied = set()
        for v in requested:
            variant(v)
            require(v['id'] not in supplied, "duplicate variant ID")
            supplied.add(v['id'])
            if v['id'] in defaults:
                require(v == defaults[v['id']], "default variants cannot be overridden")
        explicit_defaults = supplied & defaults.keys()
        require(not explicit_defaults or explicit_defaults == defaults.keys(), "explicit defaults require both desktop and mobile")
        variants = list(DEFAULTS) + [v for v in requested if v['id'] not in defaults]
        for v in variants:
            pair = (case['id'], v['id'])
            pairs[pair] = (case, v)
    require(len(pairs) <= 1000, "too many views")
    return pairs


def source_entries(raw):
    seen = set()
    for source in sequence(raw, 500, nonempty=True):
        keys(source, {'path', 'text'})
        path = text(source['path'], 'source.path', 512)
        parts = path.split('/')
        require(all(p and not p.startswith('.') and re.fullmatch(r'[A-Za-z0-9_@+ -][A-Za-z0-9_@+. -]*', p)
                    for p in parts), "unsafe source path")
        require(not re.search(r'(?:^|/)(?:secrets?|credentials?|passwords?|(?:access-|auth-)?tokens?)'
                              r'(?:\.(?:json|ya?ml|toml|ini|txt))?$|(?:^|/)id_(?:rsa|ed25519)$|\.(?:pem|key|p12|pfx)$', path, re.I),
                "secret source path")
        require(path not in seen, "duplicate source path")
        seen.add(path)
        value = source['text']
        require(isinstance(value, str) and len(value) <= 2 * 1024 * 1024
                and not any(ord(c) < 32 and c not in '\n\r\t' for c in value), "binary or oversized source")
        require(not re.search(r'-----BEGIN (?:[A-Z ]*PRIVATE KEY|CERTIFICATE)-----', value), "secret source material")


def decode_png(data):
    """Decode the non-interlaced 8-bit PNGs emitted by browser screenshots/pngjs.

    Validate chunks, CRCs, inflation bounds and filters, not just the PNG signature.
    The returned RGBA bytes also prevent a forged match status from passing a gate.
    """
    require(data[:8] == b'\x89PNG\r\n\x1a\n', "invalid PNG")
    pos, header, compressed, palette, alpha, ended = 8, None, bytearray(), None, b'', False
    while pos < len(data):
        require(pos + 12 <= len(data), "truncated PNG")
        size = struct.unpack('>I', data[pos:pos+4])[0]
        kind, payload = data[pos+4:pos+8], data[pos+8:pos+8+size]
        require(pos + size + 12 <= len(data), "truncated PNG chunk")
        crc = struct.unpack('>I', data[pos+8+size:pos+12+size])[0]
        require(zlib.crc32(kind + payload) == crc, "PNG CRC mismatch")
        if header is None:
            require(kind == b'IHDR' and size == 13, "invalid PNG header")
            header = struct.unpack('>IIBBBBB', payload)
        elif kind == b'IHDR':
            require(False, "duplicate PNG header")
        elif kind == b'IDAT':
            compressed.extend(payload)
        elif kind == b'PLTE':
            palette = payload
        elif kind == b'tRNS':
            alpha = payload
        elif kind == b'IEND':
            require(size == 0 and pos + 12 == len(data), "invalid PNG end")
            ended = True
        else:
            require(kind[:1].islower(), "unsupported critical PNG chunk")
        pos += size + 12
    require(header is not None and ended and compressed, "incomplete PNG")
    width, height, depth, color, compression, filtering, interlace = header
    require(0 < width <= 16384 and 0 < height <= 16384 and width * height <= 16 * 1024 * 1024, "PNG too large")
    require(depth == 8 and color in (0, 2, 3, 4, 6) and (compression, filtering, interlace) == (0, 0, 0),
            "unsupported screenshot PNG encoding")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    stride, length = width * channels, height * (width * channels + 1)
    try:
        inflater = zlib.decompressobj()
        raw = inflater.decompress(compressed, length + 1)
        require(len(raw) == length and inflater.eof and not inflater.unused_data, "invalid PNG image data")
    except zlib.error as exc:
        raise StorybookError("invalid PNG compression", "bundle") from exc
    rows, previous = bytearray(), bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        method, row = raw[start], bytearray(raw[start+1:start+1+stride])
        require(method <= 4, "invalid PNG filter")
        if method:
            for i in range(stride):
                left = row[i-channels] if i >= channels else 0
                up = previous[i]
                corner = previous[i-channels] if i >= channels else 0
                if method == 1: predictor = left
                elif method == 2: predictor = up
                elif method == 3: predictor = (left + up) // 2
                else:
                    p = left + up - corner
                    distances = (abs(p-left), abs(p-up), abs(p-corner))
                    predictor = (left, up, corner)[distances.index(min(distances))]
                row[i] = (row[i] + predictor) & 255
        rows.extend(row)
        previous = row
    if color == 6:
        rgba = bytes(rows)
    else:
        rgba = bytearray()
        if color == 3:
            require(palette and len(palette) % 3 == 0 and len(palette) <= 768, "invalid PNG palette")
        for i in range(0, len(rows), channels):
            pixel = rows[i:i+channels]
            if color == 2:
                a = 0 if alpha == struct.pack('>HHH', *pixel) else 255
                rgba.extend((*pixel, a))
            elif color == 0:
                rgba.extend((pixel[0], pixel[0], pixel[0], 0 if alpha == struct.pack('>H', pixel[0]) else 255))
            elif color == 4:
                rgba.extend((pixel[0], pixel[0], pixel[0], pixel[1]))
            else:
                index = pixel[0]
                require(index * 3 + 3 <= len(palette), "invalid PNG palette index")
                rgba.extend((*palette[index*3:index*3+3], alpha[index] if index < len(alpha) else 255))
        rgba = bytes(rgba)
    return width, height, rgba


@dataclass
class Bundle:
    report: dict
    files: dict[str, bytes]

    @property
    def hashes(self):
        return {name: sha(data) for name, data in self.files.items()}


def _png_fingerprint(data):
    # Keep only dimensions and a decoded-pixel digest, never an aggregate of RGBA
    # buffers. Different PNG encodings of the same pixels must still compare equal.
    width, height, rgba = decode_png(data)
    return width, height, sha(rgba)


def validate_bundle(directory, companion_origin=None, token=None, *, _pinned=None):
    # Only registered() supplies pins from the private registration. Identical bytes
    # retain their initial pixel validation; later consumers must not decode again.
    def evidence(name, limit):
        data = read_file(directory, name, limit)
        if _pinned is not None:
            require(sha(data) == _pinned.get(name), "registered evidence has changed")
        return data

    files = {'report.json': evidence('report.json', JSON_LIMIT)}
    report = parse(files['report.json'])
    keys(report, {'v', 'revision', 'mode', 'origin', 'environment', 'inventory', 'views'})
    require(type(report['v']) is int and report['v'] == 1, "v must be integer 1")
    ident(report['revision'])
    require(report['mode'] in ('review', 'compare'), "invalid mode")
    origin = report['origin']
    match = ORIGIN.fullmatch(origin) if isinstance(origin, str) else None
    require(match and 1 <= int(match[1]) <= 65535, "origin must be http://127.0.0.1:PORT")
    require(origin != companion_origin, "story origin must differ from companion")
    if token:
        require(token not in json.dumps(report, ensure_ascii=False), "session token in public report")
    text(report['environment'], 'environment')
    pairs, seen, decoded = inventory_pairs(report['inventory']), set(), {}
    for view in sequence(report['views'], nonempty=True):
        keys(view, CASE_KEYS | {'variant', 'storyPath', 'status'},
             {'error', 'expected', 'actual', 'diff', 'changedPixels'})
        ident(view['id'])
        variant(view['variant'])
        pair = (view['id'], view['variant']['id'])
        require(pair in pairs and pair not in seen, "unexpected or duplicate view")
        seen.add(pair)
        case, expected_variant = pairs[pair]
        require(all(view[k] == case[k] for k in CASE_KEYS) and view['variant'] == expected_variant,
                "view metadata differs from inventory")
        require(view['storyPath'] == story_path(case, expected_variant), "invalid encoded storyPath")
        status, mode = view['status'], report['mode']
        require(status in (('ready', 'unverified') if mode == 'review' else ('match', 'changed', 'unverified')), "invalid status for mode")
        if status == 'unverified':
            text(view.get('error'), 'error')
            require(not {'diff', 'changedPixels'} & view.keys(), "unverified view carries verified comparison results")
        else:
            require('error' not in view and 'expected' in view, "ready evidence missing or carries error")
        if mode == 'review':
            require(not {'actual', 'diff', 'changedPixels'} & view.keys(), "review carries comparison evidence")
        else:
            require('expected' in view, "comparison lacks approved image")
            if status != 'unverified':
                require('actual' in view, "comparison lacks actual image")
            if status == 'changed':
                require('diff' in view, "changed comparison lacks diff")
            elif status == 'match':
                require('diff' not in view, "match carries diff")
            if 'changedPixels' in view:
                integer(view['changedPixels'], 0, 16 * 1024 * 1024)
                require((view['changedPixels'] == 0) == (status == 'match'), "inconsistent changedPixels")
        for key in ('expected', 'actual', 'diff'):
            if key not in view:
                continue
            digest = view[key]
            require(isinstance(digest, str) and DIGEST.fullmatch(digest), "invalid image digest")
            name = f'images/{digest}.png'
            if name not in files:
                files[name] = evidence(name, IMAGE_LIMIT)
                require(sha(files[name]) == digest, "image digest mismatch")
                require(sum(map(len, files.values())) <= TOTAL_LIMIT, "bundle too large")
                if _pinned is None:
                    decoded[digest] = _png_fingerprint(files[name])
            if _pinned is None:
                width, height, _ = decoded[digest]
                if key == 'expected' or mode == 'review' or status == 'match':
                    require((width, height) == (expected_variant['width'], expected_variant['height']), "PNG viewport mismatch")
        if _pinned is None and mode == 'compare' and status in ('match', 'changed'):
            expected, actual = decoded[view['expected']], decoded[view['actual']]
            require((expected == actual) == (status == 'match'), "comparison status contradicts pixels")
            if status == 'changed':
                diff = decoded[view['diff']]
                require(diff[:2] == (max(expected[0], actual[0]), max(expected[1], actual[1])),
                        "diff dimensions do not cover the compared images")
    require(seen == pairs.keys(), "incomplete inventory coverage")
    if report['mode'] == 'review':
        files['sources.json'] = evidence('sources.json', JSON_LIMIT)
        sources = parse(files['sources.json'])
        source_entries(sources)
        if token:
            require(token not in json.dumps(sources, ensure_ascii=False), "session token in sources")
    else:
        require(not os.path.lexists(Path(directory) / 'sources.json'), "comparison must not carry sources")
    if _pinned is not None:
        require(files.keys() == _pinned.keys(), "registered evidence inventory has changed")
    return Bundle(report, files)


def root(app):
    directory = app._dir / 'storybook'
    require(not directory.is_symlink(), "storybook registry must not be a symlink")
    return directory


def revision_dir(app, revision):
    return root(app) / ident(revision)


def save_json(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False))


def register(app, directory, companion_origin=None):
    token = app.token() if (app._dir / 'token').exists() else None
    bundle = validate_bundle(directory, companion_origin, token)
    revision = bundle.report['revision']
    with app.lock():
        target = revision_dir(app, revision)
        require(not os.path.lexists(target), "revision already registered", 'revision')
        root(app).mkdir(exist_ok=True, mode=0o700)
        staging = Path(tempfile.mkdtemp(prefix='.register-', dir=root(app)))
        try:
            for name, data in bundle.files.items():
                (staging / name).parent.mkdir(exist_ok=True)
                atomic_write(staging / name, data)
            save_json(staging / 'registration.json', {'v': 1, 'revision': revision, 'hashes': bundle.hashes})
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        app.bump_rev()
    return {'revision': revision, 'report_url': f'/_quirk/storybook/{revision}/report.json'}


def _registration(app, revision):
    registration = parse(read_file(revision_dir(app, revision), 'registration.json', JSON_LIMIT))
    keys(registration, {'v', 'revision', 'hashes'}, {'step', 'nonce'})
    require(type(registration['v']) is int and registration['v'] == 1
            and registration['revision'] == revision, "invalid registration")
    hashes = registration['hashes']
    require(isinstance(hashes, dict) and 'report.json' in hashes, "invalid registration hashes")
    for name, digest in hashes.items():
        require(re.fullmatch(r'report\.json|sources\.json|images/[0-9a-f]{64}\.png', name)
                and isinstance(digest, str) and DIGEST.fullmatch(digest), "invalid registration hash")
    return registration


def registered(app, revision, companion_origin=None, token=None):
    directory = revision_dir(app, revision)
    registration = _registration(app, revision)
    token = token or (app.token() if (app._dir / 'token').exists() else None)
    bundle = validate_bundle(directory, companion_origin, token, _pinned=registration['hashes'])
    require(bundle.report['revision'] == revision, "registered evidence has changed")
    return bundle, registration


def check_publish(app, revision):
    bundle, registration = registered(app, revision)
    require('step' not in registration, "a revision cannot be republished", 'revision')
    return registration


def bind_step(app, revision, registration, step, nonce):
    registration.update(step=step, nonce=nonce)
    save_json(revision_dir(app, revision) / 'registration.json', registration)


def public_file(app, rest):
    match = re.fullmatch(r'([a-z0-9-]{1,40})/(report\.json|images/[0-9a-f]{64}\.png)', rest)
    if not match:
        return None
    with app.lock():
        revision, name = match.groups()
        registration = _registration(app, revision)
        digest = registration['hashes'].get(name)
        if digest is None:
            return None
        # A broken sibling must not hide the remaining frozen views or report.
        # Sign-off/export still use registered() to verify the entire pinned set.
        image = name.endswith('.png')
        data = read_file(revision_dir(app, revision), name, IMAGE_LIMIT if image else JSON_LIMIT)
        require(sha(data) == digest, "registered evidence has changed")
        return data, 'image/png' if image else 'application/json; charset=utf-8'


def open_bundle(app, step, companion_origin=None, token=None):
    current = app.current()
    require(current and step.get('kind') == 'storybook-review', "no storybook review is open")
    bundle, registration = registered(app, step['revision'], companion_origin, token)
    require(registration.get('step') == current['screen'] and registration.get('nonce') == current['nonce'], "superseded revision")
    require(not any(e['type'] == 'submit' and e.get('step') == current['screen'] for e in app.events_after(0)), "review already submitted")
    return bundle, registration


def check_pin(app, payload):
    block = payload['block_id']
    threads = app.snapshot()['threads']
    thread = next((t for t in threads if t['id'] == payload.get('thread_id')), None)
    step = app.snapshot()['step'] or {}
    if not block.startswith('story:') and not (thread and thread['block_id'].startswith('story:')):
        require(step.get('kind') != 'storybook-review' or thread is not None,
                "storybook comments require a frozen story target")
        return
    match = PIN.fullmatch(block)
    require(match and int(match[4]) <= 1000 and int(match[5]) <= 1000, "invalid story pin")
    bundle, _ = open_bundle(app, step)
    require(bundle.report['revision'] == match[1], "pin revision is not current")
    view = next((v for v in bundle.report['views'] if (v['id'], v['variant']['id']) == (match[2], match[3])), None)
    require(view is not None and 'expected' in view, "pin target has no registered frozen image")
    if thread:
        require(thread['block_id'] == block and thread['step'] == step['id'], "follow-up must retain its frozen thread target")


def review_threads(app):
    return [t for t in app.snapshot()['threads'] if t['block_id'].startswith('story:')]


def check_verdict(app, step, payload, companion_origin=None, token=None):
    bundle, registration = open_bundle(app, step, companion_origin, token)
    mode, views = bundle.report['mode'], bundle.report['views']
    verdict = payload.get('verdict')
    allowed = ('looks-right', 'needs-changes', 'skip', 'retry', 'offline') if mode == 'review' else ('restore', 'revise', 'retry', 'continue')
    require(isinstance(verdict, str) and verdict in allowed, "verdict does not match review mode", 'verdict')
    if verdict == 'looks-right':
        require(all(v['status'] == 'ready' for v in views), "approval requires complete ready coverage", 'verdict')
        for thread in review_threads(app):
            messages = thread['messages']
            last_user = max((i for i, m in enumerate(messages) if m['from'] == 'user'), default=-1)
            require(any(m['from'] == 'agent' for m in messages[last_user+1:]), "every review pin needs a reply after its last user message", 'verdict')
    if verdict == 'continue':
        require(all(v['status'] == 'match' for v in views), "continue requires every comparison to match", 'verdict')
    if verdict in ('restore', 'revise'):
        require(any(v['status'] == 'changed' for v in views), "restore/revise requires a changed comparison", 'verdict')
    return bundle, registration


def record_receipt(app, bundle, registration, seq):
    """Called only for an accepted looks-right submit, under the same AppState lock."""
    revision = bundle.report['revision']
    event = next(e for e in app.events_after(seq-1) if e['seq'] == seq)
    receipt = {'v': 1, 'revision': revision, 'reportSha256': registration['hashes']['report.json'],
               'sourcesSha256': registration['hashes']['sources.json'], 'threads': review_threads(app),
               'event': event, 'pins': registration['hashes']}
    save_json(revision_dir(app, revision) / 'receipt.json', receipt)


def export(app, revision, out):
    with app.lock():
        bundle, registration = registered(app, revision)
        require(bundle.report['mode'] == 'review' and all(v['status'] == 'ready' for v in bundle.report['views']), "only complete approved reviews export")
        receipt_bytes = read_file(revision_dir(app, revision), 'receipt.json', JSON_LIMIT)
        receipt = parse(receipt_bytes)
        require(isinstance(receipt, dict) and type(receipt.get('v')) is int and receipt['v'] == 1
                and receipt.get('revision') == revision
                and receipt.get('reportSha256') == registration['hashes']['report.json']
                and receipt.get('sourcesSha256') == registration['hashes']['sources.json']
                and receipt.get('pins') == registration['hashes'] and isinstance(receipt.get('threads'), list), "invalid approval receipt")
        event = receipt.get('event')
        require(isinstance(event, dict) and event.get('type') == 'submit' and event.get('step') == registration.get('step')
                and isinstance(event.get('payload'), dict) and event['payload'].get('verdict') == 'looks-right'
                and event in app.events_after(0), "approval requires its accepted submit event")
        destination = Path(out)
        require(not os.path.lexists(destination), "export destination already exists", 'out')
        require(destination.parent.is_dir() and not destination.parent.is_symlink(), "export parent must be an existing directory", 'out')
        staging = Path(tempfile.mkdtemp(prefix='.storybook-export-', dir=destination.parent))
        try:
            for name, data in {**bundle.files, 'approval.json': receipt_bytes}.items():
                (staging / name).parent.mkdir(exist_ok=True)
                atomic_write(staging / name, data)
            # mkdir is the no-overwrite claim, including against another exporting process.
            destination.mkdir()
            try:
                for child in staging.iterdir():
                    child.rename(destination / child.name)
            except BaseException:
                shutil.rmtree(destination)
                raise
        finally:
            shutil.rmtree(staging)
    return {'revision': revision, 'out': str(destination)}
