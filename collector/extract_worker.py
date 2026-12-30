#!/usr/bin/env python3
"""Extraction worker: a separate process that turns stored raw pages into text rows.

It tails the metadata JSONL (offset kept in state/extract_offset.json), reads each stored raw page,
extracts the body with trafilatura (favour precision) and applies gates.py. Independent
Urdu and Express Urdu use the stdlib parser on the page's body element instead: on Independent Urdu a photo
caption came first, and on Express Urdu trafilatura returns nothing. On Dawn trafilatura sees only the story's own
container: a video or cartoon page has nothing in it, and trafilatura then took the teasers beside it. Afghanistan
International's pages go on with whole other stories, so there too it sees only the story's own container.
Extraction runs in a child process with a timeout; a stuck page kills that child, never the fetcher.
Feed-only items (Business Recorder) take their text from the stored feed item.
Writes: text/articles.jsonl. Never prints article text.
"""
import hashlib
import json
import multiprocessing as mp
import os
import re
import sys
import time
import traceback
import zlib
from collections import Counter
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import extract as X  # noqa: E402
import routes as R  # noqa: E402
from gates import apply_gates  # noqa: E402
from pages import read_raw  # noqa: E402
from polite import decode_bytes  # noqa: E402

TRAF_VERSION = 'trafilatura 2.2.0'
TRAF_OPTS = dict(output_format='txt', favor_precision=True, include_comments=False,
                 include_tables=False, include_links=False, include_images=False,
                 with_metadata=False, deduplicate=False)
STDLIB_SOURCES = {'independent_urdu', 'express_urdu'}
# trafilatura gets only the page's body element: by its class (BODY_CLASSES), or by the attribute that holds the
# last part of the Article's address (its classes change with each build of the site)
BODY_ID_ATTR = {'afintl_pashto': 'data-article-id'}
CONTAINER_SOURCES = {'dawn'} | set(BODY_ID_ATTR)
ZWNJ, ZWNJ_STAND_IN = '\u200c', '\ufffc'  # trafilatura drops the first, which would join the two words it stands between
POST_LINK = re.compile(r'(https?://t\.co/|pic\.twitter\.com/)\S+')  # links in an embedded post
EXTRACT_TIMEOUT_S = 30
LOG = os.path.join(C.LOGS, 'extract.log')


def log(msg):
    C.log_line(LOG, msg)


def fill_gaps(tree, story):
    """Put late parts of the story in their places. React sends a page in pieces: <template id="B:3"> or "P:3" marks
    the place of what comes later as <div hidden id="S:3">, and a script moves it there in a browser."""
    late = {e.get('id')[2:]: e for e in tree.iter('div') if (e.get('id') or '').startswith('S:')}
    while (gap := next(story.iter('template'), None)) is not None:
        part = late.pop((gap.get('id') or '')[2:], None)
        gap.tag = 'span'
        if part is not None:
            gap.text = part.text
            gap.extend(list(part))


def from_container(source, html, url):
    """Text of the page's body element alone. Returns (body_text, extractor_name). When there are several, the
    first is the story: the others belong to other stories set into it."""
    import trafilatura
    from lxml import html as lxml_html
    tree = lxml_html.fromstring(html.encode('utf-8'), parser=lxml_html.HTMLParser(encoding='utf-8'))
    id_attr, last_part = BODY_ID_ATTR.get(source), urlsplit(url or '').path.rsplit('/', 1)[-1]
    story = next((e for e in tree.iter() if isinstance(e.tag, str)
                  and (e.get(id_attr) == last_part if id_attr
                       else X.BODY_CLASSES[source] & set((e.get('class') or '').split()))), None)
    if story is None:
        return '', TRAF_VERSION
    if id_attr:
        fill_gaps(tree, story)
    inner = lxml_html.tostring(story, encoding='unicode', with_tail=False)
    body = trafilatura.extract(f'<html><body><article>{inner}</article></body></html>'.replace(ZWNJ, ZWNJ_STAND_IN),
                               url=url, **TRAF_OPTS)
    if body or source != 'dawn':
        return (body or '').replace(ZWNJ_STAND_IN, ZWNJ), TRAF_VERSION
    # An embedded post is all there is, and trafilatura passes over it: its words are the page's caption
    lines = [' '.join(POST_LINK.sub('', p.text_content()).split()) for p in story.iter('p')]
    return '\n'.join(t for t in lines if t and (X.arabic_ratio(t) or 0) < 0.5), 'stdlib_v1'  # Dawn is in English


def _job(args):
    """Runs in a child process. Returns (body_text, extractor_name)."""
    source, html, url = args
    if source in STDLIB_SOURCES:
        page = X.PageParser(source)
        page.feed(html)
        page.close()
        art = X.jsonld_article(html)
        jbody = art.get('articleBody') if art else None
        if isinstance(jbody, list):
            jbody = ' '.join(map(str, jbody))
        _method, text = X.choose_body(page, jbody if isinstance(jbody, str) else None, source)
        return text or '', 'stdlib_v1'
    if source in CONTAINER_SOURCES:
        return from_container(source, html, url)
    import trafilatura
    return (trafilatura.extract(html, url=url, **TRAF_OPTS) or ''), TRAF_VERSION


