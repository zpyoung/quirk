"""Cross the real companion, review and optional sharing boundaries in disposable sessions."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_brainstorming_wayfinder import install_fake_github
from tests.test_companion_app_server import App, SPEC_INTERACTIVE, SPEC_MD, start_app, stop_app
from tests.test_interactive_logic_spec import V2_STAGE1, V2_STAGE2, load_json, make_v2_spec, run_cli

WAYFINDER = Path(__file__).resolve().parents[1] / 'skills' / 'brainstorming' / 'scripts' / 'wayfinder.py'


def tracker(env, operation, session, *args, rejected=False):
    result = subprocess.run([sys.executable, str(WAYFINDER), operation, str(session), *args],
                            text=True, capture_output=True, env=env, timeout=15)
    if rejected:
        assert result.returncode != 0, result.stdout
        return
    assert result.returncode == 0, result.stderr or result.stdout
    return json.loads(result.stdout)


def answer_preview(app: App, preview: dict, choice: str):
    prompt = app.step(preview['approval_step'])
    key = f"share-{preview['preview_id']}"
    assert app.event('submit', {'answers': {key: {'selected': [choice]}}}, nonce=prompt['nonce'])[0] == 204


@pytest.fixture
def interview(tmp_path: Path):
    server = start_app(tmp_path / 'app', tmp_path / '.quirk' / 'brainstorm' / 'archive')
    try:
        yield server
    finally:
        stop_app(server)


def agree_on_index(app: App) -> dict:
    term = load_json(V2_STAGE1 / 'logic.json')['sections']['glossary'][0]
    record = {'id': 'index', 'stage': 'questions', 'area': 'Storage', 'kind': 'term',
              'label': term['term'], 'value': term['definition'], 'status': 'confirmed'}
    source = app.session / 'terms.json'
    source.write_text(json.dumps([record]), encoding='utf-8')
    app.cli('decide', app.session, source)
    return app.snapshot()['decisions'][0]


@pytest.mark.parametrize(('source', 'export', 'status'), [
    (V2_STAGE1, 'with-drop-and-rewrite.json', 'Stage 1 approved'),
    (V2_STAGE2, 'signed.json', 'Approved'),
])
def test_staged_review_respects_format_and_approval_stage(interview: App, source: Path, export: str, status: str):
    app = interview
    term = agree_on_index(app)
    draft = make_v2_spec(app.session / 'drafts', source, source.name)
    rendered = run_cli('render', str(draft))
    assert rendered.returncode == 0, rendered.stderr
    markdown = (draft / 'logic.md').read_text(encoding='utf-8')
    assert term['value'] in markdown
    md = app.step({**SPEC_MD, 'spec_path': str(draft / 'logic.md'),
                   'sections': [{'id': 'archive', 'title': 'Archive', 'body_md': markdown}]})
    assert app.event('submit', {'verdict': 'changes'}, nonce=md['nonce'])[0] == 204
    app.cli('review', app.session, draft / 'review.html')
    review = app.step(SPEC_INTERACTIVE)
    # A Markdown sign-off must not be usable on the embedded two-stage review.
    assert app.event('submit', {'verdict': 'sign-off'}, nonce=review['nonce'])[0] == 400
    code, body = app.post('/_quirk/review/export', load_json(source / 'exports' / export))
    assert code == 200, body
    saved = Path(json.loads(body)['path'])
    assert saved.parent.resolve() == draft.resolve()
    folded = run_cli('fold', str(draft), str(saved))
    assert folded.returncode == 0, folded.stderr
    logic = load_json(draft / 'logic.json')
    assert logic['status'] == status
    assert bool(logic.get('signoff')) == (status == 'Approved')
    assert term['value'] in (draft / 'logic.md').read_text(encoding='utf-8')


def test_share_selected_decisions_after_consent_and_recover_a_lost_create(interview: App, tmp_path: Path):
    app = interview
    term = agree_on_index(app)
    env, remote = install_fake_github(tmp_path)
    assert app.event('chat', {'text': 'Private discussion: vendor estimate'})[0] == 204
    export = {
        'map_id': 'archive', 'destination': 'Agree on a portable archive format',
        'notes': [term['value']], 'unknowns': [], 'exclusions': [],
        'threads': [
            {'id': 'format', 'title': 'Choose an index format', 'question': 'Which readers must work?',
             'type': 'discussion', 'blocked_by': []},
            {'id': 'example', 'title': 'Try a large archive', 'question': 'Can a reader browse 5000 entries?',
             'type': 'prototype', 'blocked_by': ['format']},
        ],
    }
    source = app.session / 'map.json'
    source.write_text(json.dumps(export), encoding='utf-8')

    def preview_and_answer(choice, *, recovering=False):
        preview = tracker(env, 'preview', app.session, '--repo', 'example/designs')
        if recovering:
            assert {op['target'] for op in preview['operations'] if op['action'] == 'create'} == {'format', 'example'}
        else:
            assert term['value'] in json.dumps(preview['operations'])
        assert 'vendor estimate' not in json.dumps(preview)
        answer_preview(app, preview, choice)
        return preview['preview_id']

    declined = preview_and_answer('decline')
    tracker(env, 'apply', app.session, '--approved', declined, rejected=True)
    stale = preview_and_answer('approve')
    export['destination'] = 'Agree on the portable index alone'
    source.write_text(json.dumps(export), encoding='utf-8')
    tracker(env, 'apply', app.session, '--approved', stale, rejected=True)
    state = load_json(remote)
    assert not state['writes']

    state['lose_create_result'] = True
    remote.write_text(json.dumps(state), encoding='utf-8')
    approved = preview_and_answer('approve')
    tracker(env, 'apply', app.session, '--approved', approved, rejected=True)
    state = load_json(remote)
    assert len(state['issues']) == 1
    state['lose_create_result'] = False
    remote.write_text(json.dumps(state), encoding='utf-8')
    assert term['value'] in state['issues']['1']['body']
    resumed = preview_and_answer('approve', recovering=True)
    result = tracker(env, 'apply', app.session, '--approved', resumed)
    assert len(load_json(remote)['issues']) == 3
    assert 'vendor estimate' not in remote.read_text(encoding='utf-8')

    other_session = tmp_path / 'tomorrow'
    other_session.mkdir()
    shared = tracker(env, 'resume', other_session, '--map', result['map_url'])
    assert {item['id']: item['ready'] for item in shared['threads']} == {'format': True, 'example': False}
    assert shared['map_id'] == export['map_id']
    assert not (other_session / 'map.json').exists()
