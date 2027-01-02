"""Real companion CLI/HTTP checks using self-contained, digest-addressed evidence."""
from __future__ import annotations

import copy
import hashlib
import json
import struct
import sys
import weakref
import zlib
from pathlib import Path

import pytest

from tests.test_companion_app_server import run, start_app, stop_app

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'skills/writing-html-artifacts/scripts'))
from htmlkit import storybook  # noqa: E402
from htmlkit.appstate import AppState  # noqa: E402


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
    return path


def png(width, height, color=0, level=6):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\0' + bytes([color, 0, 0, 255]) * width) * height, level))
            + chunk(b'IEND', b''))


DEFAULTS = [dict(id='desktop', width=1440, height=900, theme='default'),
            dict(id='mobile', width=390, height=844, theme='default')]


def bundle(path, revision='review-1', mode='review', status=None):
    case = dict(id='checkout', screen='Checkout', state='Declined', storyId='checkout--declined',
                ready='[data-ready="declined"]', proposed=['Payment notice'])
    report = dict(v=1, revision=revision, mode=mode, origin='http://127.0.0.1:6006',
                  environment='Chrome 130; OS test; locale en-US; timezone UTC; scale 1; motion reduce',
                  inventory=[case], views=[])
    for variant in DEFAULTS:
        data = png(variant['width'], variant['height'])
        digest = hashlib.sha256(data).hexdigest()
        write(path / 'images' / f'{digest}.png', data)
        view = dict(case, variant=copy.deepcopy(variant), storyPath='/iframe.html?id=checkout--declined&viewMode=story',
                    status=status or ('ready' if mode == 'review' else 'match'), expected=digest)
        if mode == 'compare':
            view.update(actual=digest, changedPixels=0)
        if status == 'unverified':
            view['error'] = 'named marker missing'
        report['views'].append(view)
    write(path / 'report.json', report)
    if mode == 'review':
        write(path / 'sources.json', [dict(path='src/Checkout.tsx', text='export const Checkout = () => null;'),
                                     dict(path='src/Checkout.stories.tsx', text='export const Declined = {};')])
    return report


@pytest.fixture
def offline(tmp_path):
    session = tmp_path / 'session'
    write(session / 'state' / 'mode.json', {'mode': 'app'})
    return session


@pytest.fixture
def app(tmp_path):
    server = start_app(tmp_path / 'root', tmp_path / 'session')
    try:
        yield server
    finally:
        stop_app(server)


def register(session, path, expect=0):
    rc, out, err = run('storybook', session, path)
    assert rc == expect, (rc, out, err)
    return out


def publish(app, revision='review-1'):
    return app.step(dict(v=1, kind='storybook-review', stage='ux-review', title='Review', revision=revision))


def submit(app, step, verdict, **kwargs):
    return app.event('submit', {'verdict': verdict}, nonce=step['nonce'], **kwargs)


def export(session, revision, out, expect=0):
    rc, data, err = run('storybook-export', session, '--revision', revision, '--out', out)
    assert rc == expect, (rc, data, err)
    return data


def test_registration_copies_only_evidence_without_publishing(offline, tmp_path):
    source = tmp_path / 'bundle'
    report = bundle(source)
    write(source / 'unrelated.txt', b'do not copy')
    register(offline, source)
    private = offline / 'state' / 'storybook' / 'review-1'
    assert (private / 'report.json').read_bytes() == (source / 'report.json').read_bytes()
    assert (private / 'sources.json').read_bytes() == (source / 'sources.json').read_bytes()
    assert not (private / 'unrelated.txt').exists()
    assert {p.name for p in (private / 'images').iterdir()} == {v['expected'] + '.png' for v in report['views']}
    assert not (offline / 'state' / 'current.json').exists()
    register(offline, source, expect=2)
    export(offline, 'review-1', tmp_path / 'unsigned', expect=2)