def new_pool():
    return mp.Pool(1, maxtasksperchild=300)


def read_new_rows(offset, limit=500):
    """Complete JSONL lines after offset. Returns (list of (end_offset, bytes), offset_after)."""
    out = []
    if not os.path.exists(C.META):
        return out
    with open(C.META, 'rb') as f:
        f.seek(offset)
        while len(out) < limit:
            line = f.readline()
            if not line or not line.endswith(b'\n'):
                break
            offset += len(line)
            out.append((offset, line))
    return out


def load_offset():
    try:
        with open(C.EXTRACT_OFFSET) as f:
            return int(json.load(f)['offset'])
    except (OSError, ValueError, KeyError):
        return 0


def save_offset(offset):
    tmp = C.EXTRACT_OFFSET + '.tmp'
    with open(tmp, 'w') as f:
        json.dump({'offset': offset, 'updated_utc': C.utcnow_iso()}, f)
    os.replace(tmp, C.EXTRACT_OFFSET)


def feed_body(raw_bytes):
    """Body of a feed item: the content:encoded (or description) of the stored item XML."""
    text = raw_bytes.decode('utf-8', 'replace')
    return X.clean_text(R.item_body(text))


def process_row(row, pool, usage_stats):
    """Return (text_row, pool) for one meta row, or (None, pool) when the row has nothing to extract."""
    source = row.get('source')
    lang = row.get('lang') or 'en'
    url = row.get('canonical_url') or row.get('url_final') or row.get('url_requested')
    base = {
        'source': source, 'lang': lang, 'use': row.get('use'), 'url': url,
        'url_requested': row.get('url_requested'), 'title': row.get('title'),
        'published_at_utc': row.get('published_at_utc'), 'published_source': row.get('published_source'),
        'day_pkt': row.get('day_pkt'), 'section': row.get('section'),
        'sha1_raw': row.get('sha1_raw'), 'noai_meta': row.get('noai_meta'),
        'fetched_at_utc': row.get('fetched_at_utc'), 'discovery': row.get('discovery'),
    }
    raw_path = row.get('raw_path')
    if not raw_path:
        return None, pool
    try:
        raw = read_raw(raw_path)
    except (OSError, EOFError, zlib.error) as exc:  # not there, cut short, or damaged
        usage_stats['read_error'] += 1
        log(f'CAN NOT READ {raw_path}: {exc}')
        return None, pool  # a line without a text would take the Article off the site, and its text may be there from before
    if row.get('feed_item'):
        body = feed_body(raw)
        extractor = 'feed_item'
        err = None
    else:
        html = decode_bytes(raw, row.get('content_type') or '')
        body, extractor, err = '', None, None
        try:
            res = pool.apply_async(_job, ((source, html, url),))
            body, extractor = res.get(timeout=EXTRACT_TIMEOUT_S)
        except mp.TimeoutError:
            err = 'timeout'
            pool.terminate()
            pool.join()
            pool = new_pool()
        except Exception as exc:  # extraction error counts only
            err = type(exc).__name__
    if err:
        kept, gate = '', 'error'
    else:
        kept, gate = apply_gates(source, lang, url, body)
    usage_stats[gate] += 1
    out = dict(base, body_text=kept, body_chars=len(kept), gate=gate, extract_error=err,
               extractor=extractor, arabic_ratio=X.arabic_ratio(kept) if kept else None,
               dateline=X.dateline(kept) if kept else None,
               body_sha1=hashlib.sha1(kept.encode('utf-8')).hexdigest() if kept else None)
    return out, pool


def main():
    C.ensure_dirs()
    usage = C.Usage()
    offset = load_offset()
    pool = new_pool()
    stats = Counter()
    log(f'START extract_worker offset={offset} extractor={TRAF_VERSION} stdlib_sources={sorted(STDLIB_SOURCES)}')
    last_report = time.time()
    while True:
        allowed, reason = C.guard(usage, 'poll')
        if not allowed:
            log(f'PAUSE extract reason={reason}')
            time.sleep(60)
            continue
        rows = read_new_rows(offset)
        if not rows:
            time.sleep(5)
        for end_off, line in rows:
            offset = end_off
            try:
                row = json.loads(line)
            except ValueError:
                stats['bad_json'] += 1
                continue
            if row.get('outcome') != 'stored':
                continue
            out, pool = process_row(row, pool, stats)
            if out is None:
                continue
            data = (json.dumps(out, ensure_ascii=False) + '\n').encode('utf-8')
            C.add_lines(C.TEXT, data)
            usage.add(len(data))
            stats['rows'] += 1
            allowed, reason = C.guard(usage, 'poll')
            if not allowed:
                break
        if rows:
            save_offset(offset)
        if time.time() - last_report > 600:
            log(f'PROGRESS offset={offset} counts={dict(stats)}')
            last_report = time.time()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log('FATAL extract_worker: ' + traceback.format_exc()[-1500:])
        time.sleep(60)
        raise
