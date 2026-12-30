"""Checks for the day-quota archive plan. Run in the image: python tests/test_archive_plan.py"""
import contextlib
import gzip
import io
import hashlib
import json
import os
import random
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
WAIT = time.sleep  # the tests take the collector's away
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), 'tools')]
import archive_plan as AP  # noqa: E402
import check_requests as CR  # noqa: E402
import collector as CL  # noqa: E402
import discover as D  # noqa: E402
import extract_worker as EW  # noqa: E402
import extract as X  # noqa: E402
import gates as G  # noqa: E402
import polite as P  # noqa: E402
import reextract as RE  # noqa: E402
import reopen_archive as RA  # noqa: E402
import routes as R  # noqa: E402
import sources as S  # noqa: E402


class Cand:
    def __init__(self, url, ts):
        self.url, self.ts = url, ts
        self.hint_source, self.hint_raw, self.lastmod, self.title = 'listing', None, None, None


def pkt_noon(day):
    y, m, d = map(int, day.split('-'))
    return datetime(y, m, d, 12, tzinfo=X.PKT)


def conn():
    c = sqlite3.connect(':memory:')
    AP.ensure(c)
    return c


def cands_for(day, n, tag):
    return [Cand(f'https://ex.test/{tag}/{day}/{i}', pkt_noon(day) + timedelta(minutes=i)) for i in range(n)]


class ArchivePlanTests(unittest.TestCase):
    def test_the_newest_month_comes_first(self):
        c, months = conn(), []
        for day in ('2025-12-31', '2026-01-01', '2026-10-31', '2026-11-01', '2026-11-30'):
            AP.add_candidates(c, cands_for(day, 2, 't'))
        AP.finalize(c, 'tribune')
        while row := AP.next_row(c):
            AP.mark(c, row[0], 'done')
            months.append(row[1][:7])
        self.assertEqual(months, ['2026-11'] * 4 + ['2026-10'] * 2 + ['2026-01'] * 2 + ['2025-12'] * 2)

    def test_days_on_the_map_come_first_in_new_and_existing_plans(self):
        c = conn()
        AP.add_candidates(c, cands_for('2026-05-01', 3, 't') + cands_for('2026-12-14', 1, 't') + cands_for('2026-12-20', 2, 't'))
        AP.finalize(c, 'tribune')
        self.assertEqual(AP.next_row(c)[1], '2026-12-14')
        AP.FIRST_SINCE = '2026-12-15'
        try:
            AP.ensure(c)
            self.assertEqual(AP.next_row(c)[1], '2026-12-20')
            AP.finalize(c, 'tribune')
            self.assertEqual([day for day, in c.execute('select day from plan group by day order by phase')],
                             ['2026-12-20', '2026-12-14', '2026-05-01'])
        finally:
            AP.FIRST_SINCE = ''

    def test_chosen_months_come_first_in_new_and_existing_plans(self):
        c = conn()
        AP.add_candidates(c, cands_for('2026-05-01', 2, 't') + cands_for('2026-06-30', 2, 't') + cands_for('2026-12-01', 1, 't'))
        AP.finalize(c, 'khabrain')
        AP.FIRST_MONTHS = ('2026-06',)
        try:
            AP.ensure(c)
            self.assertEqual(AP.next_row(c)[1], '2026-06-30')
            AP.finalize(c, 'khabrain')
            in_order = 'select day from plan group by day order by phase'
            self.assertEqual([day for day, in c.execute(in_order)], ['2026-06-30', '2026-12-01', '2026-05-01'])
            AP.FIRST_MONTHS_FOR = ('khabrain',)  # and in another Source's plan, made when they were first for all, no longer
            AP.ensure(c, 'khabrain')
            self.assertEqual(AP.next_row(c)[1], '2026-06-30')
            AP.ensure(c, 'qudrat')
            self.assertEqual([day for day, in c.execute(in_order)], ['2026-12-01', '2026-06-30', '2026-05-01'])
        finally:
            AP.FIRST_MONTHS, AP.FIRST_MONTHS_FOR = (), ()

    def test_map_days_go_before_the_chosen_months_also_in_a_plan_made_with_them_level(self):
        c = conn()
        AP.add_candidates(c, cands_for('2026-06-30', 2, 't') + cands_for('2026-12-20', 2, 't'))
        AP.finalize(c, 'khabrain')
        c.execute('update plan set phase=-1')  # as the live plans are: map days and chosen months in one phase
        AP.FIRST_SINCE, AP.FIRST_MONTHS = '2026-12-15', ('2026-06',)
        try:
            AP.ensure(c)
            AP.ensure(c)  # a second start must not move anything back
            self.assertEqual(dict(c.execute('select day, phase from plan group by day')),
                             {'2026-06-30': -1, '2026-12-20': -2})
            self.assertEqual(AP.next_row(c)[1], '2026-12-20')
        finally:
            AP.FIRST_SINCE, AP.FIRST_MONTHS = '', ()

    def test_status_says_how_much_of_each_day_is_still_to_fetch(self):
        with tempfile.TemporaryDirectory() as d:
            state, CL.C.STATE, AP.DAYS_SINCE = CL.C.STATE, d, '2026-12-15'
            try:
                db = CL.SourceDB('s')
                today_ = datetime.now(X.PKT).date().isoformat()
                AP.add_candidates(db.conn, cands_for('2026-12-14', 1, 'a') + cands_for('2026-12-20', 7, 'a')
                                  + cands_for(today_, 1, 'a'))
                url = 'https://ex.test/a/2026-12-20/{}'.format
                AP.mark(db.conn, url(0), 'done')                      # fetched by the back-fill
                db.mark(url(0), 'stored')
                db.mark(url(1), 'stored')                             # fetched by a poll, still pending in the plan
                db.mark(url(2), 'duplicate_canonical')
                db.mark(url(3), 'robots_disallowed')
                db.mark(url(4), 'retry')                              # still to fetch, as are 5 and 6
                AP.add_candidates(db.conn, [Cand('https://ex.test/slash/', pkt_noon('2026-12-21'))])
                db.mark('https://ex.test/slash', 'stored')            # the same address without its slash
                self.assertEqual(CL.read_summary('s', True)['archive_days'],
                                 {'2026-12-20': [7, 3], '2026-12-21': [1, 0]})
                self.assertNotIn('archive_days', CL.read_summary('s'))
                state_now = lambda: CL.read_summary('s', True)['archive_state']  # noqa: E731
                self.assertEqual(state_now(), 'reading')              # its index wasn't read yet
                db.set('units_built', '1')
                db.add_units([{'day': '2026-12-20'}, {'day': '2026-12-14'}])
                self.assertEqual(state_now(), 'reading')
                db.mark_unit(1, 'done')
                self.assertEqual(state_now(), 'whole')                # what is left is from before the days on the map
                db.mark_unit(1, 'failed')
                self.assertEqual(state_now(), 'failed')
                db.mark_unit(1, 'done')
                db.add_units([{'url': 'https://ex.test/sitemap-1.xml'}])
                self.assertEqual(state_now(), 'reading')              # a sitemap doesn't say which days it holds
                AP.DAYS_SINCE = ''
                self.assertNotIn('archive_days', CL.read_summary('s', True))
                db.conn.close()
            finally:
                CL.C.STATE, AP.DAYS_SINCE = state, ''

    def test_pages_we_gave_up_on_are_still_to_fetch(self):
        c = conn()
        c.execute('create table seen(url text primary key, status text)')
        AP.add_candidates(c, cands_for('2026-12-20', 10, 'g'))
        url = 'https://ex.test/g/2026-12-20/{}'.format
        for i, (plan, seen) in enumerate((('done', 'stored'), ('seen', 'stored'), ('done', 'error_final'), ('failed', 'retry'),
                                          ('exception', 'exception'), ('challenge', 'challenge'), ('done', 'http_403'),
                                          ('quota_full', None), ('done', 'gone'), ('done', 'out_of_window'))):
            AP.mark(c, url(i), plan)
            if seen:
                c.execute('insert into seen values(?, ?)', (url(i), seen))
        self.assertEqual(AP.days_left(c, '2026-12-15', '2026-12-21'), {'2026-12-20': [10, 6]})

    def test_reopening_is_refused_while_the_collector_runs(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, 'coverage'))
            RA.DATA = d
            self.assertFalse(RA.running())
            for minutes, want in ((1, True), (30, False)):
                ts = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')
                with open(os.path.join(d, 'coverage', 'heartbeat.jsonl'), 'a') as f:
                    f.write(json.dumps({'ts_utc': ts}) + '\n')
                self.assertEqual(RA.running(), want)

    def test_ranks_are_a_permutation_per_day_and_deterministic(self):
        def build():
            c = conn()
            AP.add_candidates(c, cands_for('2026-03-05', 20, 'a') + cands_for('2026-03-06', 5, 'a'))
            AP.finalize(c, 'app')
            return sorted(c.execute('select day, rank, url from plan'))
        first, second = build(), build()
        self.assertEqual(first, second)
        for day, n in (('2026-03-05', 20), ('2026-03-06', 5)):
            ranks = sorted(r for d, r, _ in first if d == day)
            self.assertEqual(ranks, list(range(n)))

    def test_order_is_round_robin_over_the_days_of_a_month(self):
        c = conn()
        AP.add_candidates(c, cands_for('2026-02-01', 5, 'x') + cands_for('2026-02-02', 3, 'x'))
        AP.finalize(c, 'bol')
        order = []
        while True:
            row = AP.next_row(c)
            if row is None:
                break
            url, day, _ = row
            order.append(day)
            AP.mark(c, url, 'done')
        self.assertEqual(order, ['2026-02-01', '2026-02-02'] * 3 + ['2026-02-01'] * 2)

    def test_daycount_init_counts_only_stored_rows_of_this_source(self):
        rows = [
            {'source': 'tribune', 'outcome': 'stored', 'day_pkt': '2026-02-01'},
            {'source': 'tribune', 'outcome': 'stored', 'day_pkt': '2026-02-01'},
            {'source': 'tribune', 'outcome': 'stored', 'day_pkt': None},
            {'source': 'tribune', 'outcome': 'out_of_window', 'day_pkt': '2026-02-01'},
            {'source': 'app', 'outcome': 'stored', 'day_pkt': '2026-02-01'},
            {'source': 'tribune', 'outcome': 'stored', 'day_pkt': '2026-02-03'},
        ]
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False) as f:
            for r in rows:
                f.write(json.dumps(r) + '\n')
            path = f.name
        try:
            c = conn()
            total = AP.init_daycount(c, 'tribune', meta_path=path)
            self.assertEqual(total, 3)
            self.assertEqual(AP.day_count(c, '2026-02-01'), 2)
            self.assertEqual(AP.day_count(c, '2026-02-03'), 1)
            AP.bump_day(c, '2026-02-01')
            AP.bump_day(c, None)
            self.assertEqual(AP.day_count(c, '2026-02-01'), 3)
            self.assertEqual(AP.day_count(c, '2026-09-09'), 0)
        finally:
            os.unlink(path)

    def test_reopen_brings_back_rows_skipped_for_a_full_day_and_rows_given_up(self):
        with tempfile.TemporaryDirectory() as d:
            state, CL.C.STATE = CL.C.STATE, d
            try:
                db = CL.SourceDB('s')
            finally:
                CL.C.STATE = state
            c = db.conn
            # as the collector leaves them: (plan, seen, brought back). The third failed fetch gives 'done' and 'error_final'
            rows = (('done', 'stored', False), ('quota_full', None, True), ('seen', 'stored', False), ('challenge', 'challenge', False),
                    ('done', 'error_final', True), ('failed', 'retry', True), ('exception', 'exception', True), ('done', 'http_403', False))
            AP.add_candidates(c, [Cand(f'https://ex.test/q/{i}/', pkt_noon('2026-02-01')) for i in range(len(rows))])
            AP.finalize(c, 'tribune')
            for i, (plan, seen, _back) in enumerate(rows):
                c.execute('update plan set status=?, attempts=3 where url=?', (plan, f'https://ex.test/q/{i}/'))
                if seen:
                    c.execute('insert into seen(url, status, attempts) values(?, ?, 3)', (f'https://ex.test/q/{i}', seen))
            c.execute("insert into units values(1, '{}', 'failed')")
            for k, v in (('archive_done', '1'), ('units_built', '1'), ('plan_built', '1'), ('unit_try:3', '3'),
                         ('archive_stored', '20000'), ('gap_floor', '30')):
                db.set(k, v)
            back = sum(r[2] for r in rows)
            self.assertEqual(RA.reopen(c), (back, back))
            for i, (plan, seen, wanted) in enumerate(rows):
                got = c.execute('select status, attempts from plan where url=?', (f'https://ex.test/q/{i}/',)).fetchone()
                self.assertEqual(got, ('pending', 0) if wanted else (plan, 3), rows[i])
                self.assertEqual(db.status(f'https://ex.test/q/{i}'), None if wanted else seen, rows[i])
            self.assertEqual({k for (k,) in c.execute('select k from kv')}, {'archive_stored', 'gap_floor'})
            self.assertEqual(c.execute('select count(*) from units').fetchone()[0], 0)
            c.close()

    def test_children_route_keeps_only_the_newest(self):
        index = ''.join(f'<sitemap><loc>https://ex.test/post-sitemap{i}.xml</loc></sitemap>' for i in range(1, 6))

        class H:
            host, mode = 'ex.test', 'archive'

            def get(self, url, **_kw):
                return type('R', (), dict(status=200, body=b'x', err=None, text=index))
        route = ('children', '/sitemap.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 2)
        units = R.enumerate_archive(H(), route, datetime(2026, 1, 1, tzinfo=timezone.utc), [])
        self.assertEqual([u['url'][-5] for u in units], ['5', '4'])

    def test_requeue_moves_row_to_back_then_gives_up(self):
        c = conn()
        AP.add_candidates(c, cands_for('2026-04-04', 2, 'r'))
        AP.finalize(c, 'bol')
        url, rank0 = c.execute("select url, rank from plan where rank=0").fetchone()
        self.assertEqual(AP.requeue(c, url), 1)
        self.assertGreater(c.execute('select rank from plan where url=?', (url,)).fetchone()[0], rank0 + 1000)
        self.assertEqual(AP.next_row(c)[0] != url, True)  # the other row is picked first
        self.assertEqual(AP.requeue(c, url), 2)
        self.assertEqual(AP.requeue(c, url), 3)
        self.assertEqual(c.execute('select status from plan where url=?', (url,)).fetchone()[0], 'failed')

    def test_migration_adds_attempts_to_the_live_schema(self):
        c = sqlite3.connect(':memory:')
        c.execute("create table plan(url text primary key, day text not null, phase integer not null default 1,"
                  " rank integer not null default 0, cand text not null, status text not null default 'pending')")
        AP.ensure(c)
        cols = {r[1] for r in c.execute('pragma table_info(plan)')}
        self.assertIn('attempts', cols)

    def test_daycount_counts_a_repeated_article_once(self):
        row = {'source': 'bol', 'outcome': 'stored', 'day_pkt': '2026-02-01', 'url_requested': 'https://x.test/a'}
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False) as f:
            for r in (row, dict(row), dict(row, url_requested='https://x.test/b')):
                f.write(json.dumps(r) + '\n')
            path = f.name
        try:
            c = conn()
            self.assertEqual(AP.init_daycount(c, 'bol', meta_path=path), 2)
            self.assertEqual(AP.day_count(c, '2026-02-01'), 2)
        finally:
            os.unlink(path)