def test_protected_serving_real_pins_submit_and_signed_export(app, tmp_path):
    source = tmp_path / 'bundle'
    report = bundle(source)
    register(app.session, source)
    step = publish(app)
    base = '/_quirk/storybook/review-1/'
    assert app.request('GET', base + 'report.json')[0] == 403
    assert app.request('GET', base + 'report.json?t=wrong')[0] == 403

    def get(rel, **kwargs):
        return app.request('GET', base + rel + '?t=' + app.token, **kwargs)

    assert json.loads(get('report.json')[1]) == report
    assert get('report.json', headers={'Origin': 'http://evil.example'})[0] == 403
    image = 'images/' + report['views'][0]['expected'] + '.png'
    status, data, resp = get(image)
    assert status == 200 and resp.getheader('Content-Type') == 'image/png'
    assert resp.getheader('Cache-Control') == 'no-store'
    assert data == (source / image).read_bytes()
    for forbidden in ['sources.json', 'registration.json', '../token', 'images/../sources.json', 'images/' + 'a'*64 + '.png']:
        assert get(forbidden)[0] == 404
    pin = 'story:review-1/checkout/mobile/x1000-y0'
    assert app.event('comment', {'block_id': pin, 'text': 'Move error'})[0] == 204
    thread = app.snapshot()['threads'][0]['id']
    assert submit(app, step, 'looks-right')[0] == 400
    app.cli('reply', app.session, thread, '--text', 'Updated')
    assert app.event('comment', {'block_id': pin, 'thread_id': thread, 'text': 'Still too low'})[0] == 204
    assert submit(app, step, 'looks-right')[0] == 400
    app.cli('reply', app.session, thread, '--text', 'Now fixed')
    assert submit(app, step, 'looks-right', client_id='approve')[0] == 204
    assert submit(app, step, 'looks-right', client_id='approve')[0] == 200
    assert submit(app, step, 'skip')[0] == 400
    assert app.event('comment', {'block_id': pin, 'text': 'Too late'})[0] == 400
    out = tmp_path / 'approved'
    export(app.session, 'review-1', out)
    receipt = json.loads((out / 'approval.json').read_text())
    assert receipt['v'] == 1 and receipt['revision'] == 'review-1'
    assert receipt['reportSha256'] == hashlib.sha256((source / 'report.json').read_bytes()).hexdigest()
    assert receipt['sourcesSha256'] == hashlib.sha256((source / 'sources.json').read_bytes()).hexdigest()
    assert receipt['threads'][0]['messages'][-1]['text'] == 'Now fixed'
    assert (out / 'report.json').read_bytes() == (source / 'report.json').read_bytes()
    export(app.session, 'review-1', out, expect=2)
    # Export uses the submit-time receipt, not mutable threads at export time.
    app.cli('reply', app.session, thread, '--text', 'Later note')
    out2 = tmp_path / 'approved-again'
    export(app.session, 'review-1', out2)
    assert (out2 / 'approval.json').read_bytes() == (out / 'approval.json').read_bytes()


def test_brainstorm_stages_approved_revision_after_standalone_review_stops(tmp_path):
    original = tmp_path / 'standalone'
    app = start_app(tmp_path / 'root', original)
    try:
        source = tmp_path / 'bundle'
        bundle(source, revision='chosen')
        register(original, source)
        assert submit(app, publish(app, 'chosen'), 'looks-right')[0] == 204
        accepted = original / 'accepted' / 'storybook' / 'chosen'
        accepted.parent.mkdir(parents=True)
        export(original, 'chosen', accepted)

        bundle(source, revision='experiment')
        sources = json.loads((source / 'sources.json').read_text())
        sources[0]['text'] = 'export const Checkout = () => "unapproved";'
        write(source / 'sources.json', sources)
        register(original, source)
        publish(app, 'experiment')
    finally:
        stop_app(app)

    staged = tmp_path / 'brainstorm' / 'spec' / 'checkout' / 'storybook'
    staged.mkdir(parents=True)
    export(original, 'experiment', staged / 'experiment', expect=2)
    assert not (staged / 'experiment').exists()
    export(original, 'chosen', staged / 'chosen')
    receipt = json.loads((accepted / 'approval.json').read_text())
    assert json.loads((staged / 'chosen' / 'approval.json').read_text()) == receipt
    for name, key in [('report.json', 'reportSha256'), ('sources.json', 'sourcesSha256')]:
        assert hashlib.sha256((staged / 'chosen' / name).read_bytes()).hexdigest() == receipt[key]


