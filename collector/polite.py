#!/usr/bin/env python3
"""Polite HTTP client of the collector.

Every HTTP request, including each redirect hop and each robots.txt fetch, goes through Host._send():
  * the request waits until at least `delay` seconds after this host's previous request
    (poll: max(2 s, Crawl-delay); archive: max(5 s, Crawl-delay); a search form: 30 s or more);
  * a Source can have a longer gap of its own, and Sources that share a server pause together (sources.py).
    On one host they do so at once: the pause is set before the next of them may ask;
  * the last request time is kept in the source's state DB, so a restart does not reset the wait;
  * redirects are followed one hop at a time, each through the same wait (urllib never auto-follows);
  * robots.txt is parsed with Protego and checked for every URL and every redirect target;
  * a challenge or block page, a second refusal (401 or 403) in a row, HTTP 429, a 503 that says when to
    come back, or a run of errors raises Blocked. A Retry-After header is waited for, up to 7 days.
A process-wide semaphore caps the number of requests in flight across all hosts.
"""
import contextlib
import http.client
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from email.utils import parsedate_to_datetime

from protego import Protego

UA = 'news-research-collector/0.1 (non-commercial research prototype)'
PRODUCT = 'news-research-collector'
MIN_POLL_DELAY = 2.0
MIN_ARCHIVE_DELAY = 5.0
FORM_DELAY = 30.0  # a search is more work for a site than a page
MAX_BYTES = 16 * 1024 * 1024
MAX_HOPS = 5
MAX_CONSEC_ERR = 10
TIMEOUT_S = 40  # for each read
WHOLE_ANSWER_S = 120  # for all of an answer, headers and all: a site that sends a byte now and then would never time out
REDIRECT_CODES = (301, 302, 303, 307, 308)
BLOCK_MARKERS = (b'just a moment', b'cf-chl', b'challenge-platform', b'request blocked',
                 b'captcha', b'attention required', b'cf-mitigated', b'checking your browser')

GATE = threading.BoundedSemaphore(24)  # requests in flight across all hosts
SITES = {}  # host -> its Site
DAY = 86400
REFUSALS = (401, 403, 406, 451)


class Blocked(Exception):
    """This Source cannot be fetched now. The caller records it and retries after `seconds`.

    `cause` is 'challenge' for a challenge page, which is not asked for again, and 'page' when the page that
    drew the pause gets another try after it. 'limit' is a 429, which also pauses the Sources sharing the limit. 'line' is
    our own connection: nothing is held against the Source or its page."""

    def __init__(self, reason, seconds, cause=''):
        super().__init__(reason)
        self.reason = reason
        self.seconds = seconds
        self.cause = cause


class Site:
    """What the Sources on one host share while the collector runs, because they are one site: it only ever has one request, and
    whatever stops one Source stops the others before their next. After a restart each goes by its own state DB again."""

    def __init__(self):
        self.lock = threading.RLock()  # held for a whole request and until its refusal is noted here
        self.last_req = 0.0
        self.until, self.reason = 0.0, ''  # the pause
        self.refused = None  # whether the last answer was a refusal. None: nobody has asked since the start

    @contextlib.contextmanager
    def alone(self):
        with self.lock:
            try:
                yield
            except Blocked as b:
                until = time.time() + b.seconds
                if b.cause != 'line' and until > self.until:
                    self.until, self.reason = until, b.reason
                raise


class Line:
    """Our own connection to the internet. A site can be out of reach, but when many are within a few minutes, it is us.
    Between two faults of the line, at most four sites failed in ten minutes (29 December 2026, 89 Sources).

    A site can also refuse us by dropping our requests, and mustn't pass for our line because others are out of reach too. Without
    an answer for SILENT_S, while some other site gave one in the last MOMENT_S, it is out of reach itself and left alone like any
    other. In two weeks of requests no site was silent for longer than 96 minutes."""
    SITES, WITHIN_S, WAIT_S = 5, 180, 120
    SILENT_S, MOMENT_S = 7200, 60

    def __init__(self):
        self.lock = threading.Lock()
        self.failed = {}  # host: when it was first and when it was last out of reach, until it answers
        self.answered = float('-inf')  # when any host last answered

    def down(self, host, answered):
        """Note whether this host answered, and say whether the line seems to be down."""
        now = time.monotonic()
        with self.lock:
            if answered:
                self.failed.pop(host, None)
                self.answered = now
                return False
            first, _last = self.failed.get(host, (now, now))
            self.failed[host] = first, now
            if now - first > self.SILENT_S and now - self.answered < self.MOMENT_S:
                return False
            return sum(now - last < self.WITHIN_S for _first, last in self.failed.values()) >= self.SITES