class FakeHost:
    host, mode = 'ex.test', 'poll'

    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url, **_kw):
        self.asked.append(url)
        text = self.pages.get(url)
        return type('R', (), dict(status=200 if text is not None else 404, body=b'x', err=None, text=text))


class SharedHostTests(unittest.TestCase):
    def test_two_sources_on_one_host_keep_the_gap_between_them(self):
        P.SITES.clear()
        slept = []
        one, two = (P.Host('shared.test', {}, lambda d: None) for _ in range(2))
        for h in (one, two):
            h.kv = type('KV', (dict,), {'set': dict.__setitem__})()
            h.opener = type('O', (), {'open': lambda *a, **k: (_ for _ in ()).throw(OSError('no network'))})()
        with mock.patch.object(P.time, 'sleep', slept.append):
            one.get_raw('https://shared.test/a', delay=2)
            two.get_raw('https://shared.test/b', delay=2)
        self.assertEqual(len(slept), 1)
        self.assertAlmostEqual(slept[0], 2, delta=0.5)

    def test_a_host_gets_one_request_at_a_time_and_none_after_a_refusal(self):
        """The second Source asks while the first still waits for its answer. That answer took so long that no gap is left."""
        for status, ask in ((200, 'get_raw'), (429, 'get_raw'), (403, 'load_robots')):
            P.SITES.clear()
            started, go_on, asked, went = threading.Event(), threading.Event(), [], {}

            def answer(req, timeout=None):
                asked.append(req.full_url)
                started.set()
                self.assertTrue(go_on.wait(10))
                if status == 200:
                    return Site({}).open(req)
                raise urllib.error.HTTPError(req.full_url, status, '', {}, io.BytesIO(b''))

            def run(name, call, *args, **kw):
                try:
                    went[name] = call(*args, **kw).status
                except P.Blocked as b:
                    went[name] = b.reason
            one, two = (P.Host('shared.test', type('KV', (dict,), {'set': dict.__setitem__})(), lambda d: None) for _ in range(2))
            one.opener = two.opener = type('O', (), {'open': staticmethod(answer)})()
            first = (one.load_robots, '/no/such/file') if ask == 'load_robots' else (one.get_raw, 'https://shared.test/a')
            with mock.patch.object(P, 'MIN_POLL_DELAY', 0):
                threads = [threading.Thread(target=run, args=('one', *first)), threading.Thread(target=run, args=('two', two.get_raw, 'https://shared.test/b'))]
                threads[0].start()
                self.assertTrue(started.wait(10))
                threads[1].start()
                threads[1].join(0.3)
                self.assertEqual(len(asked), 1, status)
                go_on.set()
                for t in threads:
                    t.join(10)
            if status == 200:
                self.assertEqual((len(asked), went), (2, {'one': 200, 'two': 200}))
            else:
                self.assertEqual((len(asked), went['two']), (1, went['one']))
                self.assertIn(str(status), went['one'])


ITEM = r'<a href="(?P<url>[^"]*/story/\d+)">[^<]*</a>(?:(?!<a ).)*?<i>(?P<day>[^<]+)</i>'
LINK = r'<a href="(?P<url>[^"]*/story/\d+)">'


def today():
    return datetime.now(X.PKT).date()


class ListingRouteTests(unittest.TestCase):
    def test_listing_links_are_resolved_dated_and_kept_to_the_host(self):
        page = ('<a href="/story/1">one</a> <i>Dec 20, 2026</i> <a href="https://ex.test/story/2">two</a><i>2026-12-21</i>'
                '<a href="https://other.test/story/3">ad</a><i>2026-12-21</i> <a href="/story/1">again</a><i>2026-12-22</i>')
        got = R.listing_cands(FakeHost({}), page, ITEM)
        self.assertEqual([c.url for c in got], ['https://ex.test/story/1', 'https://ex.test/story/2'])
        self.assertEqual([AP.day_of(c.ts) for c in got], ['2026-12-20', '2026-12-21'])

    def test_listing_day_is_used_only_when_nothing_else_gives_a_date(self):
        hint = {'hint_source': 'listing_day', 'hint_utc': R.listing_day('2026-12-20'), 'hint_raw': '2026-12-20'}
        page = X.PageParser()
        raw, source, dt = X.pick_published('https://ex.test/story/1', None, page, hint)
        self.assertEqual((raw, source), ('2026-12-20', 'listing_day'))
        # midnight in Pakistan, which the worker reads as a day without a time
        self.assertEqual(dt.astimezone(X.PKT).isoformat(), '2026-12-20T00:00:00+05:00')
        self.assertEqual(X.pick_published('https://ex.test/story/1', None, page, {'hint_source': None, 'hint_utc': dt}), (None, None, None))
        _raw, source, _dt = X.pick_published('https://ex.test/story/1', {'datePublished': '2026-12-19T08:00:00Z'}, page, hint)
        self.assertEqual(source, 'jsonld')
        _raw, source, dt = X.pick_published('https://ex.test/city/2026-12-20/7', None, page, hint)
        self.assertEqual((source, AP.day_of(dt)), ('url_path', '2026-12-20'))

    def test_listing_poll_fails_loudly_when_the_page_has_no_links(self):
        now = datetime.now(timezone.utc)
        h = FakeHost({'https://ex.test/latest': '<a href="/story/9">x</a>'})
        self.assertEqual([c.url for c in R.poll_route(h, ('listing', '/latest', LINK), now, [])],
                         ['https://ex.test/story/9'])
        h = FakeHost({'https://ex.test/latest': '<p>redesigned</p>'})
        with self.assertRaises(R.RouteFailed):
            R.poll_route(h, ('listing', '/latest', LINK), now, [])

    def test_dated_route_makes_one_page_per_section_and_day_newest_first(self):
        since = (today() - timedelta(days=1)).isoformat()
        start = datetime.now(timezone.utc) - timedelta(days=365)
        units = R.enumerate_archive(FakeHost({}), ('dated', since, LINK, ['/a/{day}', '/b/{day}']), start, [])
        t, y = today().isoformat(), since
        self.assertEqual([u['url'] for u in units], [f'/a/{t}', f'/b/{t}', f'/a/{y}', f'/b/{y}'])
        h = FakeHost({f'https://ex.test/a/{y}': '<a href="/story/5">five</a>', f'https://ex.test/b/{y}': '<p>none</p>'})
        got = R.expand_unit(h, json.loads(json.dumps(units[2])), start, [])
        self.assertEqual([(c.url, AP.day_of(c.ts)) for c in got], [('https://ex.test/story/5', y)])
        with self.assertRaises(R.UnitFailed):
            R.expand_unit(h, units[3], start, [])  # no links: a changed or a challenge page, never a quiet day
        with self.assertRaises(R.UnitFailed):
            R.expand_unit(h, units[0], start, [])  # no such page

    def test_search_form_is_sent_once_per_section_and_day(self):
        spec = next(s for s in S.SOURCES if s['key'] == 'roznama_dunya')
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        units = R.enumerate_archive(FakeHost({}), spec['archive'], start, [])
        self.assertEqual(len({(u['url'], u['form']) for u in units}), 7 * 361)
        self.assertEqual((units[0]['form'], units[-1]['form']),
                         ('search_date=2026-12-27&cat_id=cityyy-1', 'search_date=2026-01-01&cat_id=cityyy-9'))
        sent, base = [], 'https://dunya.com.pk/index.php'

        class Search(FakeHost):
            host = spec['host']

            def get(self, url, form=None, **kw):
                sent.append((url, form))
                return super().get(url, **kw)
        link = f'<a class="one-line px-2" href="{base}/city/lahore/2026-12-27/7" target="_blank"> t </a>'
        page = 'https://dunya.com.pk/newweb/modules/ajax_news_archive.php'
        got = R.expand_unit(Search({page: link + f'<a href="{base}/pakistan/2026-12-27/8">'}), json.loads(json.dumps(units[0])), start, [])
        self.assertEqual([(c.url, AP.day_of(c.ts)) for c in got], [(f'{base}/city/lahore/2026-12-27/7', '2026-12-27')])
        self.assertEqual(sent, [(page, units[0]['form'])])
        with self.assertRaisesRegex(R.UnitFailed, 'cityyy-1'):
            R.expand_unit(Search({page: '<p>none</p>'}), units[0], start, [])

    def test_listing_archive_drops_old_items_and_retries_a_page_without_links(self):
        units = R.enumerate_archive(FakeHost({}), ('listing', ITEM, ['/s', '/t']),
                                    datetime(2026, 12, 1, tzinfo=timezone.utc), [])
        self.assertEqual([u['url'] for u in units], ['/s', '/t'])
        h = FakeHost({'https://ex.test/s': '<a href="/story/1">a</a><i>2026-11-01</i><a href="/story/2">b</a><i>2026-12-09</i>',
                      'https://ex.test/t': '<p>redesigned</p>'})
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.assertEqual([c.url for c in R.expand_unit(h, units[0], start, [])], ['https://ex.test/story/2'])
        with self.assertRaises(R.UnitFailed):
            R.expand_unit(h, units[1], start, [])

    def test_listed_http_address_of_the_same_host_is_fetched_over_https(self):
        h = FakeHost({})
        R.fetch_text(h, 'http://ex.test/post-sitemap2.xml', 'poll')
        R.fetch_text(h, 'http://other.test/x.xml', 'poll')
        self.assertEqual(h.asked, ['https://ex.test/post-sitemap2.xml', 'http://other.test/x.xml'])

    def test_site_patterns_find_each_link_and_its_day(self):
        pages = {  # made-up text in each site's markup
            'www.aaj.tv': (S.AAJ_ITEM, "<a href='https://www.aaj.tv/news/11/x' class='story__link '>t</a>", None),
            'www.geo.tv': (S.GEO_ITEM, '<a\n class="open-section" href="https://www.geo.tv/latest/12-x" title="t">'
                           '<h2>t</h2> <span class="date" >Dec 20, 2026</span></a>', '2026-12-20'),
            'www.thenews.com.pk': (S.NEWS_ITEM, '<a href="https://www.thenews.com.pk/latest/13-x"> '
                                   '<img src="https://www.thenews.com.pk/assets/uploads/2026-12-20/13_1.jpg"></a>',
                                   '2026-12-20'),
            'www.express.pk': (S.EXPRESS_ITEM, '<a href="https://www.express.pk/story/14/x"> '
                               '<h2 class="title-heading m">t</h2> </a> <span><a href="/author/1">d</a> '
                               '| Dec 20, 2026 06:29 PM | </span>', '2026-12-20'),
        }
        for host, (item_re, page, day) in pages.items():
            h = FakeHost({})
            h.host = host
            got = R.listing_cands(h, page, item_re)
            self.assertEqual([c.hint_raw for c in got], [day], host)

    def test_geo_poll_takes_the_day_of_each_link_that_has_one(self):
        def link(n, date=''):
            return (f'<a class="open-section" href="https://www.geo.tv/latest/{n}-x" title="t"><h2>t</h2>'
                    + (f'<span class="date" >{date}</span>' if date else '') + '</a>')
        spec = next(s for s in S.SOURCES if s['key'] == 'geo')
        h = FakeHost({'https://www.geo.tv/category/pakistan': link(1) + link(2, 'Dec 20, 2026') + link(3)})
        h.host = spec['host']
        got = R.poll_route(h, next(r for r in spec['poll'] if r[1] == '/category/pakistan'), datetime.now(timezone.utc), [])
        self.assertEqual([(c.url[-3:], c.hint_raw) for c in got], [('1-x', None), ('2-x', '2026-12-20'), ('3-x', None)])

    def test_the_new_lists_give_the_day_of_each_link(self):
        pages = {
            'urdupoint_ur': ('<article class="en-row"><a href="https://www.urdupoint.com/daily/livenews/2026-12-28/news-1.html"><h3>a</h3>'
                             '</a><time datetime="2026-12-28T20:30:16+05:00"></article>', '2026-12-28'),
            'daily_hayat': ('<a class="x" href="/ajk/road-reopens-2026-12-28">', '2026-12-28'),
            'shaal_news': ('<a href="https://shaalnews.com/post/1"><img></a><a href="https://shaalnews.com/post/1">a</a>'
                           '<a href="javascript:void(0);"> دسمبر ۲۸, ۲۰۲۶ ۲۲:۴۷ </a>', '2026-12-28'),
        }
        for key, (page, day) in pages.items():
            spec = next(s for s in S.SOURCES if s['key'] == key)
            h = FakeHost({})
            h.host = spec['host']
            got = R.listing_cands(h, page, next(r for r in spec['poll'] if r[0] == 'listing')[2])
            self.assertEqual([c.hint_raw for c in got], [day], key)

    def test_urdupoint_lists_every_kind_of_row(self):
        page = ''.join(f'<article class="{c}"><a href="https://www.urdupoint.com/daily/livenews/2026-12-28/news-{n}.html">a</a>'
                       '<time datetime="2026-12-28T20:30:16+05:00"></article>'
                       for c, n in (('en-lead', '1'), ('en-row', '2-un'), ('en-row en-row--txt', '3')))
        h = FakeHost({})
        h.host = 'www.urdupoint.com'
        got = R.listing_cands(h, '<li><a href="https://www.urdupoint.com/daily/livenews/2026-12-28/news-9.html">ticker</a></li>' + page, S.URDUPOINT_ITEM)
        self.assertEqual([c.url.split('news-')[1] for c in got], ['1.html', '2-un.html', '3.html'])

    def test_a_day_in_the_page_s_script_is_used_when_nothing_else_gives_one(self):
        page = "<script>x = {'publish_date':'07-Dec-2026', 'publish_time':'00:00:00'}</script>"
        day = (X.parse_dt('2026-12-07T00:00:00+05:00'))
        self.assertEqual(X.pick_published('https://ex.test/1', {}, X.PageParser(), {}, page), ('07-Dec-2026', 'page_day', day))
        self.assertEqual(X.pick_published('https://ex.test/1', {}, X.PageParser(), {}, page.replace('07-Dec', '31-Feb')), (None, None, None))
        feed = {'hint_source': 'feed_pubdate', 'hint_raw': 'x', 'hint_utc': X.parse_dt('2026-12-06T22:00:00Z')}
        self.assertEqual(X.pick_published('https://ex.test/1', {}, X.PageParser(), feed, page)[1], 'feed_pubdate')

    def test_only_archives_that_list_whole_days_can_complete_a_day(self):
        kinds = {s['key']: s['archive'][0] for s in S.SOURCES if s['archive']}
        self.assertEqual({k for k, kind in kinds.items() if kind not in R.WHOLE_DAYS},
                         {'geo', 'the_news', 'aaj', 'express_urdu', 'tnn_urdu', 'tnn_english', 'urdupoint_ur'})
        self.assertEqual({kinds[k] for k in ('geo', 'the_news', 'aaj', 'express_urdu')}, {'listing', 'dated'})

    def test_mashriq_poll_reads_two_sitemaps_so_a_new_one_hides_nothing(self):
        spec = next(s for s in S.SOURCES if s['key'] == 'mashriq')
        base, day = 'https://mashriqtv.pk', datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        pages = {f'{base}/sitemap_index.xml': ''.join(f'<sitemap><loc>{base}/post-sitemap{n}.xml</loc></sitemap>' for n in (49, 50, 51))}
        for n in (49, 50, 51):
            pages[f'{base}/post-sitemap{n}.xml'] = f'<url><loc>{base}/{n}/</loc><lastmod>{day}</lastmod></url>'
        h = FakeHost(pages)
        h.host = spec['host']
        self.assertEqual([c.url for c in R.poll_route(h, spec['poll'][0], datetime.now(timezone.utc), [])], [f'{base}/51/', f'{base}/50/'])

    def test_source_list_is_consistent(self):
        keys = [s['key'] for s in S.SOURCES]
        self.assertEqual(len(keys), len(set(keys)))
        for spec in S.SOURCES:
            routes = spec['poll'] + ([spec['archive']] if spec['archive'] else [])
            for route in routes:
                if route[0] in ('listing', 'dated', 'form'):
                    item_re = route[3] if route[0] == 'form' else route[2] if route[0] == 'dated' or route[1].startswith('/') else route[1]
                    self.assertIn('url', re.compile(item_re).groupindex, spec['key'])
            if spec['archive'] and spec['archive'][0] == 'listing':  # the plan needs each item's day
                self.assertIn('day', re.compile(spec['archive'][1]).groupindex, spec['key'])