@pytest.mark.parametrize('verdict', ['skip', 'offline', 'needs-changes', 'retry'])
def test_nonapproval_verdicts_never_export_or_republish(app, tmp_path, verdict):
    bundle(tmp_path / 'bundle')
    register(app.session, tmp_path / 'bundle')
    step = publish(app)
    assert submit(app, step, verdict)[0] == 204
    export(app.session, 'review-1', tmp_path / 'out', expect=2)
    path = write(tmp_path / 'step.json', dict(v=1, kind='storybook-review', stage='ux-review', title='Again', revision='review-1'))
    assert run('step', app.session, path)[0] == 2


def test_stale_nonce_evidence_and_cross_view_pins(app, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source)
    register(app.session, source)
    step = publish(app)
    assert app.event('submit', {'verdict': 'looks-right'}, nonce='stale')[0] == 409
    assert submit(app, step, 'continue')[0] == 400
    for pin in ['story:review-1/checkout/mobile/x1001-y0', 'story:review-1/missing/mobile/x0-y0',
                'story:other/checkout/mobile/x0-y0', 'story:review-1/checkout/tablet/x0-y0']:
        assert app.event('comment', {'block_id': pin, 'text': 'No'})[0] == 400
    pin = 'story:review-1/checkout/mobile/x0-y0'
    assert app.event('comment', {'block_id': pin, 'text': 'Here'})[0] == 204
    thread = app.snapshot()['threads'][0]['id']
    assert app.event('comment', {'block_id': pin.replace('mobile', 'desktop'), 'thread_id': thread, 'text': 'Not here'})[0] == 400
    app.cli('reply', app.session, thread, '--text', 'Done')
    # Input changes are irrelevant; changes in the registered copy invalidate it.
    write(source / 'sources.json', [])
    private = app.state / 'storybook' / 'review-1'
    raw = (private / 'report.json').read_bytes()
    (private / 'report.json').write_bytes(raw + b'\n')
    assert submit(app, step, 'looks-right')[0] == 400
    (private / 'report.json').write_bytes(raw)
    image = private / 'images' / (json.loads(raw)['views'][0]['expected'] + '.png')
    original = image.read_bytes()
    image.write_bytes(original + b'altered')
    assert submit(app, step, 'looks-right')[0] == 400
    image.write_bytes(original)
    assert submit(app, step, 'looks-right')[0] == 204
    write(private / 'sources.json', [])
    export(app.session, 'review-1', tmp_path / 'out', expect=2)


@pytest.mark.parametrize('status', ['match', 'changed', 'unverified'])
def test_comparison_verdict_gates(app, tmp_path, status):
    source = tmp_path / 'comparison'
    report = bundle(source, mode='compare')
    row = report['views'][0]
    row['status'] = status
    if status == 'changed':
        data = png(1440, 900, color=1)
        digest = hashlib.sha256(data).hexdigest()
        write(source / 'images' / (digest + '.png'), data)
        row.update(actual=digest, diff=digest, changedPixels=1440*900)
    elif status == 'unverified':
        row.pop('actual')
        row.pop('changedPixels')
        row['error'] = 'unstable capture'
    write(source / 'report.json', report)
    register(app.session, source)
    step = publish(app)
    assert submit(app, step, 'looks-right')[0] == 400
    if status == 'match':
        assert submit(app, step, 'restore')[0] == 400
        assert submit(app, step, 'continue')[0] == 204
    else:
        assert submit(app, step, 'continue')[0] == 400
        assert submit(app, step, 'restore' if status == 'changed' else 'retry')[0] == 204
    export(app.session, 'review-1', tmp_path / 'out', expect=2)


