"""Launch, monitor, and clean up detached external processes.

See `ox_proc.core` for full documentation.  The public API is
re-exported here so callers can simply ``import ox_proc``.
"""

from ox_proc.core import (
    DEFAULT_MAX_AGE_SECONDS,
    DEFAULT_MAX_RUNTIME_SECONDS,
    DEFAULT_TTL_SECONDS,
    RUN_DIR_ENV_VAR,
    OxProcError,
    TooManyLiveError,
    cleanup,
    count_live,
    default_base_dir,
    generate_run_id,
    get_info,
    kill_run,
    launch,
    post_message,
    run_dir_for,
    write_result,
    is_managed,
    list_runs,
    is_alive,
    current_run_dir,
)

__version__ = '0.1.5'

__all__ = [
    'DEFAULT_MAX_AGE_SECONDS',
    'DEFAULT_MAX_RUNTIME_SECONDS',
    'DEFAULT_TTL_SECONDS',
    'RUN_DIR_ENV_VAR',
    'OxProcError',
    'TooManyLiveError',
    'cleanup',
    'count_live',
    'default_base_dir',
    'generate_run_id',
    'get_info',
    'kill_run',
    'launch',
    'post_message',
    'run_dir_for',
    'write_result',
    'is_managed',
    'list_runs',
    'is_alive',
    'current_run_dir',
]
