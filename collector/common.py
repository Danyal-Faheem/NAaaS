"""Shared settings, paths, disk guard and the shared data-usage counter for the collector."""
import fcntl
import json
import os
import re
import threading
import time

from datetime import datetime, timezone

DATA = os.environ.get('COLLECTOR_DATA', '/data')
GIB = 1024 ** 3
POLL_SECONDS = int(float(os.environ.get('POLL_MINUTES', '30')) * 60)
BACKFILL_DAYS = int(os.environ.get('BACKFILL_DAYS', '365'))
HOLD = {k for k in os.environ.get('HOLD_SOURCES', '').split(',') if k}  # Sources to send nothing to
CAP = int(float(os.environ.get('DATA_CAP_GIB', '6')) * GIB)          # hard cap, all collector data
ARCHIVE_STOP = int(float(os.environ.get('ARCHIVE_STOP_GIB', '5')) * GIB)  # back-fill stops here
FLOOR = int(float(os.environ.get('FREE_FLOOR_GIB', '20')) * GIB)      # Mac free space floor: pause all
ARCHIVE_MAX = int(os.environ.get('ARCHIVE_MAX_PER_SOURCE', '20000'))  # back-fill articles per Source

STATE = os.path.join(DATA, 'state')
RAW = os.path.join(DATA, 'raw')
META = os.path.join(DATA, 'meta', 'articles.jsonl')
TEXT = os.path.join(DATA, 'text', 'articles.jsonl')
COVERAGE = os.path.join(DATA, 'coverage')
LOGS = os.path.join(DATA, 'logs')
ROBOTS = os.path.join(DATA, 'robots')
STATUS = os.path.join(DATA, 'status.json')
USAGE_FILE = os.path.join(STATE, 'usage.json')
EXTRACT_OFFSET = os.path.join(STATE, 'extract_offset.json')


def ensure_dirs():
    for d in (STATE, RAW, os.path.dirname(META), os.path.dirname(TEXT), COVERAGE, LOGS, ROBOTS):
        os.makedirs(d, exist_ok=True)


def utcnow_iso():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def free_bytes():
    st = os.statvfs(DATA)
    return st.f_bavail * st.f_frsize


def walk_size(root):
    total = 0
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


class Usage:
    """Bytes written by the collector and the extraction worker. Shared file, updated under flock."""

    def __init__(self):
        self.lock_path = USAGE_FILE + '.lock'

    def _locked(self, fn):
        with open(self.lock_path, 'a') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                total = 0
                if os.path.exists(USAGE_FILE):
                    try:
                        with open(USAGE_FILE) as f:
                            total = int(json.load(f)['total'])
                    except (ValueError, KeyError, json.JSONDecodeError):
                        total = 0
                new = fn(total)
                tmp = USAGE_FILE + '.tmp'
                with open(tmp, 'w') as f:
                    json.dump({'total': new, 'updated_utc': utcnow_iso()}, f)
                os.replace(tmp, USAGE_FILE)
                return new
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)

    def add(self, n):
        return self._locked(lambda t: t + n)

    def set(self, total):
        return self._locked(lambda t: total)

    def total(self):
        return self._locked(lambda t: t)


def guard(usage, kind):
    """Return (allowed, reason). reason is 'free_floor', 'data_cap' or 'archive_stop' when refused."""
    free = free_bytes()
    used = usage.total()
    if free < FLOOR:
        return False, 'free_floor'
    if used >= CAP:
        return False, 'data_cap'
    if kind == 'archive' and used >= ARCHIVE_STOP:
        return False, 'archive_stop'
    return True, None


def gib(n):
    return round(n / GIB, 3)


class Lines:
    """Adds lines to a file that only this process writes.

    On the folder shared with the Mac, the end of a file as the system tells it can be out of date for a moment. A file
    opened anew for every line, or in append mode, then writes over its last lines. So it stays open and its end is
    counted here."""

    def __init__(self, path):
        self.lock = threading.Lock()
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        self.end = os.fstat(self.fd).st_size
        if self.end and os.pread(self.fd, 1, self.end - 1) != b'\n':
            self.add(b'\n')  # the last run ended in the middle of a line

    def add(self, data):
        with self.lock:
            at = self.end
            while data:
                n = os.pwrite(self.fd, data, at)
                at, data = at + n, data[n:]
            self.end = at  # not reached when the disk is full: the next line then replaces the half one


_LINES, _LINES_LOCK = {}, threading.Lock()


def add_lines(path, data, to_disk=False):
    """With `to_disk` it returns only once the lines would outlast a power cut."""
    with _LINES_LOCK:
        if path not in _LINES:
            _LINES[path] = Lines(path)
    _LINES[path].add(data)
    if to_disk:
        os.fsync(_LINES[path].fd)


def log_line(path, msg):
    line = f'{utcnow_iso()} {msg}\n'
    add_lines(path, line.encode('utf-8', 'replace'))
    return line