def test_failed_review_retains_readonly_image_but_cannot_approve(app, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source, status='unverified')
    register(app.session, source)
    step = publish(app)
    assert submit(app, step, 'looks-right')[0] == 400
    assert submit(app, step, 'retry')[0] == 204


@pytest.mark.parametrize('fault', ['missing-row', 'duplicate', 'metadata', 'origin', 'theme', 'story-path',
                                   'digest', 'status', 'bool-size', 'unsafe-source', 'symlink', 'missing-image',
                                   'png-size', 'binary-source', 'sources-symlink', 'inventory', 'extra-variant'])
def test_malformed_bundles_fail_atomically(offline, tmp_path, fault):
    source = tmp_path / 'bundle'
    report = bundle(source)
    row = report['views'][0]
    if fault == 'missing-row': report['views'].pop()
    elif fault == 'duplicate': report['views'][1] = copy.deepcopy(row)
    elif fault == 'metadata': row['state'] = 'Ready'
    elif fault == 'origin': report['origin'] = 'http://user:secret@127.0.0.1:6006'
    elif fault == 'theme': row['variant']['theme'] = 'dark'
    elif fault == 'story-path': row['storyPath'] += '&t=secret'
    elif fault == 'digest': row['expected'] = 'a' * 64
    elif fault == 'status': row['status'] = 'match'
    elif fault == 'bool-size': row['variant']['width'] = True
    elif fault == 'unsafe-source': write(source / 'sources.json', [dict(path='../secret', text='oops')])
    elif fault == 'binary-source': write(source / 'sources.json', [dict(path='src/view.tsx', text='bad\u0000text')])
    elif fault == 'sources-symlink':
        (source / 'sources.json').rename(source / 'other.json')
        (source / 'sources.json').symlink_to('other.json')
    elif fault in ('symlink', 'missing-image', 'png-size'):
        image = source / 'images' / (row['expected'] + '.png')
        image.unlink()
        if fault == 'symlink':
            other = write(tmp_path / 'image.png', png(1440, 900))
            image.symlink_to(other)
        elif fault == 'png-size':
            data = png(1, 1)
            row['expected'] = hashlib.sha256(data).hexdigest()
            write(source / 'images' / (row['expected'] + '.png'), data)
    elif fault == 'inventory': report['inventory'][0]['state'] = 'Missing state'
    elif fault == 'extra-variant': row['variant']['id'] = 'tablet'
    write(source / 'report.json', report)
    register(offline, source, expect=2)
    assert not (offline / 'state' / 'storybook' / 'review-1').exists()


def test_unregistered_and_companion_origin_cannot_publish(app, tmp_path):
    path = write(tmp_path / 'step.json', dict(v=1, kind='storybook-review', stage='ux-review', title='No', revision='review-1'))
    assert run('step', app.session, path)[0] == 2
    source = tmp_path / 'bundle'
    report = bundle(source)
    report['origin'] = f'http://127.0.0.1:{app.port}'
    write(source / 'report.json', report)
    register(app.session, source, expect=2)


def test_session_token_never_enters_public_report(app, tmp_path):
    source = tmp_path / 'bundle'
    report = bundle(source)
    report['environment'] += '; ' + app.token
    write(source / 'report.json', report)
    register(app.session, source, expect=2)


