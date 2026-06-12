"""Smoke tests for ox_proc using short-lived child scripts."""

import sys
import textwrap
import time

import pytest

import ox_proc

CHILD_OK = textwrap.dedent("""
    import ox_proc
    ox_proc.post_message('step 1', progress=0.5)
    print('hello stdout')
    ox_proc.write_result({'answer': 42})
""")

CHILD_CRASH = textwrap.dedent("""
    import ox_proc
    ox_proc.post_message('about to crash')
    raise SystemExit(3)
""")


def _launch_snippet(snippet, slug, base_dir, **kwargs):
    return ox_proc.launch([sys.executable, '-c', snippet], slug,
                          base_dir=base_dir, **kwargs)


def _wait_for_end(run_id, base_dir, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = ox_proc.get_info(run_id, base_dir)
        if info['state'] != 'running':
            return info
        time.sleep(0.1)
    raise AssertionError(f'Run {run_id} still running after {timeout}s')


def test_successful_run(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_OK, 'ok', base, description='demo')
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'finished'
    assert info['result']['result'] == {'answer': 42}
    assert info['messages'][-1]['text'] == 'step 1'
    assert 'hello stdout' in info['stdout_tail']
    assert info['description'] == 'demo'
    assert info['elapsed_seconds'] >= 0


def test_crashed_run_reports_died(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_CRASH, 'crash', base)
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'died'
    assert info['result'] is None


def test_kill_and_count_live(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '60'], 'sleepy', base_dir=base)
    assert ox_proc.count_live(base) == {'sleepy': 1}
    assert ox_proc.kill_run(run_id, base)
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'killed'
    assert ox_proc.count_live(base) == {}


def test_max_live_limit(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '60'], 'busy', base_dir=base)
    with pytest.raises(ox_proc.TooManyLiveError):
        ox_proc.launch(['sleep', '60'], 'busy', base_dir=base, max_live=1)
    ox_proc.kill_run(run_id, base)


def test_cleanup_deletes_finished(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_OK, 'gone', base)
    _wait_for_end(run_id, base)
    out = ox_proc.cleanup(base, ttl_override=0)
    assert run_id in out['deleted']
    assert ox_proc.get_info(run_id, base) is None


def test_cleanup_kills_over_runtime(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '60'], 'long', base_dir=base,
                            max_runtime_seconds=0)
    time.sleep(0.2)
    out = ox_proc.cleanup(base)
    assert run_id in out['killed']


def test_invalid_slug_rejected(tmp_path):
    with pytest.raises(ValueError):
        ox_proc.launch(['true'], 'Bad Slug!', base_dir=str(tmp_path))
