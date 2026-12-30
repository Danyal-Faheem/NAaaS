#!/usr/bin/env python3
"""Get stored pages out of pages/<source>.db (see pages.py), or check them.

  python tools/stored_pages.py get raw/geo/<sha1>.html.gz > page.html   (raw_path in meta/articles.jsonl)
  python tools/stored_pages.py check [source ...]    reads every packed page, and looks for stored pages that are gone
  python tools/stored_pages.py restore source ...    makes the last safety copy the database again
  python tools/stored_pages.py unpack [source ...]   writes every packed page as a single file again

Before restore and unpack, start the collector without PACK_PAGES: a running packer would write at the same time. unpack
leaves the databases where they are. Once it ends with "all there", they and their safety copies can be deleted.
"""
import gzip
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing

import zstandard

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common as C  # noqa: E402
import pack_pages as K  # noqa: E402
import pages as P  # noqa: E402


def packed(source, damaged):
    """(sha1, page) for each packed page of a Source. Adds what can't be read to `damaged`."""
    with closing(P.connect(source)) as conn:
        unpackers = {}
        for sha1 in [row[0].hex() for row in conn.execute('select sha1 from pages order by id').fetchall()]:
            try:
                yield sha1, P.fetch(conn, sha1, unpackers)
            except zstandard.ZstdError as exc:
                damaged.append(sha1)
                print(source, sha1, exc)


def listed():
    """{source: the sha1 of each page that meta/articles.jsonl calls stored}"""
    found = {}
    if os.path.exists(C.META):
        with open(C.META, 'rb') as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:  # cut short when the collector was stopped
                    continue
                if row.get('outcome') == 'stored':
                    found.setdefault(row['source'], set()).add(row['sha1_raw'])
    return found


def gone(source, wanted):
    """Files first: the packer deletes one only when its page is in the database."""
    folder = os.path.join(C.RAW, source)
    left = wanted - {name[:40] for name in (os.listdir(folder) if os.path.isdir(folder) else ())}
    if left and K.is_packed(source):
        with closing(P.connect(source)) as conn:
            left -= {sha1.hex() for sha1 in K.sha1s(conn)}
    return sorted(left)


def sound(source, damaged):
    with closing(P.connect(source)) as conn:
        found = [row[0] for row in conn.execute('pragma integrity_check(5)').fetchall()]
    if found != ['ok']:
        damaged.append(source)
        print(source, *found)


def check(source, damaged):
    if not K.is_packed(source):
        return 0
    sound(source, damaged)
    return sum(1 for _ in packed(source, damaged))


def restore(source, damaged):
    """What was there stays beside it, with the time in its name. Pages packed after the safety copy still have their files."""
    path = P.db_path(source)
    K.prove(source, P.copy_path, lambda seconds: None)  # a damaged copy must not take the place of the database
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(P.copy_path(source), path + '.new')
    with open(path + '.new', 'rb') as f:
        os.fsync(f.fileno())
    for old in (path, path + '-journal'):  # this journal must never meet the other database
        if os.path.exists(old):
            os.replace(old, f'{old}.{time.time_ns()}')
    os.replace(path + '.new', path)
    C.Usage().add(os.path.getsize(path))
    return check(source, damaged)


def unpack(source, damaged):
    if not K.is_packed(source):
        return 0
    sound(source, damaged)
    n, usage = 0, C.Usage()
    os.makedirs(os.path.dirname(P.file_path(source, '')), exist_ok=True)
    for sha1, page in packed(source, damaged):
        n += 1
        path = P.file_path(source, sha1)
        try:
            if K.read_file(source, os.path.basename(path)) == page:
                continue
        except (OSError, K.Unfit):
            pass  # not there yet, or damaged
        data = gzip.compress(page, compresslevel=6)
        with open(path + '.tmp', 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + '.tmp', path)
        usage.add(len(data))
        if K.read_file(source, os.path.basename(path)) != page:
            damaged.append(sha1)
            print(source, sha1, 'the new file differs')
    return n


def everywhere(stored):
    """Each Source that is listed, has files or has a database: the list alone could be incomplete."""
    found = set(stored)
    for folder, end in ((C.RAW, ''), (os.path.dirname(P.db_path('')), '.db'), (os.path.dirname(P.copy_path('')), '.db')):
        if os.path.isdir(folder):
            found |= {name.removesuffix('.db') for name in os.listdir(folder) if name.endswith(end) and not name.startswith('.')}
    return sorted(found)


def main(args):
    if len(args) == 2 and args[0] == 'get':
        sys.stdout.buffer.write(P.read_raw(args[1]))
        return
    steps = {'check': check, 'restore': restore, 'unpack': unpack}
    if not args or args[0] not in steps or args == ['restore']:
        sys.exit(__doc__)
    lock = True if args[0] == 'check' else K.only_one()
    if lock is None:
        sys.exit('The packer is running. Start the collector without PACK_PAGES first.')
    damaged, stored = [], listed()
    if not stored and args[0] != 'restore':
        sys.exit('meta/articles.jsonl lists no stored page, so nobody can say what should be there.')
    for source in args[1:] or everywhere(stored):
        try:
            print(source, steps[args[0]](source, damaged), flush=True)
            for sha1 in gone(source, stored.get(source, set())):
                damaged.append(sha1)
                print(source, sha1, 'IS GONE')
        except (OSError, sqlite3.DatabaseError, zstandard.ZstdError) as exc:
            damaged.append(source)
            print(source, exc)
    if damaged:
        sys.exit(f'{len(damaged)} damaged')
    print('all there' if not args[1:] else f'all there, but only of {", ".join(args[1:])}')


if __name__ == '__main__':
    main(sys.argv[1:])