@pytest.mark.parametrize('explicit_defaults', [False, True])
def test_explicit_theme_coverage_and_encoded_conditions(offline, tmp_path, explicit_defaults):
    source = tmp_path / 'bundle'
    report = bundle(source)
    dark = dict(id='mobile-dark', width=390, height=844, theme='dark', args='label:Try again',
                globals='theme:dark', themeReady='[data-theme="dark"]')
    report['inventory'][0]['variants'] = (copy.deepcopy(DEFAULTS) if explicit_defaults else []) + [dark]
    row = copy.deepcopy(report['views'][1])
    row['variant'] = dark
    row['storyPath'] += '&args=label%3ATry%20again&globals=theme%3Adark'
    report['views'].append(row)
    write(source / 'report.json', report)
    register(offline, source)
    copied = json.loads((offline / 'state' / 'storybook' / 'review-1' / 'report.json').read_text())
    assert copied['inventory'] == report['inventory']
    # A retry cannot omit an explicitly declared theme, even with all defaults present.
    report['revision'] = 'review-2'
    report['views'].pop()
    write(source / 'report.json', report)
    register(offline, source, expect=2)


@pytest.mark.parametrize('damage', ['receipt', 'event'])
def test_export_requires_original_receipt_and_accepted_event(app, tmp_path, damage):
    source = tmp_path / 'bundle'
    bundle(source)
    register(app.session, source)
    step = publish(app)
    assert submit(app, step, 'looks-right')[0] == 204
    if damage == 'receipt':
        (app.state / 'storybook' / 'review-1' / 'receipt.json').unlink()
    else:
        (app.state / 'app-events').write_text('')
    out = tmp_path / 'out'
    export(app.session, 'review-1', out, expect=2)
    assert not out.exists()


def test_new_revision_retains_old_threads_and_cannot_move_them(app, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source)
    register(app.session, source)
    first = publish(app)
    pin = 'story:review-1/checkout/mobile/x0-y0'
    assert app.event('comment', {'block_id': pin, 'text': 'Move this'})[0] == 204
    thread = app.snapshot()['threads'][0]['id']
    app.cli('reply', app.session, thread, '--text', 'Changed in next revision')
    assert submit(app, first, 'needs-changes')[0] == 204
    bundle(source, revision='review-2')
    register(app.session, source)
    second = publish(app, 'review-2')
    assert app.event('comment', {'block_id': pin, 'text': 'Old pin', 'thread_id': thread})[0] == 400
    assert submit(app, first, 'looks-right')[0] == 409
    assert submit(app, second, 'looks-right')[0] == 204
    export(app.session, 'review-2', tmp_path / 'approved')
    receipt = json.loads((tmp_path / 'approved' / 'approval.json').read_text())
    assert receipt['threads'][0]['block_id'] == pin


@pytest.mark.parametrize('fault', ['forged-match', 'no-diff', 'unchanged', 'no-actual', 'no-expected', 'zero-changed', 'diff-size'])
def test_comparison_rejects_contradictory_evidence(offline, tmp_path, fault):
    source = tmp_path / 'comparison'
    report = bundle(source, mode='compare')
    row = report['views'][0]
    actual = png(1440, 900, color=1)
    digest = hashlib.sha256(actual).hexdigest()
    write(source / 'images' / (digest + '.png'), actual)
    row.update(status='changed', actual=digest, diff=digest, changedPixels=1440*900)
    if fault == 'forged-match':
        row.update(status='match', changedPixels=0)
        row.pop('diff')
    elif fault == 'no-diff': row.pop('diff')
    elif fault == 'unchanged': row['actual'] = row['expected']
    elif fault == 'no-actual': row.pop('actual')
    elif fault == 'no-expected': row.pop('expected')
    elif fault == 'zero-changed': row['changedPixels'] = 0
    elif fault == 'diff-size':
        data = png(1, 1, color=1)
        row['diff'] = hashlib.sha256(data).hexdigest()
        write(source / 'images' / (row['diff'] + '.png'), data)
    write(source / 'report.json', report)
    register(offline, source, expect=2)


def test_match_compares_pixels_not_png_encoding(offline, tmp_path):
    source = tmp_path / 'comparison'
    report = bundle(source, mode='compare')
    for row in report['views']:
        data = png(row['variant']['width'], row['variant']['height'], level=0)
        row['actual'] = hashlib.sha256(data).hexdigest()
        assert row['actual'] != row['expected']
        write(source / 'images' / (row['actual'] + '.png'), data)
    write(source / 'report.json', report)
    register(offline, source)