LINE = Line()


class _Connection(ssl.SSLSocket):
    """Gives up on an answer that isn't whole in time. Not by time.time(), which jumps when the computer has slept: an answer
    that was on its way then often still arrives."""
    until = None

    def recv_into(self, *args, **kwargs):
        now = time.monotonic()
        self.until = self.until or now + WHOLE_ANSWER_S
        left = self.until - now
        if left > 0:
            self.settimeout(min(TIMEOUT_S, left))
            try:
                return super().recv_into(*args, **kwargs)
            except TimeoutError:
                if left > TIMEOUT_S:  # this read alone took too long
                    raise
        raise TimeoutError(f'no whole answer after {WHOLE_ANSWER_S} s')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def to_uri(url):
    """Percent-encode spaces and non-ASCII in a URL, leaving existing %XX escapes alone."""
    return urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")


def retry_after(status, headers):
    """Seconds a 429 or 503 asks us to wait, at most 7 days, or 0 when it doesn't say."""
    value = headers.get('retry-after', '').strip() if status in (429, 503) else ''
    try:
        seconds = int(value) if value.isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
    except (TypeError, ValueError, IndexError, OverflowError):
        return 0
    return min(max(0, seconds), 7 * DAY)


def unpacked(body):
    """(a gzip answer unpacked, whether that is all of it). A small one can hold far more than fits in memory, so
    there is an end to it. What isn't gzip, whatever its header says, is returned as it is."""
    if not body.startswith(b'\x1f\x8b'):
        return body, True
    out = b''
    while body and len(out) < MAX_BYTES:
        part = zlib.decompressobj(31)
        try:
            out += part.decompress(body, MAX_BYTES - len(out))
        except zlib.error:
            return out, False
        if not part.eof:
            return out, False
        body = part.unused_data if part.unused_data.startswith(b'\x1f\x8b') else b''
    return out, not body


def next_floor(floor, min_gap):
    """Seconds between requests after a 429: twice the gap that proved too short, from 15 to 120."""
    return min(120.0, max(15.0, 2 * max(floor, min_gap)))


def decode_bytes(body, content_type=''):
    m = re.search(r'charset=([\w\-]+)', content_type or '', re.I)
    if not m:
        m2 = re.search(rb'<meta[^>]+charset=["\']?([\w\-]+)', body[:4096], re.I)
        if m2:
            m = m2
    encs = ([m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)] if m else []) \
        + ['utf-8', 'windows-1256']
    for enc in encs:
        try:
            return body.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return body.decode('utf-8', 'replace')


class Response:
    __slots__ = ('url', 'final', 'status', 'headers', 'body', 'err')

    def __init__(self, url, status, headers, body, err):
        self.url, self.final, self.status = url, url, status
        self.headers, self.body, self.err = headers, body, err

    @property
    def text(self):
        return decode_bytes(self.body, self.headers.get('content-type', ''))


