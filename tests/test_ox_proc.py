"""Smoke tests for ox_proc covering every public function.

Each test uses a fresh ``tmp_path`` as ``base_dir`` so the real
default directory is never touched.  Kill/delete paths are exercised
with very short ``max_runtime_seconds`` / ``ttl`` values rather than
by waiting out real timeouts.
"""

import os
import sys
import textwrap
import time

import pytest

import ox_proc

# A child that posts a message, prints to stdout/stderr, and writes a
# result -- the happy path.
CHILD_OK = textwrap.dedent("""
    import sys
    import ox_proc
    ox_proc.post_message('step 1', progress=0.5)
    print('hello stdout')
    print('hello stderr', file=sys.stderr)
    ox_proc.write_result({'answer': 42})
""")

# A child that posts a message then exits nonzero without writing a
# result -- the "died" path.
CHILD_CRASH = textwrap.dedent("""
    import ox_proc
    ox_proc.post_message('about to crash')
    raise SystemExit(3)
""")

# A child that reports whether it is managed and what its run dir is,
# via its result, then exits.
CHILD_INTROSPECT = textwrap.dedent("""
    import ox_proc
    ox_proc.write_result({
        'managed': ox_proc.is_managed(),
        'run_dir': ox_proc.current_run_dir(),
    })
""")


def _launch_snippet(snippet, slug, base_dir, **kwargs):
    """Launch a Python snippet as a child and return its run ID."""
    return ox_proc.launch([sys.executable, '-c', snippet], slug,
                          base_dir=base_dir, **kwargs)