def test_design_tokens_are_source_code_not_credentials(offline, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source)
    write(source / 'sources.json', [dict(path='src/design-tokens.ts', text='export const spacing = 8;')])
    register(offline, source)


def test_unverified_comparison_with_candidate_still_blocks_continue(app, tmp_path):
    source = tmp_path / 'comparison'
    report = bundle(source, mode='compare', status='unverified')
    for row in report['views']:
        row.pop('changedPixels')
    write(source / 'report.json', report)
    register(app.session, source)
    step = publish(app)
    assert submit(app, step, 'continue')[0] == 400
    assert submit(app, step, 'retry')[0] == 204


def test_registry_directory_cannot_redirect_writes(offline, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source)
    outside = tmp_path / 'outside'
    outside.mkdir()
    (offline / 'state' / 'storybook').symlink_to(outside, target_is_directory=True)
    register(offline, source, expect=2)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize('where', ['escaped-report', 'source'])
def test_session_token_cannot_hide_in_json_escapes_or_source(app, tmp_path, where):
    source = tmp_path / 'bundle'
    report = bundle(source)
    if where == 'escaped-report':
        report['environment'] = app.token
        raw = json.dumps(report).replace(app.token, '\\u%04x%s' % (ord(app.token[0]), app.token[1:]))
        (source / 'report.json').write_text(raw)
    else:
        write(source / 'sources.json', [dict(path='src/view.tsx', text="const credential = '" + app.token + "';")])
    register(app.session, source, expect=2)


def test_storybook_comments_cannot_bypass_frozen_target_validation(app, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source)
    register(app.session, source)
    publish(app)
    assert app.event('comment', {'block_id': 'checkout', 'text': 'Unbound pin'})[0] == 400
    assert app.snapshot()['threads'] == []
    assert app.event('chat', {'text': 'General feedback still works'})[0] == 204


def test_unverified_without_image_allows_recovery_but_not_pins_or_approval(app, tmp_path):
    source = tmp_path / 'bundle'
    report = bundle(source, status='unverified')
    for row in report['views']:
        row.pop('expected')
    write(source / 'report.json', report)
    register(app.session, source)
    step = publish(app)
    assert app.event('comment', {'block_id': 'story:review-1/checkout/mobile/x0-y0', 'text': 'No image'})[0] == 400
    assert submit(app, step, 'looks-right')[0] == 400
    assert submit(app, step, 'offline')[0] == 204


@pytest.mark.parametrize('damage', ['event-payload', 'boolean-version'])
def test_export_rejects_malformed_receipt_with_usage_error(app, tmp_path, damage):
    source = tmp_path / 'bundle'
    bundle(source)
    register(app.session, source)
    step = publish(app)
    assert submit(app, step, 'looks-right')[0] == 204
    path = app.state / 'storybook' / 'review-1' / 'receipt.json'
    receipt = json.loads(path.read_text())
    if damage == 'event-payload':
        receipt['event']['payload'] = []
    else:
        receipt['v'] = True
    write(path, receipt)
    export(app.session, 'review-1', tmp_path / 'out', expect=2)


@pytest.mark.parametrize('explicit', [False, True])
def test_default_variant_declarations_preserve_inventory(offline, tmp_path, explicit):
    source = tmp_path / 'bundle'
    report = bundle(source)
    if explicit:
        # Order is immaterial, but the declarations themselves must be exact.
        report['inventory'][0]['variants'] = copy.deepcopy(DEFAULTS[::-1])
        write(source / 'report.json', report)
    register(offline, source)
    private = offline / 'state/storybook/review-1'
    assert json.loads((private / 'report.json').read_bytes())['inventory'] == report['inventory']


