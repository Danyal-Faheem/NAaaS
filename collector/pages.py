"""The pages of each Source in one SQLite file, pages/<source>.db: compressed with zstd against pages of the same Source,
which hold everything its template repeats. The collector writes single files, and pack_pages.py moves them here after a
day, once pages-copy/<source>.db holds them as well."""
import gzip
import hashlib
import os
import sqlite3
import time
import zlib
from contextlib import closing

import zstandard

import common as C

LEVEL, WINDOW_LOG = 12, 23
UNPACKERS_KEPT = 16  # each holds a dictionary of up to 2 MB
UNPACKERS = {}


def db_path(source):
    return os.path.join(C.DATA, 'pages', source + '.db')


def copy_path(source):
    return os.path.join(C.DATA, 'pages-copy', source + '.db')


def next_path(source):
    """A new safety copy, until it has settled and is proven."""
    return copy_path(source) + '.next'


def file_path(source, sha1):
    return os.path.join(C.DATA, 'raw', source, sha1 + '.html.gz')


def digest(data):
    return hashlib.sha1(data).digest()


def connect(source, mode='rw', path=db_path):
    """Read-only for the safety copy alone: after a crash in the middle of a write, the next to open the database has to
    take that write back. No WAL and no mmap: see leave_wal in collector.py."""
    try:
        conn = sqlite3.connect(f'file:{path(source)}?mode={mode}', uri=True, timeout=120)
    except sqlite3.OperationalError:
        if os.path.exists(path(source)):
            raise
        raise FileNotFoundError(f'{source} has no packed pages') from None
    conn.execute('pragma mmap_size=0')
    conn.execute('pragma synchronous=full')
    return conn


def connect_to_write(source):
    folder = os.path.dirname(db_path(source))
    os.makedirs(folder, exist_ok=True)
    conn = connect(source, 'rwc')
    conn.execute('pragma page_size=16384')  # with 4096 the files are a sixth larger
    conn.execute('pragma journal_mode=persist')
    conn.executescript(
        'create table if not exists dictionaries(id integer primary key, sha1 blob not null, first_share real,'
        ' at integer not null, body blob not null);'
        'create table if not exists pages(id integer primary key, sha1 blob not null unique, dictionary integer not null,'
        ' size integer not null, at integer not null, body blob not null);'
        'create table if not exists left_alone(name text primary key, mtime real, size integer, why text);')
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return conn


def zstd_dictionary(data):
    return zstandard.ZstdCompressionDict(data, dict_type=zstandard.DICT_TYPE_RAWCONTENT) if data else None


def compressor(dictionary):
    return zstandard.ZstdCompressor(dict_data=zstd_dictionary(dictionary), compression_params=(
        zstandard.ZstdCompressionParameters.from_level(LEVEL, window_log=WINDOW_LOG, write_checksum=True)))


def dictionary(conn, number):
    sha1, body = conn.execute('select sha1, body from dictionaries where id=?', (number,)).fetchone()
    data = zstandard.ZstdDecompressor().decompress(body)
    if digest(data) != sha1:
        raise zstandard.ZstdError(f'dictionary {number} is damaged')
    return data


def add_dictionary(conn, data, share):
    """`share` is the size of a packed page in parts of its own, as first measured with this dictionary."""
    with conn:
        return conn.execute('insert into dictionaries(sha1, first_share, at, body) values(?, ?, ?, ?)', (
            digest(data), share, int(time.time()), zstandard.ZstdCompressor(level=19).compress(data))).lastrowid


def fetch(conn, sha1, unpackers):
    """The page, or None when it isn't here. Dictionaries are kept in `unpackers`, by their sha1."""
    row = conn.execute('select p.body, p.size, d.id, d.sha1 from pages p left join dictionaries d on d.id = p.dictionary where p.sha1=?',
                       (bytes.fromhex(sha1),)).fetchone()
    if row is None:
        return None
    body, size, number, key = row
    if number is None:
        raise zstandard.ZstdError('its dictionary is missing')
    if key not in unpackers:
        data = dictionary(conn, number)
        while len(unpackers) >= UNPACKERS_KEPT:
            unpackers.pop(next(iter(unpackers)))
        unpackers[key] = zstandard.ZstdDecompressor(dict_data=zstd_dictionary(data))
    if zstandard.frame_content_size(body) != size:  # or a changed bit could ask for all the memory there is
        raise zstandard.ZstdError('its size is damaged')
    page = unpackers[key].decompress(body)
    if digest(page).hex() != sha1:
        raise zstandard.ZstdError('it does not match its sha1')
    return page


def read_raw(raw_path):
    """A stored page by the name that meta/articles.jsonl holds: from its single file, the database or the safety copy."""
    source, name = raw_path.split('/')[-2:]
    try:
        with gzip.open(os.path.join(C.DATA, raw_path), 'rb') as f:
            page = f.read()
        if digest(page).hex() == name.split('.')[0]:
            return page
        broken = OSError(f"{raw_path}: its content doesn't match its name")
    except (OSError, EOFError, zlib.error) as exc:  # not there, cut short, or damaged
        broken = exc
    for mode, path in (('rw', db_path), ('ro', copy_path)):
        try:
            with closing(connect(source, mode, path)) as conn:
                page = fetch(conn, name.split('.')[0], UNPACKERS)
        except (FileNotFoundError, ValueError):  # nothing packed, or a name without a sha1
            continue
        except (sqlite3.Error, zstandard.ZstdError) as exc:
            broken = OSError(f'{raw_path}: {exc}')
            continue
        if page is not None:
            return page
    raise broken