PAGE = b'<html><p>Text.</p></html>'


class Site:
    """Stands in for urllib's opener: answers each address with (status, headers, body), or PAGE."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def open(self, req, timeout=None):
        self.asked.append(req.full_url)
        got = self.answers.get(req.full_url, 200)
        status, headers, body = got if isinstance(got, tuple) else (got, {}, PAGE)
        headers = {'content-type': 'text/html', **headers}
        if status >= 300:
            raise urllib.error.HTTPError(req.full_url, status, '', headers, io.BytesIO(body))
        r = mock.MagicMock(status=status, headers=headers)
        r.read.return_value = body
        r.__enter__.return_value = r
        return r


class CollectorCase(unittest.TestCase):
    """A collector with its own data folder, no waiting and no network."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        d = folder.name
        for name in ('coverage', 'meta', 'logs', 'robots', 'state'):
            os.mkdir(os.path.join(d, name))
        for patch in (mock.patch.multiple(CL.C, DATA=d, STATE=os.path.join(d, 'state'), ROBOTS=os.path.join(d, 'robots'),
                                          META=os.path.join(d, 'meta', 'articles.jsonl'),
                                          TEXT=os.path.join(d, 'text', 'articles.jsonl'), STATUS=os.path.join(d, 'status.json'),
                                          guard=lambda *_a: (True, None)),
                      mock.patch.multiple(CL, USAGE=mock.MagicMock(), LOG=os.path.join(d, 'logs', 'collector.log'),
                                          POLL_LOG=os.path.join(d, 'coverage', 'polls.jsonl'),
                                          REQ_LOG=os.path.join(d, 'logs', 'requests.jsonl')),
                      mock.patch.object(CL.sys, 'stdout', io.StringIO()),
                      mock.patch.object(P.time, 'sleep', self.sleep)):
            patch.start()
            self.addCleanup(patch.stop)
        self.slept = []

    def sleep(self, seconds):
        self.slept.append(seconds)

    def source(self, key='s', answers=None, **spec):
        spec = {'key': key, 'host': 'ex.test', 'lang': 'en', 'use': 'x', 'feed_only': False, 'poll': [], 'archive': None, **spec}
        db = CL.SourceDB(key)
        self.addCleanup(db.conn.close)
        P.SITES.clear()  # each stands alone, though most have the same host
        h = P.Host(spec['host'], db, lambda _d: None)
        h.opener = Site(answers or {})
        h.robots, h.robots_loaded_at = P.Protego.parse(''), time.time()
        return spec, h, db

    @staticmethod
    def after_the_pause(h):
        h.site.until = 0.0


class StateFileTests(CollectorCase):
    def test_a_wal_database_is_converted_without_loss_and_maps_nothing(self):
        path = os.path.join(CL.C.STATE, 'old.db')
        writer = sqlite3.connect(path)
        writer.execute('pragma journal_mode=wal')
        writer.execute('create table kv(k text primary key, v text)')
        writer.execute("insert into kv values('last_req', '7')")
        writer.commit()
        for part in ('', '-wal'):  # as a killed collector leaves it: the row is only in the -wal file
            shutil.copy(path + part, os.path.join(CL.C.STATE, 'killed.db') + part)
        writer.close()
        for key in ('old', 'killed', 'new'):
            db = CL.SourceDB(key)
            self.assertEqual(db.conn.execute('pragma journal_mode').fetchone()[0], 'persist')
            self.assertEqual(db.get('last_req'), None if key == 'new' else '7')
            db.set('polls', 1)
            self.assertEqual(CL.read_summary(key)['kv']['polls'], '1')  # read while the collector has it open
            db.conn.close()
        self.assertFalse([f for f in os.listdir(CL.C.STATE) if f.endswith('-shm')])


class SearchTests(CollectorCase):
    class Site(Site):
        """Answers a search for a day with two links, and notes what was searched for."""

        def open(self, req, timeout=None):
            if req.data:
                day = req.data.decode()
                self.answers[req.full_url] = (200, {}, ''.join(f'<a href="/story/{day}-{i}">' for i in (1, 2)).encode())
            got = super().open(req, timeout)
            if req.data:
                self.asked[-1] = day
            return got

    def test_articles_come_before_the_next_search_and_the_days_wanted_most_first(self):
        oldest, middle, newest = (((today() - timedelta(days=n)).isoformat()) for n in (3, 2, 1))
        page = 'https://ex.test/story/{}-{}'.format
        spec, h, db = self.source(archive=('form', oldest, newest, r'<a href="(?P<url>[^"]+)">', '/search', ['{day}']))
        h.opener = self.Site({page(middle, 2): 403})
        db.mark(page(newest, 1), 'stored')  # by a poll
        db.mark(page(newest, 2), 'stored')
        with mock.patch.object(AP, 'phase_of', {middle: -2, newest: -1, oldest: 0}.get):
            for _ in range(20):
                if db.get('archive_done') != '1':
                    CL.run_archive(spec, h, db)
        self.assertEqual(h.opener.asked, [
            middle, page(middle, 1), page(middle, 2),
            newest, page(middle, 2),            # the refused page waited for a search; the next two were already held
            oldest, page(middle, 2),            # its last try
            page(oldest, 1), page(oldest, 2)])
        self.assertEqual((db.get('archive_done'), db.status(page(middle, 2))), ('1', 'error_final'))

    def test_the_next_search_follows_the_days_wanted_now(self):
        _spec, _h, db = self.source()
        db.add_units([{'day': day} for day in ('2026-06-30', '2026-11-02', '2026-11-01', '2026-10-31')])
        with mock.patch.object(AP, 'FIRST_MONTHS', ('2026-06',)):
            self.assertEqual(db.next_unit()[1], {'day': '2026-06-30'})
        self.assertEqual(db.next_unit()[1], {'day': '2026-11-02'})

    def test_a_longer_route_reads_only_its_new_part(self):
        _spec, _h, db = self.source()
        db.add_units([{'day': '2026-12-20'}])
        db.mark_unit(db.next_unit()[0], 'done')
        db.add_units([{'day': '2026-12-20'}, {'day': '2026-12-19'}])
        self.assertEqual(db.next_unit()[1], {'day': '2026-12-19'})
        self.assertEqual(db.conn.execute('select count(*) from units').fetchone(), (2,))