@pytest.mark.parametrize('variants', [
    [DEFAULTS[0]], [DEFAULTS[1]],
    DEFAULTS + [DEFAULTS[0]],
    [dict(DEFAULTS[0], width=1200), DEFAULTS[1]],
    [dict(DEFAULTS[0], args='label:changed'), DEFAULTS[1]],
    [DEFAULTS[0], dict(DEFAULTS[1], theme='dark', globals='theme:dark', themeReady='.dark')],
    [dict(id='dark', width=390, height=844, theme='dark')],
    [dict(id='dark', width=390, height=844, theme='dark', globals='theme:dark')],
    [dict(id='dark', width=390, height=844, theme='dark', themeReady='.dark')],
    [dict(id='extra', width=390, height=844, theme='')],
    [dict(id='extra', width=390, height=844, theme='default')] * 2,
])
def test_variant_input_rejects_partial_defaults_overrides_duplicates_and_invalid_themes(tmp_path, variants):
    case = bundle(tmp_path / 'bundle')['inventory'][0]
    case['variants'] = copy.deepcopy(variants)
    with pytest.raises(storybook.StorybookError):
        storybook.inventory_pairs([case])


def test_registration_does_not_retain_all_inflated_screenshots(offline, tmp_path, monkeypatch):
    source = tmp_path / 'bundle'
    report = bundle(source)
    original_case = copy.deepcopy(report['inventory'][0])
    original_views = copy.deepcopy(report['views'])
    for index in (1, 2):
        case = dict(original_case, id=f'case-{index}', state=f'State {index}')
        report['inventory'].append(case)
        for original in original_views:
            row = dict(original, **case)
            data = png(row['variant']['width'], row['variant']['height'], color=index)
            row['expected'] = hashlib.sha256(data).hexdigest()
            write(source / 'images' / (row['expected'] + '.png'), data)
            report['views'].append(row)
    write(source / 'report.json', report)
    decode, buffers, retained = storybook.decode_png, [], []

    class Pixels(bytearray):
        pass

    def tracked_decode(data):
        retained.append(sum(ref() is not None for ref in buffers))
        width, height, rgba = decode(data)
        pixels = Pixels(rgba)
        buffers.append(weakref.ref(pixels))
        return width, height, pixels

    monkeypatch.setattr(storybook, 'decode_png', tracked_decode)
    storybook.register(AppState(offline), source)
    assert len(buffers) == 6  # All six distinct screenshots were actually validated.
    assert max(retained) <= 1, 'registration accumulated decoded full-page RGBA buffers'
    assert not any(ref() is not None for ref in buffers)


def test_registered_consumers_never_decode_again_and_get_reads_only_its_target(app, tmp_path, monkeypatch):
    source = tmp_path / 'bundle'
    report = bundle(source)
    state = AppState(app.session)
    storybook.register(state, source)

    def no_decode(_):
        pytest.fail('registered evidence was decoded again under the app lock')

    monkeypatch.setattr(storybook, 'decode_png', no_decode)
    storybook.check_publish(state, 'review-1')
    step = publish(app)
    reads, read_file = [], storybook.read_file

    def tracked_read(directory, name, limit):
        reads.append(name)
        return read_file(directory, name, limit)

    monkeypatch.setattr(storybook, 'read_file', tracked_read)
    for name in ['report.json', 'images/' + report['views'][0]['expected'] + '.png']:
        reads.clear()
        assert storybook.public_file(state, 'review-1/' + name)[0] == (source / name).read_bytes()
        assert reads == ['registration.json', name]
    reads.clear()
    unregistered = png(1, 1)
    extra = 'images/' + hashlib.sha256(unregistered).hexdigest() + '.png'
    write(app.state / 'storybook/review-1' / extra, unregistered)
    assert storybook.public_file(state, 'review-1/' + extra) is None
    assert app.request('GET', '/_quirk/storybook/review-1/' + extra + '?t=' + app.token)[0] == 404
    assert reads == ['registration.json']
    with state.lock():
        storybook.check_pin(state, {'block_id': 'story:review-1/checkout/mobile/x0-y0'})
        storybook.check_verdict(state, state.snapshot()['step'], {'verdict': 'looks-right'})
    assert submit(app, step, 'looks-right')[0] == 204
    storybook.export(state, 'review-1', tmp_path / 'approved')


