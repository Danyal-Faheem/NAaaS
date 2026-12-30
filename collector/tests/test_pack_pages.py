"""Checks for the packed pages. Run in the image: python tests/test_pack_pages.py"""
import gzip
import hashlib
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), 'tools')]
import collector as CL  # noqa: E402
import extract_worker as EW  # noqa: E402
import pack_pages as K  # noqa: E402
import pages as P  # noqa: E402
import stored_pages as SP  # noqa: E402

C = CL.C
DAY = 24 * 3600


def template(seed):
    return ''.join(f'<div class="part-{random.Random(f"{seed}{i}").getrandbits(64):x}">' for i in range(400))


def page_of(n, seed='old', words=60):
    text = random.Random(n)
    return (template(seed) + ' '.join(f'{text.getrandbits(24):x}' for _ in range(words)) + f'</div>{n}').encode()


def no_rest(_seconds):
    pass


class PackTests(unittest.TestCase):
    def setUp(self):
        d = self.dir = tempfile.mkdtemp(dir='/dev/shm' if os.path.isdir('/dev/shm') else None)  # quick to sync
        self.addCleanup(shutil.rmtree, d)
        state = os.path.join(d, 'state')
        for p in (mock.patch.multiple(C, DATA=d, RAW=os.path.join(d, 'raw'), STATE=state, LOGS=os.path.join(d, 'logs'),
                                      META=os.path.join(d, 'meta', 'articles.jsonl'), TEXT=os.path.join(d, 'text', 'articles.jsonl'),
                                      COVERAGE=os.path.join(d, 'coverage'), ROBOTS=os.path.join(d, 'robots'),
                                      USAGE_FILE=os.path.join(state, 'usage.json')),
                  mock.patch.object(K, 'LOG', os.path.join(d, 'logs', 'pack.log')), mock.patch.object(K, 'SETTLE', -1),
                  mock.patch.object(EW, 'LOG', os.path.join(d, 'logs', 'extract.log')),
                  mock.patch.object(K, 'BATCH_FILES', 50), mock.patch.dict(C._LINES, clear=True),
                  mock.patch.dict(P.UNPACKERS, clear=True), mock.patch.object(K, 'UNREADABLE', set())):
            p.start()
            self.addCleanup(p.stop)
        C.ensure_dirs()
        self.usage = CL.USAGE = C.Usage()

    def store(self, pages, source='s', age=2 * DAY):
        """As the collector does. Returns {raw_path: page}."""
        stored = {}
        for page in pages:
            rel = CL.write_raw(source, hashlib.sha1(page).hexdigest(), page)
            os.utime(os.path.join(C.DATA, rel), (time.time() - age,) * 2)
            stored[rel] = page
        return stored

    def round(self, times=1):
        for _ in range(times):
            K.one_round([], no_rest, self.usage)

    def day(self):
        """The rounds after which every old file is gone: one packs, one copies, one proves the safety copy, one deletes."""
        self.round()
        folder = os.path.dirname(P.copy_path('s'))
        for name in os.listdir(folder) if os.path.isdir(folder) else ():
            os.utime(os.path.join(folder, name), (time.time() - DAY,) * 2)
        self.round(3)

    def files(self, source='s'):
        return sorted(os.listdir(os.path.join(C.RAW, source)))

    def log(self):
        path = os.path.join(C.LOGS, 'pack.log')
        with open(path) as f:
            return f.read()

    def readable(self, stored):
        P.UNPACKERS.clear()
        for rel, page in stored.items():
            self.assertEqual(EW.read_raw(rel), page, rel)

    def rows(self, sql, source='s'):
        with closing(P.connect(source)) as conn:
            return conn.execute(sql).fetchall()

    def test_pages_move_into_the_database_and_stay_readable(self):
        stored = self.store([page_of(n) for n in range(130)])
        for there in ((P.db_path('s'),), (P.db_path('s'), P.next_path('s')), (P.db_path('s'), P.copy_path('s'))):
            self.round()
            self.assertEqual(len(self.files()), 130)
            self.assertEqual([p for p in (P.db_path('s'), P.next_path('s'), P.copy_path('s')) if os.path.exists(p)], list(there))
            self.readable(stored)
        self.round()
        self.assertEqual(self.files(), [])
        self.readable(stored)
        for path in there:
            self.assertLess(os.path.getsize(path), sum(len(gzip.compress(p)) for p in stored.values()) / 2)
            with open(path, 'rb') as f:
                self.assertEqual(f.read(20)[18:20], b'\x01\x01')  # not WAL

    def test_both_copies_settle_before_a_file_goes(self):
        self.store([page_of(n) for n in range(110)])

        def at(seconds):
            return mock.patch.object(K.time, 'time', lambda at=time.time() + seconds: at)
        with mock.patch.object(K, 'SETTLE', 600):
            self.round(2)
            self.assertFalse(os.path.exists(P.copy_path('s')))
            with at(700):
                self.round()
            self.assertTrue(os.path.exists(P.next_path('s')))
            with at(100):
                self.round()
            self.assertFalse(os.path.exists(P.copy_path('s')))  # not proven before it has settled
            with at(700):
                self.round()
            self.assertTrue(os.path.exists(P.copy_path('s')))
            for seconds in (0, -5, 100):  # too early, with the clock set back, and still too early
                with at(seconds):
                    self.round()
                self.assertEqual(len(self.files()), 110)
            with at(700):
                self.round()
        self.assertEqual(self.files(), [])

    def test_a_file_goes_only_when_the_safety_copy_has_its_page(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        self.assertEqual(self.files(), [])
        new = self.store([page_of(n) for n in range(100, 130)])
        self.round(3)
        self.assertEqual(self.files(), sorted(os.path.basename(rel) for rel in new))
        self.assertEqual(self.rows('select count(*) from pages'), [(130,)])
        self.day()
        self.assertEqual(self.files(), [])
        self.readable(stored | new)

    def test_a_bad_database_never_replaces_the_safety_copy(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        with open(P.copy_path('s'), 'rb') as f:
            good = f.read()
        new = self.store([page_of(n) for n in range(100, 130)])
        self.round()

        def lose_a_page():
            with closing(P.connect('s')) as conn, conn:
                conn.execute('delete from pages where id=7')

        def change_a_page():
            with closing(P.connect('s')) as conn, conn:
                conn.execute('update pages set body=zeroblob(length(body)) where id=7')

        def damage():
            with open(P.db_path('s'), 'r+b') as f:
                f.seek(3 * 16384)
                f.write(b'x' * 16384 * 9)

        def start_again():
            os.unlink(P.db_path('s'))
            with closing(P.connect_to_write('s')):
                pass
        for harm in (lose_a_page, change_a_page, damage, start_again, lambda: os.unlink(P.db_path('s'))):
            harm()
            os.truncate(K.LOG, 0)
            C._LINES.clear()
            self.day()
            self.assertIn('s FAILED', self.log(), harm)
            with open(P.copy_path('s'), 'rb') as f:
                self.assertEqual(f.read(), good, harm)
            self.assertEqual(len(self.files()), 30, harm)
            self.readable(stored | new)
            SP.main(['restore', 's'])
            os.utime(P.copy_path('s'))  # not due again yet
            self.round()
            self.assertEqual(self.rows('select count(*) from pages'), [(130,)])
        self.day()
        self.assertEqual(self.files(), [])
        self.readable(stored | new)

    def test_a_full_disk_leaves_the_last_safety_copy(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.round()
        with mock.patch.object(K.os, 'replace', side_effect=OSError(28, 'No space left on device')):
            self.round(2)
        self.assertEqual((len(self.files()), os.path.exists(P.copy_path('s'))), (100, False))
        self.day()
        self.assertEqual((self.files(), os.listdir(os.path.dirname(P.copy_path('s')))), ([], ['s.db']))
        self.readable(stored)

    def test_new_pages_and_small_sources_wait(self):
        young = self.store([page_of(n) for n in range(100, 130)], age=DAY - 600)
        few = self.store([page_of(n) for n in range(20)], 'few')
        self.store([page_of(n) for n in range(100)])
        self.day()
        self.assertEqual(self.files(), sorted(os.path.basename(rel) for rel in young))
        self.assertEqual(len(self.files('few')), 20)
        self.assertFalse(os.path.exists(P.db_path('few')))
        self.readable(young | few)

    def test_a_page_fetched_again_is_proven_again(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        self.store([page_of(7)])
        self.assertEqual(len(self.files()), 1)
        self.round()
        self.assertEqual(self.files(), [])
        self.assertEqual(self.rows('select count(*) from pages'), [(100,)])
        self.readable(stored)

    def test_a_file_that_is_not_what_its_name_says_stays_and_is_logged_once(self):
        stored = self.store([page_of(n) for n in range(120)])
        names = [os.path.basename(rel) for rel in stored]
        damaged, other, locked = names[3], names[4], names[5]
        at = {name: os.path.join(C.RAW, 's', name) for name in names}
        with open(at[damaged], 'r+b') as f:
            f.truncate(200)
        with open(at[other], 'wb') as f:
            f.write(gzip.compress(b'another page'))
        for name in (damaged, other):
            os.utime(at[name], (time.time() - 2 * DAY,) * 2)
        real = K.read_file
        with mock.patch.object(K, 'read_file', lambda s, n: real(s, n) if n != locked else open('/nowhere')):
            self.day()
        self.assertEqual(self.files(), sorted((damaged, other, locked)))
        for name in (damaged, other, locked):
            self.assertEqual(self.log().count(name), 1, name)
        self.day()  # it can be read again
        self.assertEqual(self.files(), sorted((damaged, other)))
        with open(at[damaged], 'wb') as f:  # and this one is mended
            f.write(gzip.compress(stored['raw/s/' + damaged]))
        os.utime(at[damaged], (time.time() - 2 * DAY,) * 2)
        self.day()
        self.assertEqual(self.files(), [other])

    def test_a_file_stays_when_its_copy_is_damaged(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.round(3)
        with closing(P.connect('s')) as conn, conn:
            number, body = conn.execute('select id, body from pages limit 1 offset 9').fetchone()
            conn.execute('update pages set body=? where id=?', (body[:-9] + bytes([body[-9] ^ 1]) + body[-8:], number))
        self.round(2)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.log().count('its copy in the database is damaged'), 1)
        self.readable(stored)

    def test_files_stay_when_the_dictionary_is_damaged(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.round()
        with closing(P.connect('s')) as conn, conn:
            conn.execute('update dictionaries set sha1=?', (b'0' * 20,))
        self.round(3)
        self.assertEqual(len(self.files()), 100)
        self.readable(stored)

    def test_a_damaged_database_stops_no_other_source(self):
        one, two = self.store([page_of(n) for n in range(100)], 'a'), self.store([page_of(n) for n in range(100)], 'b')
        os.makedirs(os.path.dirname(P.db_path('a')))
        with open(P.db_path('a'), 'wb') as f:
            f.write(b'not a database' * 999)
        self.day()
        self.assertEqual((len(self.files('a')), self.files('b')), (100, []))
        self.readable(one | two)

    def test_a_full_disk_costs_nothing(self):
        stored = self.store([page_of(n, words=999) for n in range(100)])
        connect = P.connect

        def small(*args):
            conn = connect(*args)
            conn.execute('pragma max_page_count=5')
            return conn
        with mock.patch.object(P, 'connect', small):
            self.round(3)
        self.assertIn('full', self.log())
        self.readable(stored)
        self.day()
        self.assertEqual(self.files(), [])
        self.readable(stored)

    def test_a_new_dictionary_only_when_pages_come_out_larger(self):
        with mock.patch.multiple(K, DICT_BYTES=200_000, RECENT=60, TESTED=30):
            stored = self.store([page_of(n) for n in range(150)])
            self.round(2)
            stored |= self.store([page_of(n) for n in range(150, 250)])
            self.round(2)
            self.assertEqual(self.rows('select count(*) from dictionaries'), [(1,)])
            stored |= self.store([page_of(n, 'new') for n in range(300, 420)])
            self.round(2)
            self.assertEqual(self.rows('select count(*) from dictionaries'), [(2,)])
            stored |= self.store([page_of(n, 'new') for n in range(420, 520)])
            self.round(2)
        self.assertEqual(self.rows('select count(*) from dictionaries'), [(2,)])
        first, last = [s for s, in self.rows('select avg(1.0 * length(body) / size) from pages where size > 0 group by dictionary')]
        self.assertLess(last, first)
        self.readable(stored)

    def test_the_first_dictionary_knows_pages_that_are_too_new_to_be_packed(self):
        old = self.store([page_of(n) for n in range(110)])
        self.store([page_of(n, 'new') for n in range(200, 500)], age=60)
        self.round()
        with closing(P.connect('s')) as conn:
            dictionary = P.dictionary(conn, 1)
            self.assertEqual(conn.execute('select count(*) from pages').fetchone(), (len(old),))
        for seed in ('old', 'new'):
            self.assertIn(template(seed).encode(), dictionary)

    def test_a_few_pages_with_pictures_bring_no_new_dictionary(self):
        with mock.patch.multiple(K, RECENT=60, TESTED=30):
            self.store([page_of(n) for n in range(120)])
            self.round()
            before = self.rows('select first_share from dictionaries')
            self.store([page_of(n) for n in range(120, 170)] + [random.Random(n).randbytes(30000) for n in range(10)])
            self.round(3)
            self.assertEqual(self.rows('select count(*) from pages'), [(180,)])
        self.assertEqual(self.rows('select first_share from dictionaries'), before)

    def test_no_new_dictionary_when_it_would_not_help(self):
        with mock.patch.multiple(K, RECENT=60, TESTED=30):
            self.store([page_of(n) for n in range(120)])
            self.round()
            noise = self.store([random.Random(n).randbytes(3000) for n in range(100)])
            self.round(3)
            before = self.rows('select first_share from dictionaries')
            self.store([random.Random(n).randbytes(3000) for n in range(100, 200)])
            self.round()
        self.assertEqual(self.rows('select first_share from dictionaries'), before)  # asked once, not after every batch
        self.assertEqual(len(before), 1)
        self.readable(noise)

    def test_large_and_empty_pages(self):
        large = random.Random(1).randbytes(12 * 2 ** 20) + page_of(1) * 60  # over the window
        stored = self.store([page_of(n) for n in range(100)] + [large, b''])
        self.day()
        self.assertEqual(self.files(), [])
        self.readable(stored)

    def test_the_counter_holds_what_is_there(self):
        self.usage.set(C.walk_size(C.DATA))
        self.store([page_of(n) for n in range(120)])
        for _ in range(4):
            self.round()
            self.assertAlmostEqual(self.usage.total(), C.walk_size(C.DATA), delta=2000)  # the packer's log isn't counted

    def test_what_can_not_be_read_writes_no_line_that_would_delete_an_article(self):
        name = 'raw/s/' + '0' * 40 + '.html.gz'
        self.assertRaises(FileNotFoundError, P.read_raw, name)
        self.store([page_of(n) for n in range(100)])
        self.round(2)
        self.assertRaises(FileNotFoundError, P.read_raw, name)
        self.assertRaises(FileNotFoundError, P.read_raw, 'raw/s/story.html.gz')
        with open(P.db_path('s'), 'r+b') as f:
            f.write(b'0' * 100)
        self.assertRaises(OSError, P.read_raw, name)
        self.assertEqual(EW.process_row({'source': 's', 'raw_path': name}, None, mock.MagicMock()), (None, None))

    def test_a_packed_page_helps_when_its_file_is_damaged(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.round()
        for rel, data in zip(stored, (gzip.compress(stored[next(iter(stored))])[:50], b'', gzip.compress(b'another page'))):
            with open(os.path.join(C.DATA, rel), 'wb') as f:
                f.write(data)
        self.readable(stored)

    def test_the_tool_checks_and_goes_back_to_files(self):
        stored = self.store([page_of(n) for n in range(100)]) | self.store([page_of(1)], 'few')
        with open(C.META, 'w') as f:
            f.writelines(json.dumps({'source': rel.split('/')[1], 'outcome': 'stored', 'sha1_raw': os.path.basename(rel)[:40]}) + '\n'
                         for rel in stored)
            f.write('{"source": "s", "outc')
        self.day()
        SP.main(['check'])
        SP.main(['unpack'])
        shutil.rmtree(os.path.dirname(P.db_path('s')))
        shutil.rmtree(os.path.dirname(P.copy_path('s')))
        self.assertEqual(len(self.files()), 100)
        self.readable(stored)
        for rel in stored:  # a day later
            os.utime(os.path.join(C.DATA, rel), (time.time() - 2 * DAY,) * 2)
        self.round()
        with closing(P.connect('s')) as conn, conn:
            conn.execute('update pages set body=zeroblob(9) where id=3')
        self.assertRaises(SystemExit, SP.main, ['check'])

    def test_the_tool_finds_pages_that_are_gone(self):
        stored = self.store([page_of(n) for n in range(100)])
        with open(C.META, 'w') as f:
            f.writelines(json.dumps({'source': 's', 'outcome': 'stored', 'sha1_raw': os.path.basename(rel)[:40]}) + '\n' for rel in stored)
        self.round(3)
        SP.main(['check'])
        self.round()
        with closing(P.connect('s')) as conn, conn:
            conn.execute('delete from pages where id=7')
        for step in ('check', 'unpack'):
            self.assertRaises(SystemExit, SP.main, [step])

    def test_a_power_cut_right_after_a_new_copy_leaves_the_last_one(self):
        """Until the new copy has settled, the last one stays, whatever else is written."""
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        with open(P.copy_path('s'), 'rb') as f:
            good = f.read()
        os.utime(P.copy_path('s'), (time.time() - DAY,) * 2)
        with mock.patch.object(K, 'SETTLE', 600):
            os.utime(P.db_path('s'), (time.time() - 700,) * 2)
            self.round(3)  # the container starts again and again
        with open(P.copy_path('s'), 'rb') as f:
            self.assertEqual(f.read(), good)
        for path in (P.next_path('s'), P.db_path('s')):  # both cut short
            with open(path, 'r+b') as f:
                f.truncate(40000)
        os.utime(P.next_path('s'), (time.time() - 700,) * 2)
        self.round(2)
        self.assertIn('NEW COPY NOT GOOD', self.log())
        self.readable(stored)

    def test_the_tool_goes_over_sources_that_are_not_listed(self):
        stored = self.store([page_of(n) for n in range(100)]) | self.store([page_of(n) for n in range(200, 300)], 'b')
        self.day()
        self.assertRaises(SystemExit, SP.main, ['unpack'])  # no list at all
        with open(C.META, 'w') as f:
            f.writelines(json.dumps({'source': 's', 'outcome': 'stored', 'sha1_raw': os.path.basename(rel)[:40]}) + '\n'
                         for rel in stored if '/s/' in rel)
        SP.main(['unpack'])
        self.assertEqual((len(self.files()), len(self.files('b'))), (100, 100))

    def test_restore_refuses_a_damaged_copy(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        with closing(sqlite3.connect(P.copy_path('s'))) as conn, conn:
            conn.execute('update pages set body=zeroblob(length(body)) where id=7')
        self.assertRaises(SystemExit, SP.main, ['restore', 's'])
        self.assertEqual(os.listdir(os.path.dirname(P.db_path('s'))).count('s.db'), 1)
        self.readable(stored)

    def test_the_log_says_which_of_the_two_is_damaged(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.day()
        with open(P.copy_path('s'), 'r+b') as f:
            f.write(b'x' * 100)
        self.day()
        self.assertIn('THE SAFETY COPY IS DAMAGED', self.log())
        self.readable(stored)
        os.unlink(P.copy_path('s'))
        stored |= self.store([page_of(n) for n in range(100, 110)])
        self.day()
        self.assertEqual(len(self.files()), 10)  # packed after that copy was made, so they wait for the next one
        self.day()
        self.assertEqual(self.files(), [])
        self.readable(stored)

    def test_nothing_ends_the_round_for_the_other_sources(self):
        one, two = self.store([page_of(n) for n in range(100)], 'a'), self.store([page_of(n) for n in range(100)], 'b')
        real = K.pack_source
        with mock.patch.object(K, 'pack_source', lambda s, *a: real(s, *a) if s == 'b' else [][1]):
            self.day()
        self.assertEqual((len(self.files('a')), self.files('b')), (100, []))
        self.assertIn('a FAILED IndexError', self.log())
        self.readable(one | two)

    def test_a_damaged_size_asks_for_no_memory(self):
        stored = self.store([page_of(n) for n in range(100)])
        self.round()
        with closing(P.connect('s')) as conn:
            body, sha1 = conn.execute('select body, sha1 from pages where id=5').fetchone()
            for bit in range(96):
                other = bytearray(body)
                other[bit // 8] ^= 1 << bit % 8
                with conn:
                    conn.execute('update pages set body=? where id=5', (bytes(other),))
                try:
                    P.fetch(conn, sha1.hex(), {})
                except P.zstandard.ZstdError:
                    pass
        self.readable(stored)

    def test_a_source_without_new_files_is_still_proven(self):
        self.store([page_of(n) for n in range(100)])
        self.day()
        self.assertEqual(self.files(), [])
        with closing(P.connect('s')) as conn, conn:
            conn.execute('update pages set body=zeroblob(length(body)) where id=7')
        self.day()
        self.assertIn('s FAILED', self.log())

    def test_a_copy_dated_in_the_future_is_renewed(self):
        self.store([page_of(n) for n in range(100)])
        self.round(3)
        os.utime(P.copy_path('s'), (time.time() + 30 * DAY,) * 2)
        self.round(3)
        self.assertEqual(self.files(), [])

    def test_two_packers_never_run_together(self):
        lock = K.only_one()
        code = 'import pack_pages; pack_pages.main(["--once"])'
        env = dict(os.environ, COLLECTOR_DATA=C.DATA, PYTHONPATH=os.path.dirname(HERE))
        self.assertIn('Another packer', subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True).stderr)
        lock.close()
        self.assertEqual(subprocess.run([sys.executable, '-c', code], env=env).returncode, 0)

    def in_child(self, trace=None):
        """Four rounds in a process of its own. Returns the signal that ended it."""
        pid = os.fork()
        if pid == 0:
            try:
                sys.settrace(trace)
                self.round(4)
            finally:
                os._exit(0)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])

    def test_killed_at_every_line(self):
        """The first and the last time it comes there. Every page must be readable at that moment, and
        the next packer must end the work."""
        ours = {K.__file__, P.__file__}
        stored = self.store([page_of(n, words=3000) for n in range(41)])
        with open(os.path.join(C.RAW, 's', '0' * 40 + '.html.gz'), 'wb') as f:
            f.write(b'damaged')
        os.utime(f.name, (time.time() - 2 * DAY,) * 2)
        start = os.path.join(self.dir, 'start')
        shutil.copytree(C.RAW, start)
        connect = P.connect

        def spilling(*args):
            conn = connect(*args)
            conn.execute('pragma cache_size=1')  # so that the database changes on the disk before the write is committed
            conn.execute('pragma cache_spill=1')
            return conn

        def restore():
            shutil.rmtree(C.RAW)
            for path in (P.db_path('s'), P.copy_path('s')):
                shutil.rmtree(os.path.dirname(path), ignore_errors=True)
            shutil.copytree(start, C.RAW)
            C._LINES.clear()

        def tracer(on_line):
            def trace(frame, event, _arg):
                if frame.f_code.co_filename not in ours:
                    return None
                if event == 'line':
                    on_line((os.path.basename(frame.f_code.co_filename), frame.f_lineno))
                return trace
            return trace

        seen_file = os.path.join(self.dir, 'seen')
        with mock.patch.object(P, 'connect', spilling), mock.patch.multiple(K, BATCH_FILES=25, FEWEST=20), \
                mock.patch.multiple(P, LEVEL=1, WINDOW_LOG=18):  # small and quick
            times = {}

            def count(line):
                times[line] = times.get(line, 0) + 1
                with open(seen_file, 'w') as f:
                    json.dump([[*k, n] for k, n in times.items()], f)
            self.assertEqual(self.in_child(tracer(count)), 0)
            with open(seen_file) as f:
                lines = {(name, line): n for name, line, n in json.load(f)}
            self.assertGreater(len(lines), 100)
            hot = between = 0
            for (line, n) in lines.items():
                for stop in sorted({1, n}):
                    restore()
                    left = [stop]

                    def kill(at):
                        if at == line:
                            left[0] -= 1
                            if left[0] == 0:
                                os.kill(os.getpid(), signal.SIGKILL)
                    self.assertEqual(self.in_child(tracer(kill)), -signal.SIGKILL, (line, stop))
                    journal = P.db_path('s') + '-journal'
                    if os.path.exists(journal):
                        with open(journal, 'rb') as f:
                            hot += f.read(8) == bytes.fromhex('d9d505f920a163d7')
                    between += 1 < len(self.files()) < 42
                    self.readable(stored)
                    if stop == n:
                        self.day()
                        self.day()
                        self.assertEqual(self.files(), ['0' * 40 + '.html.gz'], (line, stop))
                        self.readable(stored)
                        self.assertEqual(self.rows('pragma integrity_check'), [('ok',)])
            self.assertGreater(hot, 0)  # some stopped in the middle of a write that had reached the database
            self.assertGreater(between, 0)  # and some while files were being deleted


if __name__ == '__main__':
    unittest.main(verbosity=2)