class RefusalTests(CollectorCase):
    def url(self, i):
        return f'https://ex.test/a/{i}'

    def plan(self, db, n):
        AP.add_candidates(db.conn, [Cand(self.url(i), pkt_noon('2026-12-20')) for i in range(n)])
        for i in range(n):
            db.conn.execute('update plan set rank=? where url=?', (i, self.url(i)))

    def step(self, src):
        return CL.quota_step(*src, datetime(2026, 1, 1, tzinfo=timezone.utc))

    def test_two_refusals_in_a_row_pause_the_source_and_keep_both_pages(self):
        for status in (401, 403):
            src = self.source(f's{status}', {self.url(0): status, self.url(1): status})
            _spec, h, db = src
            self.plan(db, 3)
            self.step(src)
            with self.assertRaises(CL.Blocked) as got:
                self.step(src)
            self.assertEqual(got.exception.seconds, P.DAY)
            for word in ('challenge', 'HTTP 429', 'consecutive errors', 'robots.txt'):  # each means something else to a reader
                self.assertNotIn(word, got.exception.reason)
            self.assertEqual(len(h.opener.asked), 2)
            self.after_the_pause(h)
            h.opener.answers = {}  # and the Source serves us again
            for _ in range(3):
                self.step(src)
            self.assertEqual([db.status(self.url(i)) for i in range(3)], ['stored'] * 3)
            self.assertEqual(h.opener.asked[2], self.url(2))  # the refused pages wait behind the others

    def test_a_packed_answer_is_kept_whole_or_asked_for_again(self):
        page, gz = gzip.compress(PAGE), {'content-encoding': 'gzip'}
        self.assertEqual(P.unpacked(page), (PAGE, True))
        self.assertEqual(P.unpacked(page + page), (PAGE * 2, True))
        self.assertEqual(P.unpacked(PAGE), (PAGE, True))  # not packed, whatever its header says
        with mock.patch.object(P, 'MAX_BYTES', 1000):  # a small answer must not fill the memory
            body, whole = P.unpacked(gzip.compress(bytes(10 ** 6)))
        self.assertEqual((len(body), whole), (1000, False))
        src = self.source(answers={self.url(0): (200, gz, page), self.url(1): (200, gz, page[:-9])})
        self.plan(src[2], 2)
        self.step(src)
        self.step(src)
        self.assertEqual([src[2].status(self.url(i)) for i in range(2)], ['stored', 'retry'])

    def test_one_forbidden_page_does_not_pause_the_source(self):
        src = self.source(answers={self.url(1): 403})
        _spec, h, db = src
        self.plan(db, 4)
        for _ in range(4):
            self.step(src)
        self.assertEqual([db.status(self.url(i)) for i in range(4)], ['stored', 'retry', 'stored', 'stored'])
        self.step(src)  # only the forbidden page is left: a second refusal
        self.assertFalse(self.step(src))  # not asked for twice in a row: that would look like the Source refusing us
        self.assertFalse(self.step(src))
        h.get('https://ex.test/feed')  # a poll gets through
        self.step(src)  # third and last try
        self.assertEqual((db.status(self.url(1)), h.opener.asked.count(self.url(1))), ('error_final', 3))
        self.assertTrue(db.conn.execute("select 1 from plan where status='pending'").fetchone() is None)

    def test_answers_that_mean_no_in_other_words_are_refusals(self):
        for status in (406, 451):
            src = self.source(f's{status}', {self.url(0): status, self.url(1): status})
            self.plan(src[2], 2)
            self.step(src)
            with self.assertRaises(CL.Blocked) as got:
                self.step(src)
            self.assertEqual((got.exception.seconds, got.exception.cause), (P.DAY, 'page'))
        src = self.source('s202', {self.url(0): (202, {'x-amzn-waf-action': 'challenge'}, b'')})
        self.plan(src[2], 1)
        with self.assertRaises(CL.Blocked) as got:
            self.step(src)
        self.assertEqual((got.exception.cause, src[2].status(self.url(0))), ('challenge', 'challenge'))

    def test_a_search_is_a_post_that_waits_longer_and_follows_no_redirect(self):
        search = 'https://ex.test/search'
        _spec, h, _db = self.source(answers={search: (302, {'location': '/elsewhere'}, b'')})
        sent, logged = [], []
        h.reqlog, opened = logged.append, h.opener.open
        h.opener.open = lambda req, timeout=None: (sent.append((req.get_method(), req.data)), opened(req, timeout))[1]
        h.get(self.url(0))
        self.assertEqual(h.get(search, mode='archive', form='day=2026-12-20&city=1').status, 302)
        self.assertEqual(sent, [('GET', None), ('POST', b'day=2026-12-20&city=1')])
        self.assertAlmostEqual(self.slept[-1], P.FORM_DELAY, delta=1)
        self.assertEqual([r.get('form') for r in logged], [None, 'day=2026-12-20&city=1'])

    def test_only_a_success_ends_the_run_of_refusals_and_a_restart_does_not(self):
        answers = {self.url(0): 403, self.url(1): (302, {'location': '/login'}, b''), 'https://ex.test/login': 403}
        _spec, h, db = self.source(answers=answers)
        h.get(self.url(0))
        h.get(self.url(2))
        h.get(self.url(0))
        P.SITES.clear()
        h = P.Host('ex.test', db, lambda _d: None)
        h.opener, h.robots = Site(answers), P.Protego.parse('')
        with self.assertRaises(CL.Blocked):
            h.get(self.url(1))  # the redirect itself is no success

    def test_a_refused_poll_page_is_fetched_after_the_pause(self):
        feed = (200, {}, b'<item><link>https://ex.test/a/0</link></item><item><link>https://ex.test/a/1</link></item>')
        src = self.source(answers={'https://ex.test/feed': feed, self.url(0): 403, self.url(1): 403}, poll=[('rss', '/feed', {})])
        _spec, h, db = src
        with self.assertRaises(CL.Blocked):
            CL.run_poll(*src)
        self.after_the_pause(h)
        h.opener.answers = {'https://ex.test/feed': feed}
        CL.run_poll(*src)
        self.assertEqual([db.status(self.url(i)) for i in range(2)], ['stored', 'stored'])

    def test_a_poll_page_that_showed_a_challenge_is_not_asked_for_again(self):
        listed = feed(self.url(0), self.url(1))
        src = self.source(answers={'https://ex.test/feed': listed, self.url(0): (403, {}, b'Just a moment')}, poll=[('rss', '/feed', {})])
        _spec, h, db = src
        with self.assertRaises(CL.Blocked):
            CL.run_poll(*src)
        self.after_the_pause(h)
        h.opener.answers = {'https://ex.test/feed': listed}
        CL.run_poll(*src)
        self.assertEqual([db.status(self.url(i)) for i in range(2)], ['challenge', 'stored'])
        self.assertEqual(h.opener.asked.count(self.url(0)), 1)

    def test_retry_after_is_kept_within_an_hour_and_a_week(self):
        def when(**kw):
            return format_datetime(datetime.now(timezone.utc) + timedelta(**kw))
        for status, asked, want in ((429, '7200', 7200), (429, '5', 3600), (429, None, 3600), (429, 'soon', 3600), (429, '9' * 5000, 3600),
                                    (429, when(hours=3), 10800), (429, when(hours=-3), 3600), (429, when(days=30), 7 * P.DAY),
                                    (503, '7200', 7200), (503, '1', 3600), (503, '99999999', 7 * P.DAY)):
            _spec, h, _db = self.source(answers={self.url(0): (status, {'retry-after': asked} if asked else {}, b'')})
            with self.assertRaises(CL.Blocked) as got:
                h.get(self.url(0))
            self.assertAlmostEqual(got.exception.seconds, want, delta=5, msg=(status, asked))
            self.assertIn(f'HTTP {status}', got.exception.reason)
        _spec, h, _db = self.source('plain', {self.url(0): 503, self.url(1): (503, {'retry-after': '60'}, b'Just a moment')})
        self.assertEqual(h.get(self.url(0)).status, 503)  # says nothing about waiting: an ordinary error
        with self.assertRaises(CL.Blocked) as got:
            h.get(self.url(1))
        self.assertEqual(got.exception.seconds, P.DAY)  # a challenge page still pauses for a day

    def test_a_page_that_always_asks_us_to_wait_does_not_hold_up_the_rest(self):
        src = self.source(answers={self.url(0): (503, {'retry-after': '60'}, b'')})
        _spec, h, db = src
        self.plan(db, 2)
        with self.assertRaises(CL.Blocked):
            self.step(src)
        self.after_the_pause(h)
        self.step(src)
        self.assertEqual(db.status(self.url(1)), 'stored')


def feed(*urls):
    return (200, {}, ''.join(f'<item><link>{u}</link></item>' for u in urls).encode())


class PollTests(CollectorCase):
    def poll(self, src):
        CL.HOURLY.clear()
        CL.run_poll(*src)
        return dict(CL.HOURLY[src[0]['key']])

    def test_a_poll_is_good_only_when_a_route_gives_items(self):
        old = b'<url><loc>https://ex.test/a/1</loc><lastmod>2026-01-01</lastmod></url>'
        src = self.source(answers={'https://ex.test/feed': feed('https://ex.test/a/0'), 'https://ex.test/map': (200, {}, old)},
                          poll=[('rss', '/feed', {}), ('sitemap_urlset', '/map', {}), ('listing', '/latest', LINK)])
        spec, h, db = src
        got = self.poll(src)
        self.assertEqual((got['polls'], got['polls_ok'], got['route_errors']), (1, 1, 2))
        h.opener.answers['https://ex.test/feed'] = 500
        got = self.poll(src)
        self.assertEqual((got['polls'], got.get('polls_ok'), got['route_errors']), (1, None, 3))
        with mock.patch.object(CL, 'SOURCES', [spec]):
            CL.write_status()
        with open(CL.C.STATUS) as f:
            status = json.load(f)['sources']['s']
        errors = {e['route']: e['reason'] for e in status['route_errors']}
        self.assertEqual(set(errors), {'rss /feed', 'sitemap_urlset /map', 'listing /latest'})
        self.assertIn('HTTP 500', errors['rss /feed'])
        self.assertIn('urls=1', errors['sitemap_urlset /map'])  # it lists something, but nothing recent
        self.assertIn('no links', errors['listing /latest'])
        self.assertTrue(all(datetime.fromisoformat(e['ts_utc']) for e in status['route_errors']))
        self.assertNotIn('route_errors', status['db']['kv'])

    def test_the_status_says_that_the_disk_stops_us_and_no_longer_than_it_does(self):
        spec, _h, _db = self.source()

        def reason():
            with mock.patch.object(CL, 'SOURCES', [spec]):
                CL.write_status()
            with open(CL.C.STATUS) as f:
                return json.load(f)['pause_reason']
        answers = [(False, 'data_cap'), (True, None)]
        with mock.patch.object(CL.C, 'guard', lambda *_a: answers[0]):
            self.assertEqual(reason(), 'data_cap')  # also while no page waits for the disk
        with mock.patch.object(CL.C, 'guard', lambda *_a: answers.pop(0)), mock.patch.object(CL, 'sleep_stop'):
            self.assertTrue(CL.wait_gate('poll'))  # it waited for the pause to end
        self.assertIsNone(CL.PAUSE['reason'])
        with mock.patch.object(CL.C, 'guard', lambda _usage, kind: (kind == 'poll', None if kind == 'poll' else 'archive_stop')):
            self.assertFalse(CL.wait_gate('archive'))
            self.assertIsNone(reason())  # the back-fill has stopped, but every Source is still polled

    def test_a_page_and_its_line_are_on_the_disk_before_it_is_marked(self):
        item = f'<item><link>https://ex.test/a/1</link><description>{"Text. " * 9}</description></item>'.encode()
        for key, feed_only in (('whole', False), ('items', True)):
            src = self.source(key, {'https://ex.test/feed': (200, {}, item)}, poll=[('rss', '/feed', {})], feed_only=feed_only)
            steps, sync, mark = [], os.fsync, src[2].mark

            def synced(fd):
                steps.append(os.path.basename(os.readlink(f'/proc/self/fd/{fd}')).split('.', 1)[-1])
                sync(fd)
            src[2].mark = lambda *a, **kw: (steps.append(a[1]), mark(*a, **kw))
            with mock.patch.object(CL.os, 'fsync', synced):
                self.poll(src)
            self.assertEqual(steps, ['html.gz.tmp', 'jsonl', 'stored'], key)

    def test_an_undated_page_gets_the_day_its_listing_gave_wherever_it_was_listed(self):
        dated = b'<a href="/story/1">a</a><i>2026-12-20</i>'
        src = self.source(answers={'https://ex.test/x': (200, {}, dated), 'https://ex.test/y': (200, {}, dated)},
                          poll=[('listing', '/x', LINK), ('listing', '/y', ITEM)])
        self.poll(src)
        with open(CL.C.META) as f:
            row = json.loads(f.read())
        self.assertEqual((row['published_source'], row['published_raw'], row['day_pkt'], row['published_at_utc']),
                         ('listing_day', '2026-12-20', '2026-12-20', '2026-12-19T19:00:00Z'))

    def test_a_link_that_is_no_address_leaves_the_others(self):
        page = b'<a href="http://[/story/0">x</a><i>2026-12-20</i><a href="/story/1">a</a><i>2026-12-20</i>'
        src = self.source(answers={'https://ex.test/x': (200, {}, page), 'https://ex.test/feed': feed('http://[', 'https://ex.test/a/2'),
                                   'https://ex.test/a/2': (200, {}, b'<link rel="canonical" href="http://[">' + PAGE)},
                          poll=[('listing', '/x', ITEM), ('rss', '/feed', {})])
        got = self.poll(src)
        self.assertEqual((got['poll_listed'], got.get('route_errors')), (2, None))
        self.assertEqual([src[2].status(f'https://ex.test/{x}') for x in ('story/1', 'a/2')], ['stored', 'stored'])

    def test_a_redirect_that_is_not_followed_is_named_with_its_target(self):
        urls = [f'https://ex.test/a/{i}' for i in range(4)]
        targets = ['https://other.test/x', 'https://ex.test/private/1', 'http://ex.test/a/9']
        src = self.source(answers={'https://ex.test/feed': feed(*urls), **{u: (302, {'location': t}, b'') for u, t in zip(urls, targets)}},
                          poll=[('rss', '/feed', {})])
        _spec, h, db = src
        h.robots = P.Protego.parse('User-agent: *\nDisallow: /private/\nDisallow: /a/3')
        self.poll(src)
        self.assertEqual([db.status(u) for u in urls], ['redirect_not_followed'] * 3 + ['robots_disallowed'])
        with open(CL.C.META) as f:
            self.assertEqual([(r['url_requested'], r['redirect_to']) for r in map(json.loads, f)], list(zip(urls, targets)))
        self.assertEqual(set(h.opener.asked), {'https://ex.test/feed', *urls[:3]})
        self.assertIn('redirect_not_followed', AP.SETTLED)  # nothing more to fetch there

    def test_route_errors_are_kept_when_a_later_route_pauses_the_source(self):
        src = self.source(answers={'https://ex.test/a': 500, 'https://ex.test/b': 429}, poll=[('rss', '/a', {}), ('rss', '/b', {})])
        with self.assertRaises(CL.Blocked):
            self.poll(src)
        self.assertEqual([e['route'] for e in CL.read_summary('s')['route_errors']], ['rss /a'])

    def test_a_page_that_failed_is_tried_again_after_the_source_stops_listing_it(self):
        old, new = 'https://ex.test/a/1', 'https://ex.test/a/2'
        src = self.source(answers={'https://ex.test/feed': feed(old), old: 500}, poll=[('rss', '/feed', {})])
        spec, h, db = src
        self.poll(src)
        h.opener.answers |= {'https://ex.test/feed': feed(new), old: 200}
        self.poll(src)
        self.assertEqual((db.status(new), db.status(old)), ('stored', 'retry'))  # not within the hour
        db.conn.execute('update seen set last_try = last_try - 4000')
        self.poll(src)
        self.assertEqual(db.status(old), 'stored')

    def test_a_failed_page_that_the_archive_still_lists_is_left_to_it(self):
        _spec, _h, db = self.source()
        urls = [f'https://ex.test/a/{i}' for i in range(4)]  # as the archive lists them, with and without a slash
        AP.add_candidates(db.conn, [Cand(url, pkt_noon('2026-12-20')) for url in (urls[0], urls[1] + '/', urls[2])])
        for url in urls:
            db.mark(url, 'retry')
        db.conn.execute('update seen set last_try = last_try - 4000')
        AP.mark(db.conn, urls[2], 'failed')
        found = []
        while got := db.left_behind():
            found += got
            db.mark(got[0], 'stored')
        self.assertEqual(sorted(found), urls[2:])

    def test_a_retry_keeps_the_day_that_the_list_gave(self):
        old, listed = 'https://ex.test/story/1', b'<a href="/story/1/">a</a><i>2026-12-20</i>'
        src = self.source(answers={'https://ex.test/x': (200, {}, listed), old + '/': 500},
                          poll=[('listing', '/x', ITEM.replace(r'\d+', r'\d+/'))])
        _spec, h, db = src
        db.conn.execute('alter table seen drop column cand')  # as an older collector left it
        db = CL.SourceDB('s')
        self.addCleanup(db.conn.close)
        self.poll((_spec, h, db))
        # it is still in a sitemap, which only says when the page last changed, and fails again
        CL.process(_spec, h, db, R.Cand(old, pkt_noon('2026-12-22'), None, None, '2026-12-22'), 'poll', None)
        h.opener.answers = {'https://ex.test/x': (200, {}, b'<a href="/story/2/">b</a><i>2026-12-21</i>')}
        db.conn.execute('update seen set last_try = last_try - 4000')
        self.poll((_spec, h, db))
        with open(CL.C.META) as f:
            rows = {r['url_requested'][-1]: r for r in map(json.loads, f) if r['outcome'] == 'stored'}
        self.assertEqual([(rows[n]['published_source'], rows[n]['day_pkt'], rows[n]['listing_raw']) for n in '12'],
                         [('listing_day', '2026-12-20', '2026-12-20'), ('listing_day', '2026-12-21', '2026-12-21')])
        self.assertEqual(h.opener.asked.count(old + '/'), 3)  # as the list wrote it, not as we shorten it

    def test_a_passing_fault_costs_a_try_and_not_the_page(self):
        polled, planned = 'https://ex.test/a/1', 'https://ex.test/a/2'
        src = self.source(answers={'https://ex.test/feed': feed(polled)}, poll=[('rss', '/feed', {})])
        _spec, _h, db = src
        AP.add_candidates(db.conn, [Cand(planned, pkt_noon('2026-12-20'))])

        def step():
            self.poll(src)
            CL.quota_step(*src, datetime(2026, 1, 1, tzinfo=timezone.utc))
            return db.status(polled), db.status(planned)
        with mock.patch.object(CL, 'write_raw', side_effect=OSError(28, 'No space left on device')):
            self.assertEqual(step(), ('retry', 'retry'))
        self.assertEqual(step(), ('stored', 'stored'))
        db.conn.execute('delete from seen')
        db.conn.execute("update plan set status = 'pending', attempts = 0")
        with mock.patch.object(CL, 'write_raw', side_effect=OSError(28, 'No space left on device')):
            self.assertEqual([step() for _ in range(3)][-1], ('error_final', 'error_final'))
            self.assertIsNone(AP.next_row(db.conn))
        db.conn.execute('delete from seen')
        db.conn.execute("update plan set status = 'pending', attempts = 0")
        with mock.patch.object(AP, 'bump_day', side_effect=sqlite3.OperationalError('database is locked')):
            self.assertEqual(step(), ('stored', 'stored'))  # both were stored before the fault

    def test_the_poll_cap_leaves_the_rest_to_the_next_poll_and_says_so(self):
        urls = [f'https://ex.test/a/{i}' for i in range(3)]
        src = self.source(answers={'https://ex.test/feed': feed(*urls)}, poll=[('rss', '/feed', {})], poll_max_new=2)
        self.poll(src)
        with open(CL.LOG) as f:
            line = next(x for x in f if 'POLL cap' in x)
        self.assertNotIn('back-fill', line)
        self.assertIn('next poll', line)
        self.assertEqual([src[2].status(u) for u in urls], ['stored', 'stored', None])
        self.poll(src)
        self.assertEqual(src[2].status(urls[2]), 'stored')


