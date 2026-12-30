#!/usr/bin/env python3
"""Correct the text of stored Articles after a change to the extraction or the gates.

Dawn pages are extracted again from their stored raw pages; other Sources only have the gates applied to
their stored text. A line is appended to the text file for each Article that is no longer usable, or, for
Dawn, whose text changes. The worker takes the last line of an address, and deletes an Article whose last
line has a gate other than "ok". Nothing is fetched. Prints counts and addresses, never article text.

With --titles it corrects headlines instead: one that is cut off, or in Latin letters where the Source writes in
another script, or that lacks the punctuation of the page's own, is taken again from the stored page. With --dates it
corrects the time of publication, from the stored page and what the listing said.

Without --write it only shows what it would do. With it, run only while the collector is stopped, and add --stopped
when it stopped less than 6 minutes ago:
  docker compose -f docker-compose.live.yml run --rm collector python tools/reextract.py --write pakistan_today

Reading many pages takes minutes. To stop the collector only for seconds, let --save=FILE keep the new lines while it
runs, and add them with --load=FILE --write. What the collector has changed in between is left as it is.
"""
import hashlib
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common as C  # noqa: E402
import extract as X  # noqa: E402
import extract_worker as E  # noqa: E402
from gates import apply_gates  # noqa: E402
from reopen_archive import running  # noqa: E402


def read(path, keys):
    with open(path, encoding='utf-8') as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get('source') in keys:
                yield r


def corrections(keys):
    """New lines for the Articles whose last line is no longer right."""
    last = {r['url']: r for r in read(C.TEXT, keys)}
    pages = {r['sha1_raw']: r for r in read(C.META, set(keys) & E.CONTAINER_SOURCES) if r.get('outcome') == 'stored'}
    pool, out = E.new_pool(), []
    for r in last.values():
        if r['source'] in E.CONTAINER_SOURCES:
            if r.get('sha1_raw') not in pages:
                continue
            new, pool = E.process_row(pages[r['sha1_raw']], pool, Counter())
            if new['gate'] == 'error' or (new['gate'], new['body_text']) == (r['gate'], r['body_text']):
                continue
            new['url'] = r['url']
        else:
            gate = apply_gates(r['source'], r['lang'], r['url'], r['body_text'])[1]
            if r['gate'] != 'ok' or gate == 'ok':
                continue
            new = dict(r, body_text='', body_chars=0, gate=gate, arabic_ratio=None, dateline=None, body_sha1=None)
        out.append(new)
    pool.terminate()
    return out


def doubtful(r):
    title = r.get('title') or ''
    return r['gate'] == 'ok' and (title.rstrip().endswith(('...', '\u2026')) or r['lang'] != 'en' and not X.arabic_ratio(title))


def titles(keys):
    """New lines for the Articles whose stored page has a better headline: for a doubtful one, or with its punctuation."""
    rows = {r['sha1_raw']: r for r in {r['url']: r for r in read(C.TEXT, keys)}.values() if r['gate'] == 'ok'}
    pages = {r['sha1_raw']: r for r in read(C.META, keys) if r.get('outcome') == 'stored' and r['sha1_raw'] in rows}
    out = []
    for sha1, r in rows.items():
        if sha1 not in pages or pages[sha1].get('feed_item'):
            continue
        html = E.decode_bytes(E.read_raw(pages[sha1]['raw_path']), pages[sha1].get('content_type') or '')
        page = X.PageParser()
        page.feed(html)
        page.close()
        new = dict(r, title=X.best_title(X.jsonld_article(html), page))
        if new['title'] != r['title'] and not doubtful(new) and (doubtful(r) or X.letters(new['title']) == X.letters(r['title'])):
            out.append(new)
    return out


def dates(keys):
    """New lines for the Articles whose stored page and listing give another time than the one we have."""
    rows = {r['sha1_raw']: r for r in {r['url']: r for r in read(C.TEXT, keys)}.values() if r['gate'] == 'ok'}
    pages = {r['sha1_raw']: r for r in read(C.META, keys) if r.get('outcome') == 'stored' and r['sha1_raw'] in rows}
    out = []
    for sha1, p in pages.items():
        if p.get('feed_item'):
            continue
        html = E.decode_bytes(E.read_raw(p['raw_path']), p.get('content_type') or '')
        page = X.PageParser()
        page.feed(html)
        page.close()
        listed = X.parse_dt(p.get('listing_raw'), X.UTC if p.get('listing_hint') == 'api' else X.PKT)
        _, source, dt = X.pick_published(p['url_requested'], X.jsonld_article(html), page, {
            'hint_source': p.get('listing_hint'), 'hint_utc': listed, 'hint_raw': p.get('listing_raw')})
        if dt and (at := dt.strftime('%Y-%m-%dT%H:%M:%SZ')) != rows[sha1]['published_at_utc']:
            out.append(dict(rows[sha1], published_at_utc=at, published_source=source, day_pkt=dt.astimezone(X.PKT).date().isoformat()))
    return out


def digests(keys):
    """{address: what its last line says}"""
    return {r['url']: hashlib.sha1(json.dumps(r, sort_keys=True).encode()).hexdigest() for r in read(C.TEXT, keys)}


def save(path, rows, was):
    with open(path, 'w', encoding='utf-8') as f:
        f.writelines(json.dumps({'was': was.get(r['url']), 'new': r}, ensure_ascii=False) + '\n' for r in rows)


def load(path):
    """The saved lines of the Articles whose last line is still the one that they correct."""
    with open(path, encoding='utf-8') as f:
        rows = [json.loads(line) for line in f]
    now = digests({r['new']['source'] for r in rows})
    return [r['new'] for r in rows if now.get(r['new']['url']) == r['was']]


def append(rows, usage):
    data = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows).encode('utf-8')
    C.add_lines(C.TEXT, data)
    usage.add(len(data))


def main(args):
    keys = [a for a in args if not a.startswith('--')]
    files = dict(a[2:].split('=', 1) for a in args if a.startswith(('--save=', '--load=')))
    if not keys and 'load' not in files:
        sys.exit(__doc__)
    if '--write' in args and '--stopped' not in args and running():
        sys.exit('The collector is running, or stopped less than 6 minutes ago. Stop it and try again.')
    if 'load' in files:
        rows = load(files['load'])
    else:
        was = digests(keys) if 'save' in files else None
        rows = (titles if '--titles' in args else dates if '--dates' in args else corrections)(keys)
        if 'save' in files:
            save(files['save'], rows, was)
    for r in rows:
        print(r['source'], r['gate'], r['body_chars'], r['published_at_utc'], r['url'])
    print(dict(Counter((r['source'], r['gate']) for r in rows)), 'appended' if '--write' in args else 'to append')
    if '--write' in args:
        append(rows, C.Usage())


if __name__ == '__main__':
    main(sys.argv[1:])
