#!/usr/bin/env python3
"""Moves the pages of the collector from single files into one database per Source (see pages.py). Nothing is fetched.

A file older than a day is copied into the database. The database is copied as a whole twice a day, and that safety copy
is never written to. In a later round the page is read back from both through new connections, and the file is deleted only
if all three hold the same page and it matches the sha1 in its name. So each page is in two files at any moment, whatever
stops this process. It runs beside the collector (entrypoint.sh) when PACK_PAGES is 1. By hand, for some Sources or all,
one round, without the pauses that leave the processor to the others:
  python pack_pages.py --once --fast geo aaj
"""
import fcntl
import gzip
import os
import re
import sqlite3
import statistics
import sys
import time
import traceback
import zlib
from contextlib import closing

import zstandard

import common as C
import pages as P

AGE = 24 * 3600     # a file stays single for this long
SETTLE = 600        # by then the computer has written a file to the disk itself, not only to the disk's own memory
ROUND = 3600        # seconds between two rounds
COPY_EVERY = 12 * 3600  # seconds between two safety copies of a database
FEWEST = 100        # a Source with fewer pages keeps single files
BATCH_FILES, BATCH_BYTES = 256, 32 * 2 ** 20
DICT_BYTES = 2 * 2 ** 20
TESTED = 100        # pages that a new dictionary is measured on
RECENT = 200        # pages that tell whether the dictionary still fits
WORSE = 1.5         # it doesn't when they need this many times the space of the first ones
BETTER = 0.8        # a new one replaces it when it needs at most this part of the space
NAME = re.compile(r'[0-9a-f]{40}\.html\.gz')
LOG = os.path.join(C.LOGS, 'pack.log')
UNREADABLE = set()  # logged already


def log(msg):
    C.log_line(LOG, msg)


class Unfit(Exception):
    """A file that doesn't hold the page of its name."""


def read_file(source, name):
    with open(P.file_path(source, name[:40]), 'rb') as f:
        data = f.read()
    try:
        page = gzip.decompress(data)
    except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
        raise Unfit('it is damaged') from exc
    if P.digest(page).hex() != name[:40]:
        raise Unfit("its content doesn't match its name")
    return page


def leave_alone(conn, source, name, why):
    st = os.stat(P.file_path(source, name[:40]))
    row = (name, st.st_mtime, st.st_size, why)
    if conn.execute('select * from left_alone where name=?', (name,)).fetchone() == row:
        return
    with conn:
        conn.execute('insert or replace into left_alone values(?, ?, ?, ?)', row)
    log(f'{source} LEFT AS A FILE {name}: {why}')


def pages_of(conn, source, names):
    """(name, page) for each file that can be packed."""
    for name in names:
        try:
            yield name, read_file(source, name)
        except Unfit as exc:
            leave_alone(conn, source, name, str(exc))
        except OSError as exc:  # perhaps only for now
            if (source, name) not in UNREADABLE:
                UNREADABLE.add((source, name))
                log(f'{source} CAN NOT READ {name}: {type(exc).__name__}, trying again each round')


def single_files(source):
    """{name: (mtime, size)}. In the order of their sha1, which is a random one: the first of them are of all times and
    sections."""
    found = {}
    with os.scandir(os.path.join(C.RAW, source)) as entries:
        for e in entries:
            if NAME.fullmatch(e.name):
                st = e.stat()
                found[e.name] = (st.st_mtime, st.st_size)
    return dict(sorted(found.items()))


def share(packer, page):
    return len(packer.compress(page)) / max(1, len(page))


def make_dictionary(pages, most):
    """Whole pages one after the other, `most` of them at most, and the usual share, measured on the pages that
    follow them. It is a median: a few pages with pictures inside need fifty times the space of the others."""
    chosen, room, packer, shares = [], DICT_BYTES, None, []
    for page in pages:
        if packer is None:
            if len(page) > DICT_BYTES // 4:
                continue  # pictures inside the page, as a rule
            if len(page) <= room and len(chosen) < most:
                chosen.append(page)
                room -= len(page)
                continue
            packer = P.compressor(b''.join(chosen))
        shares.append(share(packer, page))
        if len(shares) == TESTED:
            break
    return b''.join(chosen), statistics.median(shares) if shares else None