class SlowAnswerTests(CollectorCase):
    """Against a real server on this computer, with a certificate made for it."""

    def answer(self, *parts, pause=0.05):
        """What comes of an answer sent in these parts, and how long it took. One that is a number is sent byte by byte."""
        folder = CL.C.DATA
        pem = os.path.join(folder, 'server.pem')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', pem, '-out', pem + '.crt', '-days', '2',
                        '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost'], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(pem + '.crt', pem)
        server = socket.create_server(('localhost', 0))
        self.addCleanup(server.close)

        def serve():
            with contextlib.suppress(OSError), tls.wrap_socket(server.accept()[0], server_side=True) as conn:
                conn.recv(9999)
                for part in parts:
                    for piece in ([part] if isinstance(part, bytes) else [b'x'] * part):
                        conn.sendall(piece)
                        if not isinstance(part, bytes):
                            WAIT(pause)
        threading.Thread(target=serve, daemon=True).start()
        with mock.patch.dict(os.environ, SSL_CERT_FILE=pem + '.crt'):
            h = P.Host(f'localhost:{server.getsockname()[1]}', self.source()[2], lambda _d: None)
        h.robots = P.Protego.parse('')
        start = time.monotonic()
        return h.get(f'https://{h.host}/a/1'), time.monotonic() - start

    def test_an_answer_that_never_ends_is_given_up(self):
        head = b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n'
        with mock.patch.object(P, 'WHOLE_ANSWER_S', 1):
            resp, _took = self.answer(head + b'Content-Length: 5\r\n\r\n', 5)
            self.assertEqual((resp.status, resp.err, resp.body), (200, None, b'xxxxx'))
            for endless in ((head + b'Content-Length: 400\r\n\r\n', 400), (head + b'\r\n', 400), (head + b'X-Long: ', 400),
                            (head + b'Transfer-Encoding: chunked\r\n\r\n1;', 400)):
                resp, took = self.answer(*endless)
                self.assertIn('no whole answer after 1 s', resp.err, endless)
                self.assertLess(took, 5)