class Host:
    """One Source's host. `kv` is an object with get(key, default) and set(key, value)."""

    def __init__(self, host, kv, reqlog, min_gap=0.0):
        self.host = host
        self.site = SITES.setdefault(host, Site())
        self.min_gap = min_gap          # this Source's own least gap between requests
        self.kv = kv
        self.reqlog = reqlog            # callable(dict) -> None, one line per HTTP request
        self.robots = None
        self.robots_loaded_at = 0.0
        self.crawl_delay = None
        self.mode = 'poll'              # 'poll' or 'archive'; sets the spacing for get()
        self.consec = 0
        self.nreq = 0
        self.page = None                # the address asked for, before any redirect
        self.last = ''                  # what came of it, in a few words
        self.led_to = None              # where a redirect led that wasn't followed
        tls = ssl.create_default_context()
        tls.sslsocket_class = _Connection
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls), _NoRedirect())

    # ---- robots -------------------------------------------------------------------------------
    def load_robots(self, cache_path, max_age=DAY):
        """Use the cached copy while it is younger than max_age; otherwise fetch it fresh. Either way its age
        counts from when it was fetched, which is when the cached file was written."""
        with self.site.alone():  # a robots.txt that can't be read stops the whole site too
            return self._load_robots(cache_path, max_age)

    def _load_robots(self, cache_path, max_age):
        if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < max_age:
            with open(cache_path, encoding='utf-8', errors='replace') as f:
                text = f.read()
        else:
            resp = self.get_raw(f'https://{self.host}/robots.txt', accept='text/plain,*/*;q=0.1',
                                delay=self.delay_for('robots'), kind='robots')
            if resp.err or resp.status is None:
                raise Blocked(f'robots.txt unreachable: {resp.err}', 3600)
            if resp.status in (404, 410):
                text = ''
            elif resp.status == 200:
                if 'html' in resp.headers.get('content-type', '').lower():
                    raise Blocked('robots.txt is served as HTML, cannot verify', DAY)
                text = resp.text
            else:
                raise Blocked(f'robots.txt HTTP {resp.status}, cannot verify',
                              max(DAY, retry_after(resp.status, resp.headers)))
            tmp = cache_path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(text)
            os.replace(tmp, cache_path)
        self.robots = Protego.parse(text)
        self.crawl_delay = self.robots.crawl_delay(PRODUCT)
        self.robots_loaded_at = os.path.getmtime(cache_path)
        return len(text)

    def robots_fresh(self, max_age=DAY):
        return self.robots is not None and time.time() - self.robots_loaded_at < max_age

    def can_fetch(self, url):
        if self.robots is None:
            raise RuntimeError('robots.txt not loaded')
        return self.robots.can_fetch(url, PRODUCT)

    def delay_for(self, mode):
        base = MIN_POLL_DELAY if mode == 'poll' else MIN_ARCHIVE_DELAY
        if mode == 'robots':
            base = MIN_POLL_DELAY
        # gap_floor is set after a 429 and persists in the Source's kv table across restarts
        floor = float(self.kv.get('gap_floor', 0) or 0)
        return max(base, self.crawl_delay or 0.0, floor, self.min_gap)

    # ---- transport ----------------------------------------------------------------------------
    def _send(self, url, accept, delay, hop, kind, form=None):
        with self.site.alone():
            return self._send_alone(url, accept, delay, hop, kind, form)

    def _send_alone(self, url, accept, delay, hop, kind, form):
        last = max(float(self.kv.get('last_req', 0) or 0), self.site.last_req)
        gap = last + delay - time.time()
        if gap > 0:
            time.sleep(gap)
        with GATE:
            t0 = time.time()
            until = float(self.kv.get('blocked_until', 0) or 0)
            if self.site.until > max(t0, until):  # another Source on this host was stopped a moment ago
                raise Blocked(self.site.reason, self.site.until - t0)
            if until > t0:  # another Source that shares our limit was told to slow down
                raise Blocked(self.kv.get('blocked_reason') or 'paused', until - t0)
            self.kv.set('last_req', t0)
            self.site.last_req = t0
            self.nreq += 1
            req = urllib.request.Request(to_uri(url), data=form and form.encode(), headers={  # data makes it a POST
                'User-Agent': UA, 'Accept': accept, 'Accept-Language': 'en,ur;q=0.8'})
            status, headers, body, err = None, {}, b'', None
            try:
                with self.opener.open(req, timeout=TIMEOUT_S) as r:
                    status = r.status
                    headers = {k.lower(): v for k, v in r.headers.items()}
                    try:
                        body = r.read(MAX_BYTES)
                    except http.client.IncompleteRead as e:
                        body = e.partial
                        err = f'IncompleteRead, kept {len(body)}B'
            except urllib.error.HTTPError as e:
                status = e.code
                headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
                try:
                    body = e.read(MAX_BYTES)
                except Exception:
                    body = b''
            except Exception as e:  # network, TLS, timeout
                err = f'{type(e).__name__}: {str(e)[:160]}'
        el = time.time() - t0
        if headers.get('content-encoding', '').lower() == 'gzip' and body:
            body, whole = unpacked(body)
            if not whole and not err:
                err = f'incomplete or oversized gzip, kept {len(body)}B'
        self.reqlog({'ts': round(t0, 3), 'host': self.host, 'kind': kind, 'hop': hop, 'url': url, **({'form': form} if form else {}),
                     'status': status, 'bytes': len(body), 'secs': round(el, 2), 'err': err})
        self.last = err or f'HTTP {status}'
        if LINE.down(self.host, status is not None):
            raise Blocked('our own connection is down', Line.WAIT_S, 'line')
        wait = retry_after(status, headers)
        if status == 429:
            new = next_floor(float(self.kv.get('gap_floor', 0) or 0), self.min_gap)
            self.kv.set('gap_floor', str(new))
            raise Blocked(f'HTTP 429 (rate limited); gap floor now {new:.0f} s', max(3600, wait), 'limit')
        head = body[:12000].lower()
        if any(m in head for m in (b'challenge-platform', b'cf-chl-')) or 'x-amzn-waf-action' in headers or \
           ((status in (401, 403, 503) or 'cf-mitigated' in headers) and
            any(m in head for m in BLOCK_MARKERS)):
            raise Blocked(f'challenge or block page at {url} (HTTP {status}); not bypassed', max(DAY, wait), 'challenge')
        if kind != 'robots':  # load_robots has its own pause for these
            if status == 503 and wait:
                raise Blocked('HTTP 503 (busy); it said when to come back', max(3600, wait), 'page')
            if status in REFUSALS:  # one page may be forbidden; two in a row is the Source refusing us
                again = self.kv.get('refused') if self.site.refused is None else self.site.refused
                self.site.refused = True
                self.kv.set('refused', self.page)
                if again:
                    raise Blocked(f'refused two requests in a row (HTTP {status}); not bypassed', DAY, 'page')
        if status and 200 <= status < 300:  # a redirect may still lead to a refusal
            self.site.refused = False
            if self.kv.get('refused'):
                self.kv.set('refused', '')
        if err or status is None or status >= 400:
            self.consec += 1
            if self.consec >= MAX_CONSEC_ERR:
                self.consec = 0
                raise Blocked(f'{MAX_CONSEC_ERR} consecutive errors', 3600)
        else:
            self.consec = 0
        return Response(url, status, headers, body, err)

    def get_raw(self, url, accept='*/*', delay=None, kind='fetch'):
        """One GET with no robots check (used for robots.txt itself). Returns Response."""
        self.page = url
        return self._send(url, accept, delay if delay is not None else MIN_POLL_DELAY, 0, kind)

    def get(self, url, accept='*/*', mode=None, kind=None, form=None):
        """GET url if robots allows it, following redirects hop by hop.

        With `form`, the fields of a search the site offers its readers (a=1&b=2), it is sent as a POST instead,
        and a redirect is not followed.

        Returns a Response with .final set to the last URL, or None if the URL is off-host,
        disallowed by robots.txt (the URL itself or any redirect target), or redirected off-host. After a
        redirect that wasn't followed, .led_to is its target.
        """
        self.led_to = None
        if self.robots is None:
            raise RuntimeError('robots.txt not loaded')
        if urllib.parse.urlsplit(url).netloc != self.host:
            return None
        if not self.can_fetch(url):
            return None
        mode = mode or self.mode
        delay = self.delay_for(mode)
        kind = kind or mode
        cur, hop = url, 0
        self.page = url
        self.last = 'not requested'
        resp = self._send(cur, accept, max(delay, FORM_DELAY) if form else delay, hop, kind, form)
        while not form and resp.status in REDIRECT_CODES and resp.headers.get('location'):
            if hop == MAX_HOPS:
                break
            loc = urllib.parse.quote(resp.headers['location'].strip(), safe="%/:=&?~#+!$,;'()*[]@")
            nxt = urllib.parse.urljoin(cur, loc)
            p = urllib.parse.urlsplit(nxt)
            if p.netloc != self.host or p.scheme != urllib.parse.urlsplit(url).scheme or not self.can_fetch(nxt):
                self.led_to, self.last = nxt, f'redirect not followed: {nxt[:120]}'
                return None
            hop += 1
            cur = nxt
            resp = self._send(cur, accept, delay, hop, kind)
        resp.final = cur
        return resp