@pytest.mark.parametrize('damage', ['missing-image', 'changed-image', 'symlink-image', 'sources'])
def test_broken_evidence_isolated_on_get_but_blocks_submit_and_signed_export(app, tmp_path, damage):
    source = tmp_path / 'bundle'
    report = bundle(source)
    register(app.session, source)
    step = publish(app)
    private = app.state / 'storybook/review-1'
    image = 'images/' + report['views'][0]['expected'] + '.png'
    target = private / ('sources.json' if damage == 'sources' else image)
    original = target.read_bytes()

    def break_evidence():
        if damage == 'missing-image':
            target.unlink()
        elif damage == 'symlink-image':
            target.unlink()
            target.symlink_to(source / image)
        else:
            target.write_bytes(original + b'changed')

    break_evidence()
    base = '/_quirk/storybook/review-1/'

    def get(name):
        return app.request('GET', base + name + '?t=' + app.token)

    status, data, _ = get('report.json')
    assert status == 200
    assert json.loads(data) == report
    healthy = 'images/' + report['views'][1]['expected'] + '.png'
    assert get(healthy)[0:2] == (200, (source / healthy).read_bytes())
    assert get(image)[0] == (200 if damage == 'sources' else 404)
    assert get('sources.json')[0] == 404
    assert submit(app, step, 'looks-right')[0] == 400
    if target.is_symlink():
        target.unlink()
    target.write_bytes(original)
    assert submit(app, step, 'looks-right')[0] == 204
    break_evidence()
    export(app.session, 'review-1', tmp_path / 'out', expect=2)
    assert not (tmp_path / 'out').exists()


def test_comparison_rechecks_absence_of_sources_at_submit(app, tmp_path):
    source = tmp_path / 'bundle'
    bundle(source, mode='compare')
    register(app.session, source)
    step = publish(app)
    write(app.state / 'storybook/review-1/sources.json', [])
    assert submit(app, step, 'continue')[0] == 400


@pytest.mark.parametrize('damage', ['inventory', 'mode'])
def test_report_metadata_cannot_change_after_registration(app, tmp_path, damage):
    source = tmp_path / 'bundle'
    report = bundle(source)
    register(app.session, source)
    step = publish(app)
    target = app.state / 'storybook/review-1/report.json'
    if damage == 'inventory':
        # Otherwise-valid explicit defaults must not replace the pinned declaration.
        report['inventory'][0]['variants'] = copy.deepcopy(DEFAULTS)
    else:
        report['mode'] = 'compare'
        for row in report['views']:
            row.update(status='match', actual=row['expected'], changedPixels=0)
    write(target, report)
    assert app.request('GET', '/_quirk/storybook/review-1/report.json?t=' + app.token)[0] == 404
    assert submit(app, step, 'looks-right')[0] == 400
    target.write_bytes((source / 'report.json').read_bytes())
    assert submit(app, step, 'looks-right')[0] == 204
    write(target, report)
    export(app.session, 'review-1', tmp_path / 'out', expect=2)
    assert not (tmp_path / 'out').exists()


def test_legacy_mock_review_keeps_normal_pins_and_submit_payloads(app):
    step = app.step(dict(v=1, kind='mock-review', stage='ux-review', title='Offline review', version=1))
    assert app.event('comment', {'block_id': 'mock:v1/home/default/cta/x10-y20', 'text': 'Keep this'})[0] == 204
    assert app.request('GET', '/_quirk/mock/1?t=' + app.token)[0] == 200
    assert app.event('submit', {'verdict': 'looks-right', 'visited': ['home'], 'marks': []}, nonce=step['nonce'])[0] == 204