def _wait_for_end(run_id, base_dir, timeout=10.0):
    """Poll until the run leaves the running state; return its info."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = ox_proc.get_info(run_id, base_dir)
        if info['state'] != 'running':
            return info
        time.sleep(0.05)
    raise AssertionError(f'Run {run_id} still running after {timeout}s')


# ----------------------------------------------------------------------
# Pure / path-helper functions
# ----------------------------------------------------------------------

def test_default_base_dir_includes_username():
    import getpass
    base = ox_proc.default_base_dir()
    assert getpass.getuser() in base
    assert base.endswith(f'ox_proc-{getpass.getuser()}')


def test_generate_run_id_shape_and_uniqueness():
    a = ox_proc.generate_run_id('myslug')
    b = ox_proc.generate_run_id('myslug')
    assert a.startswith('myslug-')
    assert a != b                      # random suffix differs
    assert len(a.rsplit('-', 2)) == 3  # slug-stamp-rand


def test_generate_run_id_rejects_bad_slug():
    with pytest.raises(ValueError):
        ox_proc.generate_run_id('Bad Slug!')


def test_run_dir_for_layout(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.generate_run_id('myslug')
    run_dir = ox_proc.run_dir_for(run_id, base)
    # <base>/<slug>/<run_id>
    assert run_dir == os.path.join(base, 'myslug', run_id)


# ----------------------------------------------------------------------
# launch + child-side functions + get_info
# ----------------------------------------------------------------------

def test_successful_run(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_OK, 'ok', base, description='demo')
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'finished'
    assert info['result']['result'] == {'answer': 42}
    assert info['messages'][-1]['text'] == 'step 1'
    assert info['messages'][-1]['progress'] == 0.5
    assert 'hello stdout' in info['stdout_tail']
    assert 'hello stderr' in info['stderr_tail']
    assert info['description'] == 'demo'
    assert info['elapsed_seconds'] >= 0
    assert info['cmd'][0] == sys.executable


def test_crashed_run_reports_died(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_CRASH, 'crash', base)
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'died'
    assert info['result'] is None
    assert info['messages'][-1]['text'] == 'about to crash'


def test_env_updates_passed_and_keys_recorded(tmp_path):
    base = str(tmp_path)
    snippet = textwrap.dedent("""
        import os
        import ox_proc
        ox_proc.write_result(os.environ.get('MY_VAR'))
    """)
    run_id = ox_proc.launch([sys.executable, '-c', snippet], 'envtest',
                            base_dir=base, env_updates={'MY_VAR': 'xyz'})
    info = _wait_for_end(run_id, base)
    assert info['result']['result'] == 'xyz'
    assert info['env_update_keys'] == ['MY_VAR']


def test_get_info_unknown_run_returns_none(tmp_path):
    assert ox_proc.get_info('nope-20200101T000000-dead', str(tmp_path)) \
        is None


def test_cwd_makes_package_importable(tmp_path):
    base = str(tmp_path / 'runs')
    pkg_root = tmp_path / 'pkgroot'
    (pkg_root / 'mypkg').mkdir(parents=True)
    (pkg_root / 'mypkg' / '__init__.py').write_text("VALUE = 'ok'\n")
    (pkg_root / 'runner.py').write_text(
        'import mypkg\nimport ox_proc\n'
        'ox_proc.write_result(mypkg.VALUE)\n')
    cmd = [sys.executable, '-m', 'runner']

    # Without cwd the child cannot import the package -> dies.
    no_cwd = ox_proc.launch(cmd, 'nocwd', base_dir=base)
    assert _wait_for_end(no_cwd, base)['state'] == 'died'

    # With cwd set, -m puts that dir on sys.path -> import succeeds.
    with_cwd = ox_proc.launch(cmd, 'withcwd', base_dir=base,
                              cwd=str(pkg_root))
    info = _wait_for_end(with_cwd, base)
    assert info['state'] == 'finished'
    assert info['result']['result'] == 'ok'


def test_cwd_stored_absolute(tmp_path):
    base = str(tmp_path / 'runs')
    target = tmp_path / 'workdir'
    target.mkdir()
    rel = os.path.relpath(str(target))
    run_id = ox_proc.launch([sys.executable, '-c', 'pass'], 'cwdabs',
                            base_dir=base, cwd=rel)
    info = ox_proc.get_info(run_id, base)
    assert os.path.isabs(info['cwd'])
    assert info['cwd'] == str(target)


def test_cwd_none_recorded_as_none(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_OK, 'cwdnone', base)
    assert ox_proc.get_info(run_id, base)['cwd'] is None


def test_cwd_nonexistent_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ox_proc.launch([sys.executable, '-c', 'pass'], 'cwdbad',
                       base_dir=str(tmp_path), cwd='/no/such/dir/xyz')


# ----------------------------------------------------------------------
# is_managed / current_run_dir (both sides)
# ----------------------------------------------------------------------

def test_is_managed_false_in_test_process():
    # The test runner was not launched via ox_proc.
    assert ox_proc.is_managed() is False


def test_current_run_dir_raises_when_unmanaged(monkeypatch):
    monkeypatch.delenv(ox_proc.RUN_DIR_ENV_VAR, raising=False)
    with pytest.raises(ox_proc.OxProcError):
        ox_proc.current_run_dir()


def test_child_sees_itself_as_managed(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_INTROSPECT, 'introspect', base)
    info = _wait_for_end(run_id, base)
    assert info['result']['result']['managed'] is True
    expected_dir = ox_proc.run_dir_for(run_id, base)
    assert info['result']['result']['run_dir'] == expected_dir


# ----------------------------------------------------------------------
# is_alive
# ----------------------------------------------------------------------

def test_is_alive_true_then_false(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '30'], 'alive', base_dir=base)
    status = ox_proc.get_info(run_id, base)
    assert ox_proc.is_alive(status) is True
    ox_proc.kill_run(run_id, base)
    # SIGTERM is asynchronous: the status flips to "killed" immediately
    # but the OS process may linger briefly, so poll is_alive directly.
    deadline = time.time() + 10.0
    while time.time() < deadline and ox_proc.is_alive(status):
        time.sleep(0.05)
    assert ox_proc.is_alive(status) is False


# ----------------------------------------------------------------------
# get_runs / count_live
# ----------------------------------------------------------------------

def test_get_runs_filtering_and_shape(tmp_path):
    base = str(tmp_path)
    ok_id = _launch_snippet(CHILD_OK, 'alpha', base)
    sleep_id = ox_proc.launch(['sleep', '30'], 'beta', base_dir=base)
    _wait_for_end(ok_id, base)

    # No filter: dict keyed by run ID, value is the status dict.
    runs = ox_proc.get_runs(base_dir=base)
    assert set(runs) == {ok_id, sleep_id}
    assert runs[ok_id]['state'] == 'finished'
    assert runs[ok_id]['slug'] == 'alpha'
    assert runs[sleep_id]['state'] == 'running'

    # Keys come back in sorted (slug-then-run-id) order.
    assert list(runs) == sorted(runs)

    # Filter by slug.
    by_slug = ox_proc.get_runs(slug='alpha', base_dir=base)
    assert set(by_slug) == {ok_id}

    # Filter by state.
    assert set(ox_proc.get_runs(state='running', base_dir=base)) \
        == {sleep_id}
    assert set(ox_proc.get_runs(state='finished', base_dir=base)) \
        == {ok_id}

    ox_proc.kill_run(sleep_id, base)


def test_count_live(tmp_path):
    base = str(tmp_path)
    a = ox_proc.launch(['sleep', '30'], 'svc', base_dir=base)
    b = ox_proc.launch(['sleep', '30'], 'svc', base_dir=base)
    c = ox_proc.launch(['sleep', '30'], 'other', base_dir=base)
    assert ox_proc.count_live(base) == {'svc': 2, 'other': 1}
    ox_proc.kill_run(a, base)
    ox_proc.kill_run(b, base)
    ox_proc.kill_run(c, base)
    _wait_for_end(c, base)
    assert ox_proc.count_live(base) == {}


# ----------------------------------------------------------------------
# max_live limit
# ----------------------------------------------------------------------

def test_max_live_limit(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '30'], 'busy', base_dir=base)
    with pytest.raises(ox_proc.TooManyLiveError):
        ox_proc.launch(['sleep', '30'], 'busy', base_dir=base, max_live=1)
    ox_proc.kill_run(run_id, base)


# ----------------------------------------------------------------------
# kill_run
# ----------------------------------------------------------------------

def test_kill_run(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '60'], 'sleepy', base_dir=base)
    assert ox_proc.kill_run(run_id, base) is True
    info = _wait_for_end(run_id, base)
    assert info['state'] == 'killed'
    # Killing again is a no-op (already not running).
    assert ox_proc.kill_run(run_id, base) is False


def test_kill_run_unknown_returns_false(tmp_path):
    assert ox_proc.kill_run('nope-20200101T000000-dead',
                            str(tmp_path)) is False


# ----------------------------------------------------------------------
# cleanup: deletion, over-runtime kill, and census shape
# ----------------------------------------------------------------------

def test_cleanup_deletes_finished_with_short_ttl(tmp_path):
    base = str(tmp_path)
    run_id = _launch_snippet(CHILD_OK, 'gone', base)
    _wait_for_end(run_id, base)
    census = ox_proc.cleanup(base, ttl_override=0)
    assert run_id in census['deleted']
    assert ox_proc.get_info(run_id, base) is None


def test_cleanup_kills_over_runtime(tmp_path):
    base = str(tmp_path)
    run_id = ox_proc.launch(['sleep', '60'], 'long', base_dir=base,
                            max_runtime_seconds=0)
    time.sleep(0.2)
    census = ox_proc.cleanup(base)
    assert run_id in census['killed']
    # Census value reflects on-disk finalized state (re-read).
    assert census['killed'][run_id]['state'] == 'killed'
    assert census['killed'][run_id]['observed_end_time'] is not None


def test_cleanup_census_buckets(tmp_path):
    base = str(tmp_path)
    finished = _launch_snippet(CHILD_OK, 'fin', base)
    died = _launch_snippet(CHILD_CRASH, 'die', base)
    running = ox_proc.launch(['sleep', '30'], 'run', base_dir=base)
    _wait_for_end(finished, base)
    _wait_for_end(died, base)

    # High TTL so nothing finished/died gets deleted this pass.
    census = ox_proc.cleanup(base, ttl_override=10_000)
    assert set(census) == {'running', 'finished', 'died', 'killed',
                           'deleted'}
    assert running in census['running']
    assert finished in census['finished']
    assert died in census['died']
    # Each run appears under exactly one bucket.
    seen = [rid for bucket in census.values() for rid in bucket]
    assert sorted(seen) == sorted([finished, died, running])

    ox_proc.kill_run(running, base)


def test_cleanup_empty_base(tmp_path):
    census = ox_proc.cleanup(str(tmp_path))
    assert census == {'running': {}, 'finished': {}, 'died': {},
                      'killed': {}, 'deleted': {}}
