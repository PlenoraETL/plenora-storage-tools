"""Shared budgets, permission profiles, phase transitions and atomic JSON writes
for the fixture qualification scripts (collections, TLS fixtures, transfers)."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import time


UNSHARED_WRITE_BITS = 0o022
BASE_ACL = r'^user::[-r][-w][-x]\ngroup::[-r][-w][-x]\nother::[-r][-w][-x]$'

# Declarative file classes. ACL policy is rejection, never silent removal.
@dataclass(frozen=True)
class Permission:
    mode: int
    umask: int

PERMISSIONS = {
    'private_file': Permission(0o600, 0o077),
    'private_directory': Permission(0o700, 0o077),
    'fixture_file': Permission(0o644, 0o022),
    'fixture_directory': Permission(0o755, 0o022),
    'fixture_key': Permission(0o600, 0o022),
    'runner_directory': Permission(0o711, 0o022),
    'runner_binary': Permission(0o755, 0o022),
}

@contextmanager
def creation_profile(name):
    previous = os.umask(PERMISSIONS[name].umask)
    try:
        yield
    finally:
        os.umask(previous)

# All lifetime defaults for controller, lease and measurement adapters.
LEASE_SECONDS = 60
LEASE_MARGIN = 30
RENEW_SECONDS = 10
KILL_SECONDS = 10
POLL_SECONDS = 1
STALL_SECONDS = 9
LEASE_WAIT_LIMIT = 3600
ADMISSION_SECONDS = LEASE_WAIT_LIMIT + 120
EXIT_SECONDS = 30
CONNECT_SECONDS = 15
REMOTE_SECONDS = 60
EXPORT_SECONDS = 600
PREPARATION_POLL = 10
PREPARATION_SECONDS = 1800
TRANSFER_ROUND_TIMEOUT = 10800
TRANSFER_PHASE_TIMEOUT = 14400
COMMAND_TIMEOUT = 14400
CHILD_REAP_SECONDS = 5
COMMAND_GRACE_SECONDS = 60
TLS_SECONDS = 30
KEEPALIVE_SECONDS = 30
WORKFLOW_SECONDS = 4 * 3600
VM_SECONDS = 6 * 3600
REMOTE_POLL_SECONDS = 30
WATCHDOG_POLL = .05
WATCHDOG_JOIN = 1
PROCESS_POLL_SECONDS = .05
WORKER_SHUTDOWN_SECONDS = 5


# (machine, source, event) -> destination.
# new attempt; no transition can rewrite a completed attempt or its evidence.
TRANSITIONS = {
    ('phase', 'NEW', 'start'): 'RUNNING',
    ('phase', 'RUNNING', 'success'): 'PASS',
    ('phase', 'RUNNING', 'failure'): 'FAIL',
    ('phase', 'RUNNING', 'timeout'): 'TIMEOUT',
    ('phase', 'RUNNING', 'retry'): 'RUNNING',
    ('phase', 'FAIL', 'retry'): 'RUNNING',
    ('phase', 'PASS', 'reuse'): 'PASS',
}

def transition(machine, state, event):
    try:
        return TRANSITIONS[machine, state, event]
    except KeyError:
        raise ValueError('invalid campaign transition') from None


def atomic_write(path, writer, *, temporary=None, binary=False):
    """Publish one complete generation, after flush/fsync, under caller's lock.

    Retain the old destination on failure. Caller owns partial cleanup and
    redaction. This is process-crash durability, not a directory fsync claim.
    This self-contained function is also embedded in remote shell commands.
    """
    temporary = path.with_suffix('.pending') if temporary is None else temporary
    options = {} if binary else {'encoding': 'utf-8', 'newline': '\n'}
    with temporary.open('wb' if binary else 'w', **options) as stream:
        writer(stream)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def write_json(path, value):
    def encode(stream):
        json.dump(value, stream, indent=2)
        stream.write('\n')
    atomic_write(path, encode)

def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            value.update(block)
    return value.hexdigest()


def positive_seconds(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError('watchdog seconds must be finite and positive')
    return value


class Deadline:
    """An absolute budget: polling and subordinate work cannot restart it."""
    def __init__(self, seconds):
        self.until = time.monotonic() + positive_seconds(seconds)

    def expired(self):
        return time.monotonic() >= self.until


class PhaseBudget:
    def __init__(self, seconds):
        self.phase_deadline = time.monotonic() + positive_seconds(seconds)
        self.round_deadline = None
        self.round_number = None

    def round(self, number, seconds):
        self.round_number = number
        self.round_deadline = time.monotonic() + positive_seconds(seconds)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Print the umask and mode of a permission profile for shell scripts.')
    parser.add_argument('profile', choices=PERMISSIONS)
    parser.add_argument('--mode', action='store_true')
    args = parser.parse_args()
    permission = PERMISSIONS[args.profile]
    print(f'{permission.mode:o}' if args.mode else f'umask {permission.umask:03o}; profile_mode={permission.mode:o}')