def fitting(conn, source, number):
    """The number of the dictionary to go on with: a new one when the last pages came out clearly larger than the first
    ones did, and a dictionary made of them is clearly better."""
    first, = conn.execute('select first_share from dictionaries where id=?', (number,)).fetchone()
    last = conn.execute('select sha1, 1.0 * length(body) / max(1, size) from pages where dictionary=? order by id desc limit ?',
                        (number, RECENT)).fetchall()
    if len(last) < RECENT or not first or (now := statistics.median(s for _, s in last)) <= WORSE * first:
        return number
    unpackers = {}
    recent = (P.fetch(conn, sha1.hex(), unpackers) for sha1, _ in sorted(last))
    data, new = make_dictionary(recent, RECENT // 2)
    if new is not None and new <= BETTER * now:
        better = P.add_dictionary(conn, data, new)
        log(f'{source} NEW DICTIONARY {better}: pages needed {first:.4f} of their size at first, {now:.4f} lately, {new:.4f} with it')
        return better
    with conn:  # these pages are like this: ask again only when they get worse still
        conn.execute('update dictionaries set first_share=? where id=?', (now, number))
    return number


def pack(conn, source, names, everything, rest, count):
    """Copy the files into the database. Returns how many. The first dictionary is chosen from `everything`, also what is too
    new to be packed: the back-fill goes from day to day, so the oldest files alone are much alike."""
    number = conn.execute('select max(id) from dictionaries').fetchone()[0]
    if number is None:
        data, first = make_dictionary((page for _, page in pages_of(conn, source, everything)), len(everything) // 5)
        number = P.add_dictionary(conn, data, first)
        log(f'{source} FIRST DICTIONARY of {len(data)} bytes: pages need {first or 0:.4f} of their size')
    packer, rows, size, copied = P.compressor(P.dictionary(conn, number)), [], 0, 0
    started = time.time()

    def write():
        nonlocal number, packer, rows, size, copied, started
        with conn:
            conn.executemany('insert or ignore into pages(sha1, dictionary, size, body, at) values(?, ?, ?, ?, ?)',
                             [(*row, int(time.time())) for row in rows])
        count()
        copied += len(rows)
        rows, size = [], 0
        if (fits := fitting(conn, source, number)) != number:
            number, packer = fits, P.compressor(P.dictionary(conn, fits))
        rest(time.time() - started)
        started = time.time()

    for name, page in pages_of(conn, source, names):
        rows.append((bytes.fromhex(name[:40]), number, len(page), packer.compress(page)))
        size += len(page)
        if len(rows) >= BATCH_FILES or size >= BATCH_BYTES:
            write()
    if rows:
        write()
    return copied


def stored_bytes(source):
    return sum(os.path.getsize(p) for p in (P.db_path(source), P.db_path(source) + '-journal', P.copy_path(source), P.next_path(source))
               if os.path.exists(p))


def since(path):
    """Seconds since the file was written. Endless when there is none."""
    return time.time() - os.path.getmtime(path) if os.path.exists(path) else float('inf')


def is_packed(source):
    if os.path.exists(P.db_path(source)):
        return True
    if os.path.exists(P.copy_path(source)):
        raise sqlite3.DatabaseError('THE DATABASE IS GONE, its safety copy is there: tools/stored_pages.py restore')
    return False


def sha1s(conn):
    return {row[0] for row in conn.execute('select sha1 from pages')}


def prove(source, path, rest, last=None):
    """Raises unless every page in this copy can be read and none of the `last` one is missing. Returns how many it holds."""
    started = time.time()
    with closing(P.connect(source, 'ro', path)) as copy:
        if (found := copy.execute('pragma integrity_check(1)').fetchone()[0]) != 'ok':
            raise sqlite3.DatabaseError(f'DAMAGED: {found}')
        held, unpackers = [row[0] for row in copy.execute('select sha1 from pages order by id')], {}
        if last and os.path.exists(last(source)):
            try:
                with closing(P.connect(source, 'ro', last)) as conn:
                    before = sha1s(conn)
            except sqlite3.Error as exc:
                raise sqlite3.DatabaseError(f'THE SAFETY COPY IS DAMAGED: {exc}') from exc
            if gone := before - set(held):
                raise sqlite3.DatabaseError(f'{len(gone)} PAGES ARE GONE')
        for n, sha1 in enumerate(held):
            P.fetch(copy, sha1.hex(), unpackers)
            if n % BATCH_FILES == 0:
                rest(time.time() - started)
                started = time.time()
    return len(held)


def new_copy(source):
    """The whole database once more, beside the last safety copy."""
    new = P.copy_path(source) + '.new'
    os.makedirs(os.path.dirname(new), exist_ok=True)
    try:
        for left in (new, new + '-journal'):
            if os.path.exists(left):
                os.unlink(left)
        with closing(sqlite3.connect(new)) as copy, closing(P.connect(source)) as conn:
            conn.backup(copy, pages=1024)
        with open(new, 'rb') as f:
            os.fsync(f.fileno())
        os.replace(new, P.next_path(source))
    except (OSError, sqlite3.Error):
        if os.path.exists(new):
            os.unlink(new)  # on a full disk it would hold the last free space
        raise


def safety_copy(source, rest):
    """In one round a new copy is written. In a later one, when it is surely on the disk, it is proven there and takes the
    place of the last one, so that a settled and proven copy is there at any moment. Returns the pages in it, or None."""
    waiting = P.next_path(source)
    if not os.path.exists(waiting) or since(waiting) < 0:
        return new_copy(source)
    if since(waiting) < SETTLE:
        return None
    try:
        held = prove(source, P.next_path, rest, last=P.copy_path)
    except (OSError, sqlite3.Error, zstandard.ZstdError):
        os.unlink(waiting)  # the next round writes another one
        log(f'{source} NEW COPY NOT GOOD, its last safety copy stays')
        raise
    os.utime(waiting)  # files go only ten minutes after it took its place
    os.replace(waiting, P.copy_path(source))
    return held


def clear(conn, source, names, rest, usage):
    """Delete the files whose page is proven in the database and in the safety copy. Returns how many."""
    if not SETTLE <= since(P.copy_path(source)) < float('inf'):
        return 0
    with closing(P.connect(source, 'ro', P.copy_path)) as copy:
        held = sha1s(copy)
    names, deleted = [name for name in names if bytes.fromhex(name[:40]) in held], 0
    for at in range(0, len(names), BATCH_FILES):
        started, freed = time.time(), 0
        with closing(P.connect(source)) as fresh, closing(P.connect(source, 'ro', P.copy_path)) as copy:
            unpackers, copy_unpackers = {}, {}
            for name, page in pages_of(conn, source, names[at:at + BATCH_FILES]):
                try:
                    same = P.fetch(fresh, name[:40], unpackers) == page
                except zstandard.ZstdError:
                    same = False
                if not same:
                    leave_alone(conn, source, name, 'its copy in the database is damaged')
                    continue
                if P.fetch(copy, name[:40], copy_unpackers) != page:
                    raise sqlite3.DatabaseError(f'THE SAFETY COPY IS DAMAGED: {name[:40]}')
                path = P.file_path(source, name[:40])
                size = os.path.getsize(path)
                os.unlink(path)
                freed += size
                deleted += 1
        usage.add(-freed)
        rest(time.time() - started)
    return deleted


def pack_source(source, rest, usage):
    packed = is_packed(source)
    everything = single_files(source)
    files = {name: known for name, known in everything.items() if known[0] < time.time() - AGE}
    if not packed and (not files or len(everything) < FEWEST):
        return
    before, counted = time.time(), stored_bytes(source)

    def count():
        nonlocal counted
        now = stored_bytes(source)
        usage.add(now - counted)
        counted = now

    if packed and since(P.db_path(source)) >= SETTLE and not 0 <= since(P.copy_path(source)) < COPY_EVERY:
        held = safety_copy(source, rest)
        count()
        if held is not None:
            log(f'{source} SAFETY COPY of {held} pages, seconds={time.time() - before:.0f}')
        return
    if not files:
        return

    with closing(P.connect_to_write(source)) as conn:
        for name, *known in conn.execute('select name, mtime, size from left_alone').fetchall():
            if files.get(name) == tuple(known):
                del files[name]
        copies = {name: row and row[0] for name in files for row in [conn.execute(
            'select at from pages where sha1=?', (bytes.fromhex(name[:40]),)).fetchone()]}
        settled = [name for name, at in copies.items() if at is not None and before - at >= SETTLE]
        waiting = [name for name, at in copies.items() if at is None]
        deleted = clear(conn, source, settled, rest, usage)
        copied = pack(conn, source, waiting, list(everything), rest, count) if waiting else 0
    count()
    if deleted or copied:
        log(f'{source} copied={copied} deleted={deleted} db_bytes={stored_bytes(source)} seconds={time.time() - before:.0f}')


def one_round(sources, rest, usage):
    for source in sources or sorted(e.name for e in os.scandir(C.RAW) if e.is_dir()):
        try:
            pack_source(source, rest, usage)
        except Exception as exc:  # whatever it is, the files are still there, and the other Sources go on
            log(f'{source} FAILED {type(exc).__name__}: {str(exc)[:200]}')


def only_one():
    """The lock that a packer holds as long as it runs, or None while another one does."""
    lock = open(os.path.join(C.STATE, 'pack.lock'), 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def main(args):
    C.ensure_dirs()
    lock = only_one()
    if lock is None:
        sys.exit('Another packer is running.')
    try:
        with open('/proc/self/oom_score_adj', 'w') as f:
            f.write('1000')  # short of memory, the container stops this process and not the collector
    except OSError:
        pass
    # Its low priority doesn't help the others against the container's own limit, so it rests as long as it works
    rest = (lambda seconds: None) if '--fast' in args else time.sleep
    sources = [a for a in args if not a.startswith('--')]
    log(f'START pack_pages pid={os.getpid()}')
    while True:
        one_round(sources, rest, C.Usage())
        if '--once' in args:
            break
        time.sleep(ROUND)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception:
        log('FATAL pack_pages: ' + traceback.format_exc()[-1500:])
        raise