class LineTests(CollectorCase):
    """When many sites are out of reach at once, our own connection is down."""

    class Dead:
        def open(self, _req, timeout=None):
            raise urllib.error.URLError('[Errno -5] No address associated with hostname')

    def setUp(self):
        super().setUp()
        line = mock.patch.object(P, 'LINE', P.Line())
        line.start()
        self.addCleanup(line.stop)

    def cut_off(self, n):
        for i in range(n):
            _spec, h, _db = self.source(f'other{i}', host=f'{i}.test')
            h.opener = self.Dead()
            self.assertIsNone(h.get(f'https://{i}.test/a').status)

    def test_one_site_out_of_reach_is_paused(self):
        self.cut_off(P.Line.SITES - 2)
        _spec, h, _db = self.source()
        h.opener = self.Dead()
        for _ in range(P.MAX_CONSEC_ERR - 1):
            h.get('https://ex.test/a')
        with self.assertRaises(CL.Blocked) as got:
            h.get('https://ex.test/a')
        self.assertEqual((got.exception.seconds, got.exception.cause), (3600, ''))

    def test_our_own_line_costs_no_page_a_try_and_no_source_a_pause(self):
        self.cut_off(P.Line.SITES - 1)
        page = 'https://ex.test/a/1'
        src = self.source()
        _spec, h, db = src
        AP.add_candidates(db.conn, [Cand(page, pkt_noon('2026-12-20'))])
        alive, h.opener = h.opener, self.Dead()
        for _ in range(P.MAX_CONSEC_ERR + 1):
            with self.assertRaises(CL.Blocked) as got:
                CL.quota_step(*src, datetime(2026, 1, 1, tzinfo=timezone.utc))
            self.assertEqual(got.exception.cause, 'line')
        self.assertEqual((db.status(page), db.conn.execute('select status, attempts from plan').fetchall()), (None, [('pending', 0)]))
        self.assertEqual(h.site.until, 0.0)
        h.opener = alive  # the line is back: the first answer ends it
        CL.quota_step(*src, datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(db.status(page), 'stored')

    def test_five_silent_sites_are_left_alone_after_two_hours_and_a_dead_line_still_blames_nobody(self):
        def blamed(another_answers):
            """After how many minutes each of five sites that never answer is out of reach itself."""
            line, found = P.Line(), {}
            for minute in range(0, 300, 2):  # they are asked again after WAIT_S
                with mock.patch.object(P.time, 'monotonic', lambda: minute * 60.0):
                    if another_answers:
                        self.assertFalse(line.down('alive.test', True))
                    for site in range(P.Line.SITES):
                        if not line.down(f'{site}.test', False) and minute:  # the first four fail before there are five
                            found.setdefault(site, minute)
            return found
        self.assertEqual(blamed(True), dict.fromkeys(range(5), 122))
        self.assertEqual(blamed(False), {})

    def test_the_status_blames_nobody_and_a_poll_cut_off_is_made_again(self):
        waited, polls = [], []

        def poll(spec, h, db):
            polls.append(db.get('next_poll'))
            db.set('next_poll', time.time() + 1800)
            if len(polls) == 1:
                raise CL.Blocked('our own connection is down', 120, 'line')
            CL.STOP.set()
        self.addCleanup(CL.STOP.clear)
        spec, _h, db = self.source()
        with mock.patch.multiple(CL, run_poll=poll, fresh_robots=lambda *_a: None, sleep_stop=waited.append):
            CL.source_loop(spec)
        self.assertEqual((waited, len(polls), str(polls[1])), ([120], 2, '0'))
        self.assertFalse(float(db.get('blocked_until', 0) or 0))


class RobotsAgeTests(CollectorCase):
    ROBOTS = 'https://ex.test/robots.txt'

    def cached(self, hours):
        """A Source whose robots.txt was fetched `hours` ago, with the robots.txt it would get now."""
        src = self.source(answers={self.ROBOTS: (200, {'content-type': 'text/plain'}, b'User-agent: *\nDisallow: /a/1')})
        path = os.path.join(CL.C.ROBOTS, 'ex.test.txt')
        with open(path, 'w') as f:
            f.write('User-agent: *\nAllow: /')
        os.utime(path, (time.time() - hours * 3600,) * 2)
        src[1].robots = None
        return src, path

    def test_a_cached_copy_is_trusted_until_a_day_after_it_was_fetched(self):
        (_spec, h, _db), path = self.cached(23)
        h.load_robots(path)
        self.assertTrue(h.robots_fresh())
        with mock.patch.object(P.time, 'time', lambda now=time.time() + 2 * 3600: now):
            self.assertFalse(h.robots_fresh())
            h.load_robots(path)
        self.assertEqual(h.opener.asked, [self.ROBOTS])
        self.assertFalse(h.can_fetch('https://ex.test/a/1'))

    def test_a_robots_txt_that_leads_elsewhere_cannot_be_verified(self):
        (_spec, h, _db), path = self.cached(25)
        for target in ('https://other.test/robots.txt', 'https://ex.test/other.txt'):
            h.opener.answers[self.ROBOTS] = (301, {'location': target}, b'')
            with self.assertRaisesRegex(CL.Blocked, 'HTTP 301, cannot verify'):
                h.load_robots(path)
        self.assertEqual((set(h.opener.asked), h.robots), ({self.ROBOTS}, None))

    def test_robots_is_read_again_when_it_ages_out_during_a_poll(self):
        src, path = self.cached(23)
        spec, h, db = src
        h.load_robots(path)
        h.opener.answers['https://ex.test/feed'] = feed('https://ex.test/a/0', 'https://ex.test/a/1')
        spec['poll'] = [('rss', '/feed', {})]
        fetch = h.get

        def get(url, **kw):
            got = fetch(url, **kw)
            if url.endswith('/a/0'):  # a slow poll: two hours pass
                h.robots_loaded_at -= 2 * 3600
                os.utime(path, (h.robots_loaded_at,) * 2)
            return got
        h.get = get
        CL.run_poll(*src)
        self.assertEqual([db.status(f'https://ex.test/a/{i}') for i in range(2)], ['stored', 'robots_disallowed'])


class SharedLimitTests(CollectorCase):
    GROUP = ['aaj', 'aaj_english', 'brecorder_urdu', 'business_recorder']

    def until(self, db):
        return float(db.get('blocked_until') or 0)

    def loop_once(self, spec):
        """Run the Source's thread until it has nothing to do but wait."""
        CL.STOP.clear()
        self.addCleanup(CL.STOP.clear)
        with mock.patch.object(CL, 'sleep_stop', lambda _s: CL.STOP.set()):
            CL.source_loop(spec)

    def test_the_four_sites_start_at_15_seconds_and_slow_down_from_there(self):
        self.assertEqual(sorted(s['key'] for s in S.SOURCES if s.get('shared_limit') == 'recorder'), self.GROUP)
        for spec in S.SOURCES:
            _spec, h, db = self.source(spec['key'], {'https://ex.test/x': 429})
            h.min_gap = spec.get('min_gap', 0)
            want = 15 if spec['key'] in self.GROUP else 2
            self.assertEqual((h.delay_for('poll'), h.delay_for('robots')), (want, want), spec['key'])
        with self.assertRaises(CL.Blocked):
            h.get('https://ex.test/x')
        self.assertEqual(h.delay_for('poll'), 15)
        self.after_the_pause(h)
        h.min_gap = 15
        db.set('gap_floor', 0)
        with self.assertRaises(CL.Blocked):
            h.get('https://ex.test/x')
        self.assertEqual(h.delay_for('poll'), 30)  # 15 s was already too fast

    def test_a_429_pauses_the_whole_group_and_nobody_else(self):
        specs = [dict(self.source(k)[0], host='ex.test' if k == 'a' else f'{k}.test', shared_limit=group, poll=[('rss', '/feed', {})])
                 for k, group in (('a', 'g'), ('b', 'g'), ('c', 'g'), ('other', None))]
        longer = time.time() + 9 * 3600
        dbs = {s['key']: CL.SourceDB(s['key']) for s in specs}
        for db in dbs.values():
            self.addCleanup(db.conn.close)
        dbs['c'].set('blocked_until', longer)
        site = Site({'https://ex.test/robots.txt': 404, 'https://ex.test/feed': (429, {'retry-after': '7200'}, b'')})
        with mock.patch.object(CL, 'SOURCES', specs), mock.patch.object(P.urllib.request, 'build_opener', lambda *_a: site):
            self.loop_once(specs[0])
        for key in ('a', 'b'):
            self.assertAlmostEqual(self.until(dbs[key]), time.time() + 7200, delta=30)
            self.assertIn('HTTP 429', dbs[key].get('blocked_reason'))
        self.assertAlmostEqual(self.until(dbs['c']), longer, delta=1)  # a longer pause is never cut short
        self.assertEqual(self.until(dbs['other']), 0)

    def test_sources_on_one_host_stop_together_whatever_the_reason(self):
        specs = [dict(self.source(k)[0], host=host, poll=[('rss', '/feed', {})])
                 for k, host in (('a', 'ex.test'), ('b', 'ex.test'), ('other', 'other.test'))]
        dbs = {s['key']: CL.SourceDB(s['key']) for s in specs}
        for db in dbs.values():
            self.addCleanup(db.conn.close)
        dbs['a'].set('gap_floor', 30)
        site = Site({'https://ex.test/robots.txt': 403})
        with mock.patch.object(CL, 'SOURCES', specs), mock.patch.object(P.urllib.request, 'build_opener', lambda *_a: site):
            self.loop_once(specs[0])
        self.assertGreater(self.until(dbs['b']), time.time() + 3600)
        self.assertIn('403', dbs['b'].get('blocked_reason'))
        self.assertEqual(float(dbs['b'].get('gap_floor')), 30)
        self.assertEqual(self.until(dbs['other']), 0)

    def test_refusals_in_a_row_count_for_the_host_whoever_asked(self):
        no, yes = 'https://ex.test/no', 'https://ex.test/yes'
        a, b = (self.source(key, {no: 403})[1] for key in 'ab')
        b.site = a.site
        a.get(no)
        b.get(yes)
        a.get(no)  # the host has answered in between
        a.get(yes)
        b.get(no)
        with self.assertRaisesRegex(CL.Blocked, 'two requests in a row'):
            a.get(no)

    def test_a_source_in_the_middle_of_a_poll_stops_when_its_group_is_paused(self):
        _spec, h, db = self.source()
        h.get('https://ex.test/a/0')
        db.pause(time.time() + 3600, 'HTTP 429 elsewhere')
        with self.assertRaises(CL.Blocked) as got:
            h.get('https://ex.test/a/1')
        self.assertAlmostEqual(got.exception.seconds, 3600, delta=30)
        self.assertEqual((got.exception.reason, h.opener.asked), ('HTTP 429 elsewhere', ['https://ex.test/a/0']))


def dawn_page(story, title='A headline'):
    """A made-up page in Dawn's markup: the story's own container, then teasers for other stories."""
    teaser = ('<article class="story box"><h2 class="story__title"><a>Another story</a></h2><div class="story__excerpt">'
              '<p>An editorial about something else entirely, long enough to be taken for the story when there is none. '
              'It goes on for a second sentence, as such teasers do.</p></div></article>')
    return (f'<html><head><title>{title}</title></head><body><main><article class="story relative single">'
            f'<div class="template__header"><h2 class="story__title"><a>{title}</a></h2><figure><figcaption class="media__caption">{title}'
            f'</figcaption></figure></div><div class="template__main">{story}</div></article>{teaser * 3}</main></body></html>')


def container(inner):
    return f"<div class='story__content  pt-1'>{inner}</div>"


class StoryContainerTests(CollectorCase):
    STORY = ''.join(f'<p>Paragraph {i} of the story, with enough words in it to be taken for one.</p>' for i in range(8))

    def gated(self, html, source='dawn'):
        return G.apply_gates(source, 'en', 'https://www.dawn.com/news/1', EW._job((source, html, 'https://www.dawn.com/news/1'))[0])

    def test_a_dawn_page_without_a_story_has_no_text(self):
        credit = '<p><em>Published in Dawn, Young World, December 19th, 2026</em></p>'
        for story in (container(''), container(' \n '), '', container('<img src="quiz.jpg">' + credit)):
            self.assertEqual(self.gated(dawn_page(story)), ('', 'gate_dawn_no_story'), story)

    def test_a_dawn_page_keeps_its_own_text_and_nothing_else(self):
        body, gate = self.gated(dawn_page(container(self.STORY)))
        self.assertEqual((gate, body.count('Paragraph'), 'editorial' in body), ('ok', 8, False))
        body = self.gated(dawn_page(container('<p>Two tankers were hit by drones, an agency reports.</p>')))
        self.assertEqual(body, ('Two tankers were hit by drones, an agency reports.', 'ok'))

        def post(text):
            return container('<figure class="media media--tweet"><div><span><blockquote class="twitter-tweet"><p dir="ltr">' + text
                             + ' <a href="https://t.co/x">pic.twitter.com/x</a></p>Ministry (@m) <a>December 18, 2026</a></blockquote></span></div></figure>')
        self.assertEqual(self.gated(dawn_page(post('The ministers before their meeting.'))), ('The ministers before their meeting.', 'ok'))
        self.assertEqual(self.gated(dawn_page(post('تصاویری از نفتکش در تنگه هرمز'))), ('', 'gate_dawn_no_story'))

    def test_a_story_that_comes_in_pieces_is_put_together_without_its_neighbours(self):
        words = 'نن په کلي کې اووه\u200cکلن هلک خپل ښوونځي ته لاړ او ملګري يې هم ورسره وو'
        story = (f'<main><div class="x1_body" data-article-id="202612280001"><p>۱ {words}</p><template id="B:3"></template></div></main>'
                 '<article data-article-id="af-31"><p>بل خبر</p></article>'
                 f'<div hidden id="S:3"><div><p>۲ {words}</p><p><template id="P:4"></template>۴ {words}</p></div></div>'
                 f'<div hidden id="S:4"><b>۳ {words}</b></div><div hidden id="S:5"><p>بل خبر {words}</p></div>')
        body = EW._job(('afintl_pashto', f'<html><body>{story}</body></html>', 'https://ex.test/pa/202612280001'))[0]
        self.assertEqual([ch for ch in body if ch in '۱۲۳۴'], list('۱۲۳۴'))
        self.assertEqual((body.count(words), 'بل خبر' in body), (4, False))
        self.assertEqual(EW._job(('afintl_pashto', f'<html><body>{story}</body></html>', 'https://ex.test/pa/202612280002'))[0], '')

    def test_the_comment_box_is_not_text(self):
        line = 'No comments yet. Be the first to join the discussion!'
        self.assertEqual(G.apply_gates('pakistan_today', 'en', 'u', line), ('', 'empty'))
        self.assertEqual(G.apply_gates('pakistan_today', 'en', 'u', f'Story.\n{line}'), ('Story.', 'ok'))

    def test_stored_articles_are_corrected_once(self):
        os.makedirs(os.path.join(CL.C.DATA, 'text'))
        pages = {'none': dawn_page(container('')), 'story': dawn_page(container(self.STORY)),
                 'brief': dawn_page(container('<p>Two tankers were hit by drones, an agency reports.</p>'))}
        good = self.gated(pages['story'])[0]
        old = {'none': 'An editorial', 'story': good, 'brief': 'Two tankers. An editorial'}
        with open(CL.C.META, 'w') as meta, open(RE.C.TEXT, 'w') as text:
            for name, page in pages.items():
                url, sha = f'https://www.dawn.com/news/{name}', hashlib.sha1(page.encode()).hexdigest()
                CL.write_raw('dawn', sha, page.encode())
                meta.write(json.dumps({'source': 'dawn', 'lang': 'en', 'url_requested': url, 'outcome': 'stored', 'title': name,
                                       'content_type': 'text/html', 'sha1_raw': sha, 'raw_path': f'raw/dawn/{sha}.html.gz'}) + '\n')
                text.write(json.dumps({'source': 'dawn', 'lang': 'en', 'url': url, 'sha1_raw': sha, 'gate': 'ok', 'body_text': old[name]}) + '\n')
            for name, body in (('paper', 'No comments yet. Be the first to join the discussion!'), ('news', 'Story.')):
                text.write(json.dumps({'source': 'pakistan_today', 'lang': 'en', 'url': f'https://p.test/{name}', 'gate': 'ok',
                                       'body_text': body}) + '\n')
        before = os.path.getsize(RE.C.TEXT)
        rows = RE.corrections(['dawn', 'pakistan_today'])
        self.assertEqual({r['url'].rsplit('/')[-1]: (r['gate'], r['body_text']) for r in rows},
                         {'none': ('gate_dawn_no_story', ''), 'brief': ('ok', 'Two tankers were hit by drones, an agency reports.'),
                          'paper': ('empty', '')})
        self.assertEqual(os.path.getsize(RE.C.TEXT), before)  # looking changes nothing
        RE.append(rows, mock.MagicMock())
        self.assertEqual(RE.corrections(['dawn', 'pakistan_today']), [])


    def test_stored_times_are_corrected_from_the_page_and_the_listing(self):
        os.makedirs(os.path.join(CL.C.DATA, 'text'))
        at = {'late': '2026-01-16T00:25:59+00:00', 'right': '2026-12-16T00:25:59+00:00'}
        with open(CL.C.META, 'w') as meta, open(RE.C.TEXT, 'w') as text:
            for name, raw in at.items():
                page = f'<meta property="article:published_time" content="{raw}">'.encode()
                sha = hashlib.sha1(page).hexdigest()
                stored = CL.write_raw('ninety_two_urdu', sha, page)
                url = f'https://urdu.92newshd.tv/{name}'
                row = {'source': 'ninety_two_urdu', 'lang': 'ur', 'title': name, 'sha1_raw': sha, 'published_at_utc': raw[:19] + 'Z'}
                meta.write(json.dumps(row | {'url_requested': url, 'outcome': 'stored', 'content_type': 'text/html',
                                             'raw_path': stored}) + '\n')
                text.write(json.dumps(row | {'url': url, 'gate': 'ok', 'body_text': 'Story.', 'day_pkt': raw[:10]}) + '\n')
        rows = RE.dates(['ninety_two_urdu'])
        self.assertEqual([(r['title'], r['published_at_utc'], r['day_pkt'], r['body_text']) for r in rows],
                         [('late', '2026-01-15T19:25:59Z', '2026-01-16', 'Story.')])
        RE.append(rows, mock.MagicMock())
        self.assertEqual(RE.dates(['ninety_two_urdu']), [])

    def test_stored_headlines_that_are_cut_or_in_english_are_repaired(self):
        os.makedirs(os.path.join(CL.C.DATA, 'text'))
        cases = {'cut': ('Two tankers were hit …', 'en', 'Two tankers were hit by drones'), 'english': ('Meta Title Two tankers', 'ur', 'دو ٹینکرز پر حملہ'),
                 'fine': ('دو ٹینکرز', 'ur', 'دو ٹینکرز پر حملہ'), 'no better': ('Two tankers ...', 'en', 'Two tankers ...'),
                 'bare': ('Trump s strikes', 'en', 'Trump’s strikes')}
        sha = {}
        with open(CL.C.META, 'w') as meta, open(RE.C.TEXT, 'w') as text:
            for name, (title, lang, heading) in cases.items():
                page = f'<html><head><title>{title}</title></head><body><h1>{heading}</h1></body></html>'.encode()
                sha[name] = hashlib.sha1(page).hexdigest()
                stored = CL.write_raw('naibaat', sha[name], page)
                row = {'source': 'naibaat', 'lang': lang, 'title': title, 'sha1_raw': sha[name]}
                meta.write(json.dumps(row | {'outcome': 'stored', 'content_type': 'text/html', 'raw_path': stored}) + '\n')
                text.write(json.dumps(row | {'url': f'https://n.test/{name}', 'gate': 'ok', 'body_text': 'Story.'}) + '\n')
        rows = RE.titles(['naibaat'])
        self.assertEqual({r['sha1_raw']: (r['title'], r['body_text']) for r in rows},
                         {sha[n]: (cases[n][2], 'Story.') for n in ('cut', 'english', 'bare')})
        saved = os.path.join(CL.C.DATA, 'saved.jsonl')
        RE.save(saved, rows, RE.digests(['naibaat']))
        with open(RE.C.TEXT, 'a') as text:  # the collector goes on while the lines wait
            text.write(json.dumps({'source': 'naibaat', 'lang': 'en', 'url': 'https://n.test/cut', 'title': 'Newer', 'sha1_raw': 'newer', 'gate': 'ok'}) + '\n')
        self.assertEqual({r['sha1_raw'] for r in RE.load(saved)}, {sha['english'], sha['bare']})
        RE.append(RE.load(saved), mock.MagicMock())
        self.assertEqual((RE.titles(['naibaat']), RE.load(saved)), ([], []))


    def test_texts_are_added_where_the_file_ends_by_our_own_count(self):
        """In append mode, the system says where that is. On the folder shared with the Mac that was sometimes wrong, and
        lines were written over."""
        class Enough(Exception):
            pass
        d = CL.C.DATA
        with mock.patch.multiple(CL.C, RAW=os.path.join(d, 'raw'), COVERAGE=d, LOGS=d, EXTRACT_OFFSET=os.path.join(d, 'offset.json'),
                                 USAGE_FILE=os.path.join(d, 'usage.json')), \
                mock.patch.multiple(EW, LOG=os.path.join(d, 'extract.log'), new_pool=mock.MagicMock()), \
                mock.patch.object(EW.time, 'sleep', side_effect=Enough), \
                mock.patch.object(CL.C.os, 'pwrite', wraps=os.pwrite) as write:
            for n in (1, 2):
                item = f'<description>{"Text. " * 9}{n}</description>'.encode()
                raw = CL.write_raw('s', hashlib.sha1(item).hexdigest(), item)
                CL.append_jsonl(CL.C.META, {'source': 's', 'lang': 'en', 'url_requested': f'https://ex.test/{n}', 'feed_item': True,
                                            'raw_path': raw, 'outcome': 'stored'})
                with self.assertRaises(Enough):  # nothing is left to extract
                    EW.main()
            with open(CL.C.TEXT, 'rb') as f:
                lines = f.readlines()
        self.assertEqual([json.loads(line)['url'] for line in lines], ['https://ex.test/1', 'https://ex.test/2'])
        self.assertLessEqual({(lines[0], 0), (lines[1], len(lines[0]))}, {call.args[1:] for call in write.call_args_list})

    def test_a_damaged_page_is_noted_and_does_not_stop_the_rest(self):
        page = b'<p>Story.</p>' * 50
        raw = CL.write_raw('s', hashlib.sha1(page).hexdigest(), page)
        path, log = os.path.join(CL.C.DATA, raw), os.path.join(CL.C.DATA, 'extract.log')
        with open(path, 'rb') as f:
            data = f.read()
        for damaged in (data[:-9], data[:15] + b'\xff' * 9 + data[24:], b'not gzip'):
            with open(path, 'wb') as f:
                f.write(damaged)
            with mock.patch.object(EW, 'LOG', log):
                self.assertEqual(EW.process_row({'source': 's', 'raw_path': raw}, None, Counter()), (None, None))
        with open(log) as f:
            self.assertEqual(f.read().count('CAN NOT READ ' + raw), 3)


class RequestLogTests(unittest.TestCase):
    def test_gaps_come_from_robots_the_source_and_earlier_429s(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ('robots', 'logs'):
                os.mkdir(os.path.join(d, name))
            for host, text in (('ummat.net', 'User-agent: other\nCrawl-delay: 60\n\nUser-agent: *\nCrawl-delay: 10'), ('www.aaj.tv', '')):
                with open(os.path.join(d, 'robots', f'{host}.txt'), 'w') as f:
                    f.write(text)
            rows = []

            def log(host, *steps):
                at = 1000.0
                for gap, kind, status in steps:
                    at += gap
                    rows.append({'ts': at, 'host': host, 'kind': kind, 'status': status, 'url': f'https://{host}/{at}'})
            log('ummat.net', (0, 'poll', 200), (10, 'poll', 200), (9, 'poll', 200))
            log('www.aaj.tv', (0, 'poll', 200), (15, 'archive', 429), (3600, 'poll', 200), (15, 'poll', 200), (30, 'poll', 200))
            log('plain.test', (0, 'poll', 200), (2, 'poll', 200), (2, 'archive', 200), (5, 'archive', 200))
            with open(os.path.join(d, 'logs', 'requests.jsonl'), 'w') as f:
                f.writelines(json.dumps(r) + '\n' for r in rows)
            _rows, _gaps, late = CR.check(d)
            self.assertEqual(late, {('ummat.net', 'poll'): 1, ('www.aaj.tv', 'poll'): 1, ('plain.test', 'archive'): 1})
            # a 429 from before Sources had a gap of their own raised it to 15 s only
            self.assertEqual(CR.check(d, since=1018)[2], {('ummat.net', 'poll'): 1})


class SpeedTests(unittest.TestCase):
    """Python's regex engine holds the interpreter lock, so one slow page would stall every Source."""

    def quick(self, work):
        start = time.process_time()
        got = work()
        self.assertLess(time.process_time() - start, 2)
        return got

    def test_feed_and_sitemap_blocks_are_found_as_the_patterns_found_them(self):
        parts = ['<item>', '<item rdf:about="x">', '<item\n>', '<items>', '<item', '</item>', '</item >', '<ITEM>', ' ', 'text', '>', '<',
                 '<link>', ' https://ex.test/1 ', '</link>', '<![CDATA[ a & b ]]>', '\n']
        pick = random.Random(7)
        texts = ['', feed('https://ex.test/a')[2].decode()] + [''.join(pick.choices(parts, k=pick.randint(1, 30))) for _ in range(3000)]
        for text in texts:
            self.assertEqual(D.blocks(text, 'item', attrs=True), re.findall(r'<item(?:\s[^>]*)?>(.*?)</item>', text, re.S), text)
            self.assertEqual(D.blocks(text, 'item'), re.findall(r'<item>(.*?)</item>', text, re.S), text)
            old = re.search(r'<link>\s*(.*?)\s*</link>', text, re.S)
            self.assertEqual(D.inner(text, 'link'), D.unesc(old.group(1)) if old else None, text)

    def test_unclosed_feed_and_sitemap_tags_are_read_quickly(self):
        n = 100000
        for tag in ('<item>', '<item ', '<item>\n'):
            self.assertEqual(self.quick(lambda: D.blocks(tag * n, 'item', attrs=True)), [])
        self.assertEqual(self.quick(lambda: D.urlset_entries('<url>' * n)), [])
        self.assertEqual(self.quick(lambda: D.index_children('<sitemap>' * n)), [])
        self.assertEqual(self.quick(lambda: D.urlset_entries('<url><loc>' + ' ' * n + '</url>')), [])
        slow = '<item><link>' + ' ' * n + '<title>' * n + '</item>'
        h = FakeHost({'https://ex.test/feed': slow})
        self.assertEqual(self.quick(lambda: R.poll_route(h, ('rss', '/feed', {}), datetime.now(timezone.utc), [])), [])

    def test_open_elements_are_tracked_as_a_plain_search_would(self):
        case = self

        class Checked(X.PageParser):
            """Keeps the list of open elements the slow way, and compares after every tag."""
            def __init__(self):
                super().__init__()
                self.open = []

            def handle_starttag(self, tag, attrs):
                super().handle_starttag(tag, attrs)
                if tag not in X.VOID_TAGS:
                    self.open.append((tag, 'post_content' in dict(attrs).get('class', '').split()))
                case.assertEqual(self._stack, self.open)
                if tag == 'p' and not self._skip:
                    case.assertEqual(self._p_in_post, any(post for _, post in self.open))

            def handle_endtag(self, tag):
                super().handle_endtag(tag)
                at = next((i for i in range(len(self.open) - 1, -1, -1) if self.open[i][0] == tag), None)
                if at is not None:
                    del self.open[at:]
                case.assertEqual(self._stack, self.open)

        parts = ['<div>', '<div class="x post_content">', '</div>', '<p>', '</p>', '<span class="post_content">', '</span>', '<b>', '</b>',
                 '<br>', '<article>', '</article>', '<nav>', '</nav>', 'text ', '</i>', '<img/>', '<p/>']
        pick = random.Random(7)
        for _ in range(1500):
            page = Checked()
            page.feed(''.join(pick.choices(parts, k=40)))
            page.close()

    def test_unclosed_page_tags_are_read_quickly(self):
        n = 60000
        for html in ('<div><p>' * n, '<div>' * n + '</b>' * n, '<div class="post_content"><p>x</p>' * n):
            self.quick(lambda: X.PageParser().feed(html))
        self.assertIsNone(self.quick(lambda: X.jsonld_article('<script ' * n)))
        self.assertIsNone(self.quick(lambda: X.jsonld_article('<script type="application/ld+json">' * n)))

    def test_json_ld_is_found_as_the_pattern_found_it(self):
        old = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
        parts = ['<script', '<SCRIPT ', ' type="application/ld+json"', "type='application/LD+json'", ' async', '>', '{}', '</script>',
                 '</Script>', '<b>', ' ', 'type=', '"']
        pick = random.Random(7)
        for _ in range(5000):
            text = ''.join(pick.choices(parts, k=pick.randint(1, 25)))
            self.assertEqual(X.jsonld_blocks(text), old.findall(text), text)


class TextTests(unittest.TestCase):
    def body(self, source, html):
        page = X.PageParser(source)
        page.feed(html)
        return X.choose_body(page, None, source)[1]

    def test_body_is_the_source_container_only(self):
        html = ('<div class="caption-field"><p>A picture caption.</p></div>'
                '<div class="field field-name-body x"><div><p>First.</p></p><p>Second.</p></div></div><p>Footer.</p>')
        self.assertEqual(self.body('independent_urdu', html), 'First.\nSecond.')
        self.assertEqual(self.body('express_urdu', '<span class="story-text"><p>One.</p><div></div></p><p>Two.</p></span>'
                                   '<p>Related.</p>'), 'One.\nTwo.')
        self.assertEqual(self.body('bol', '<div class="post_content"><p>Bol.</p></div><p>Teaser.</p>'), 'Bol.')

    def test_site_furniture_lines_are_dropped_for_their_source_only(self):
        text = 'Body line.\n\t\nSee more ProPakistani stories in Search.'
        self.assertEqual(G.apply_gates('propakistani', 'en', 'u', text), ('Body line.', 'ok'))
        promo = 'متن۔\nاس سیکشن میں متعلقہ حوالہ پوائنٹس شامل ہیں (Related Nodes field)'
        self.assertEqual(G.apply_gates('independent_urdu', 'ur', 'u', promo), ('متن۔', 'ok'))
        self.assertEqual(G.apply_gates('mm_news', 'en', 'u', 'For the latest news, follow us')[1], 'ok')
        self.assertEqual(G.apply_gates('aaj_english', 'en', 'u', 'Body.\nFor the latest news, follow us on X.')[0], 'Body.')
        self.assertEqual(G.clean_body('urdupoint_en', 'CITY, (UrduPoint / Pakistan Point News - 1st Jan, 2026) Text'),
                         'CITY: Text')
        self.assertEqual(G.clean_body('urdupoint_ur', 'سبی (اُردو پوائنٹ اخبارتازہ ترین۔ 28 دسمبر2026ء) متن'), 'سبی: متن')
        self.assertEqual(X.dateline('PALM BEACH: Text'), 'PALM BEACH')

    def test_pages_with_only_the_site_s_own_text_are_empty(self):
        for source, lang, text in (('quetta_voice', 'en', 'You May Also Like\nQuetta Voice is an English Daily covering all'),
                                   ('daily_ittehad', 'en', 'Subscribe to Updates\nGet the latest creative news from FooBar about art\n'
                                                           'Related Posts\nDaily Ittehad is your go-to source for news.'),
                                   ('awam_quetta', 'ur', 'ویمن یونیورسٹی کوئٹہ ٹینڈر، ڈیجیٹل لائبریری'),
                                   ('daily_6am', 'en', '- © 2025 – Daily 6 AM Newspaper. All Rights Reserved.\nSubscribe to Updates'),
                                   ('daily_independent', 'en', 'Independent report'),
                                   ('mithankot', 'ur', 'یہ خبر بھی پڑھیں: راجن پور میں اجلاس')):
            self.assertEqual(G.apply_gates(source, lang, 'u', text), ('', 'empty'))
            self.assertEqual(G.apply_gates(source, lang, 'u', f'کوئٹہ میں خبر\n{text}')[1], 'ok')

    def test_text_that_is_not_sindhi_is_dropped_from_sindhi_sources(self):
        sindhi, urdu = 'ڪراچي ۾ ٽريلر جي ٽڪر ۾ مرد ۽ عورت فوت', 'کراچی میں ٹریلر کی ٹکر سے مرد اور عورت جاں بحق'
        self.assertEqual(G.apply_gates('sindh_voice', 'sd', 'u', sindhi + '\nSign in to your account'), (sindhi, 'ok'))
        self.assertEqual(G.apply_gates('sindh_voice', 'sd', 'u', urdu), ('', 'gate_sd_not_sindhi'))
        self.assertEqual(G.apply_gates('sindh_voice', 'sd', 'u', 'English only'), ('', 'gate_sd_arabic_below_0.5'))
        self.assertEqual(G.apply_gates('voice_of_sindh', 'sd', 'u', sindhi + '\nhttps://x.test/%d9')[0], sindhi)
        self.assertEqual(G.apply_gates('aaj', 'ur', 'u', urdu), (urdu, 'ok'))

    def test_values_that_no_file_or_clock_can_hold(self):
        page = '<script type="application/ld+json">{"@type": "NewsArticle", "headline": "Rain \\ud83c\\udf27 and \\ud83d"}</script>'
        self.assertEqual(X.jsonld_article(page)['headline'], 'Rain 🌧 and ')
        began = time.time()
        X.clean_text('<' * 100_000)
        self.assertLess(time.time() - began, 2)

    def test_a_page_with_an_odd_year_gets_the_day_of_the_list(self):
        listed = {'hint_source': 'listing_day', 'hint_raw': '2026-12-20', 'hint_utc': R.listing_day('2026-12-20')}
        for odd in ('0001-01-01T00:00:00', '0001-01-01T00:00:00Z', '9999-12-31T23:59:59', '9999-12-31T23:59:59Z', '1970-01-01',
                    f'{today().year + 2}-01-01', 'Thu, 01 Jan 1970 00:00:00 GMT'):
            self.assertEqual(X.pick_published('https://ex.test/1', {'datePublished': odd}, X.PageParser(), listed)[1], 'listing_day', odd)
        for fine in ('2000-01-01', f'{today().year + 1}-01-01T00:00:00Z'):
            self.assertIsNotNone(X.parse_dt(fine), fine)

    def test_text_in_another_language_is_dropped_from_pashto_and_balochi_sources(self):
        urdu = 'کراچی میں ٹریلر کی ٹکر سے مرد اور عورت جاں بحق۔ 28 دسمبر 2026ء کو واقعہ پیش آیا'
        pashto, balochi = 'په پېښور کې نن سهار ساړه زيات شول', 'مرچی کوئٹہ ءَ موسم سارت اِنت ءُ مردم لوگ ءِ تہا اَنت'
        for source, lang, text, reason in (('khyber_pashto', 'ps', pashto, 'gate_ps_not_pashto'),
                                           ('tbp_balochi', 'bal', balochi, 'gate_bal_not_balochi')):
            self.assertEqual(G.apply_gates(source, lang, 'u', text), (text, 'ok'))
            self.assertEqual(G.apply_gates(source, lang, 'u', urdu), ('', reason))
            self.assertEqual(G.apply_gates(source, lang, 'u', 'English only'), ('', f'gate_{lang}_arabic_below_0.5'))

    def test_a_publisher_abroad_must_name_a_place_in_pakistan(self):
        def gate(text, source='afintl_pashto'):
            return G.apply_gates(source, 'ps', 'u', text)[1]
        self.assertEqual({gate(t) for t in ('پوليسو په کوټې کې درې تنه ونيول', 'هغه له پېښوره کابل ته لاړ', 'په شمالي وزيرستان کې بريد وشو',
                                            'د خيبر پښتونخوا حکومت وويل چې ګډ کار به کوي')}, {'ok'})
        self.assertEqual({gate(t) for t in ('د پاکستان د دفاع وزير خبرداری ورکړ', 'په کندهار کې درې تنه ونيول شول', 'ښځې په باغ کې ناستې وې')},
                         {'gate_abroad_no_place_in_pakistan'})
        self.assertEqual(gate('په کندهار کې درې تنه ونيول شول', 'khyber_pashto'), 'ok')

    def test_a_listing_gives_the_time_a_page_leaves_out(self):
        listed = {'hint_source': 'api', 'hint_raw': '2026-12-28T15:33:00', 'hint_utc': X.parse_dt('2026-12-28T15:33:00Z')}
        def pick(date, hint=listed):
            return X.pick_published('https://ex.test/1', {'datePublished': date}, X.PageParser(), hint)[1:]
        self.assertEqual(pick('2026-12-28'), ('api', listed['hint_utc']))
        self.assertEqual(pick('2026-12-28T09:10:00+05:00')[0], 'jsonld')  # the page has a time of its own
        self.assertEqual(pick('2026-12-27')[0], 'jsonld')  # another day: the page is right
        self.assertEqual(pick('2026-12-28', dict(listed, hint_source='listing_day'))[0], 'jsonld')

    def test_a_day_without_a_time_gets_the_listing_s_time_also_when_the_site_keeps_utc(self):
        def day(listed, stated='2026-12-28'):
            listed = X.parse_dt(listed, X.UTC)
            raw, _, dt = X.pick_published('https://ex.test/1', {'datePublished': stated}, X.PageParser(),
                                          {'hint_source': 'api', 'hint_utc': listed, 'hint_raw': 'api'})
            return raw, dt.astimezone(X.PKT).strftime('%d %H:%M')
        self.assertEqual(day('2026-12-28T10:00:00'), ('api', '28 15:00'))
        self.assertEqual(day('2026-12-28T20:32:49'), ('api', '29 01:32'))  # the page's 28th is the day in UTC
        self.assertEqual(day('2026-12-27T20:00:00'), ('api', '28 01:00'))
        self.assertEqual(day('2026-12-30T10:00:00'), ('2026-12-28', '28 00:00'))

    def test_ninety_two_news_wrote_pakistan_time_as_utc_until_november(self):
        def at(raw, host='urdu.92newshd.tv'):
            page = X.PageParser()
            page.feed(f'<meta property="article:published_time" content="{raw}">')
            return X.pick_published(f'https://{host}/2026/01/16/x', None, page, {})[2].isoformat()
        self.assertEqual(at('2026-01-16T00:25:59+00:00'), '2026-01-15T19:25:59+00:00')  # 00:25 on the 16th in Pakistan
        self.assertEqual(at('2026-12-16T00:25:59+00:00'), '2026-12-16T00:25:59+00:00')
        self.assertEqual(at('2026-01-16T00:25:59+00:00', 'ex.test'), '2026-01-16T00:25:59+00:00')

    def test_a_cut_headline_gives_way_to_the_whole_one(self):
        page = X.PageParser()
        page.feed('<meta property="og:title" content="A long headline told in full">')
        self.assertEqual(X.best_title({'headline': 'A long headline ...'}, page), 'A long headline told in full')
        self.assertEqual(X.best_title({'headline': 'Short\n headline'}, page), 'Short headline')
        page.feed('<h2 class="zm-post-title h2">Long, with commas, told in full</h2>')
        page.meta['og:title'] = 'Long with commas told in full'
        self.assertEqual(X.best_title({'headline': 'Long, with commas, ...'}, page), 'Long, with commas, told in full')

    def test_the_headline_keeps_the_punctuation_of_the_page(self):
        def title(headline, h1):
            page = X.PageParser()
            page.feed(f'<h1>{h1}</h1>')
            return X.best_title({'headline': headline}, page)
        self.assertEqual(title('Trump s strikes kill 75 000', 'Trump&#8217;s strikes kill 75,000'), 'Trump’s strikes kill 75,000')
        self.assertEqual(title('A road reopens -', 'A road reopens'), 'A road reopens')
        self.assertEqual(title('A road reopens', 'Published on 1 January'), 'A road reopens')
        self.assertEqual(title('A road reopens', ''), 'A road reopens')

    def test_the_site_name_is_no_part_of_a_headline(self):
        def title(headline, h1, site='', page_title=''):
            page = X.PageParser()
            page.feed(f'<meta property="og:site_name" content="{site}"><title>{page_title}</title><h1>{h1}</h1>')
            return X.best_title({'headline': headline}, page)
        self.assertEqual(title('A road reopens &#45; Daily Name', 'A road reopens', 'Daily Name'), 'A road reopens')
        self.assertEqual(title('Fog - Your Partner | Daily Name', 'Fog', 'Your Partner | Daily Name'), 'Fog')
        self.assertEqual(title('Daily Name - A road reopens after', 'A road reopens after snow', 'Daily Name', 'A road reopens after snow | Daily'), 'A road reopens after snow')
        self.assertEqual(title('A road reopens', 'A road reopensPublished on: 1 January', 'Daily Name', 'A road reopens'), 'A road reopens')
        self.assertEqual(title('A road reopens after snow | dailyname', 'A road reopens after snow'), 'A road reopens after snow')
        self.assertEqual(title('Daily Name - A road reopens after snow', 'Daily Name'), 'Daily Name - A road reopens after snow')
        self.assertEqual(title('Fog - rain - snow', 'Weather', 'Daily Name'), 'Fog - rain - snow')
        self.assertEqual(title('A road reop…', 'A road reop…', 'Daily Name', 'A road reop… | Daily Name'), 'A road reop…')

    def test_the_day_beside_a_link_is_read_in_every_form_the_listings_use(self):
        for text in ('2026-12-28', '28/12/2026', 'Dec 28, 2026', ' 28 Dec, 2026 ', 'دسمبر ۲۸, ۲۰۲۶'):
            self.assertEqual(R.listing_day(text), datetime(2026, 12, 27, 19, tzinfo=timezone.utc), text)
        self.assertIsNone(R.listing_day('yesterday'))

    def test_the_first_post_sitemap_has_no_number(self):
        kids = [{'loc': f'https://ex.test/post-sitemap{n}.xml'} for n in ('', '2', '3')] + [{'loc': 'https://ex.test/page.xml'}]
        got = R._sort_children(kids, r'/post-sitemap(\d*)\.xml$', 'number_desc')
        self.assertEqual([k['loc'][-5] for k in got], ['3', '2', 'p'])


class LinesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.path = os.path.join(folder, 'lines.jsonl')

    def read(self):
        with open(self.path, 'rb') as f:
            return f.read()

    def test_lines_are_added_after_what_is_there_and_a_half_line_is_ended_first(self):
        with open(self.path, 'wb') as f:
            f.write(b'one\ntw')
        lines = CL.C.Lines(self.path)
        lines.add(b'three\n')
        lines.add(b'four\n')
        self.assertEqual(self.read(), b'one\ntw\nthree\nfour\n')
        self.assertEqual(CL.C.Lines(self.path).end, len(self.read()))

    def test_the_end_is_counted_here_and_not_asked_for(self):
        lines = CL.C.Lines(self.path)
        lines.add(b'one\n')
        with mock.patch.object(CL.C.os, 'fstat', side_effect=AssertionError):  # it may be out of date
            lines.add(b'two\n')
        self.assertEqual(self.read(), b'one\ntwo\n')

    def test_a_line_that_did_not_fit_is_replaced_by_the_next(self):
        lines, write = CL.C.Lines(self.path), os.pwrite
        lines.add(b'one\n')

        def full(fd, data, at):
            if len(data) > 4:
                return write(fd, data[:4], at)
            raise OSError(28, 'No space left on device')
        with mock.patch.object(CL.C.os, 'pwrite', full), self.assertRaises(OSError):
            lines.add(b'12345678')
        lines.add(b'two and more\n')
        self.assertEqual(self.read(), b'one\ntwo and more\n')

    def test_lines_of_many_threads_all_arrive_whole(self):
        write = os.pwrite

        def slowly(fd, data, at):  # leaves the others time to come in between
            time.sleep(0.001)
            return write(fd, data, at)

        def work(t):
            for i in range(10):
                CL.C.add_lines(self.path, f'{t} {i} {"x" * (i * 7 % 40)}|\n'.encode())
        threads = [threading.Thread(target=work, args=(t,)) for t in range(10)]
        with mock.patch.object(CL.C.os, 'pwrite', slowly):
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        rows = self.read().decode().splitlines()
        self.assertTrue(all(r.endswith('|') for r in rows))
        self.assertEqual(len({tuple(r.split()[:2]) for r in rows}), 100)

    def test_half_an_emoji_costs_no_line(self):
        with mock.patch.object(CL, 'USAGE'):
            CL.append_jsonl(self.path, {'title': 'Rain \ud83c'})
            CL.append_jsonl(self.path, {'title': 'Sun'})
        self.assertEqual([json.loads(line)['title'] for line in self.read().splitlines()], ['Rain ?', 'Sun'])


class SourceListTests(unittest.TestCase):
    def test_publishers_abroad_are_for_languages_with_little_news_at_home(self):
        self.assertEqual([s['key'] for s in S.SOURCES if s.get('abroad') and s['lang'] not in ('ps', 'pnb', 'bal')], [])

    def test_one_entry_per_source_and_host(self):
        for field in ('key', 'name', 'host'):
            values = [s[field] for s in S.SOURCES if field != 'host' or s.get('shared_limit') != 'urdupoint']
            self.assertEqual(len(values), len(set(values)), field)
        self.assertEqual({s['host'] for s in S.SOURCES if s.get('shared_limit') == 'urdupoint'}, {'www.urdupoint.com'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
