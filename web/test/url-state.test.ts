import { describe, expect, it, vi } from 'vitest';
import { ALL, NO_EVENT, only } from '../src/choice.ts';
import { clearFilters, EMPTY_STATE, hasFilters, knownOnly, NO_FILTERS, parseSearch, queryOf, toParams, toSearch, type Query, type ViewState } from '../src/url-state.ts';
import { meta } from './fixtures.ts';

const full = {
  ui: 'ur',
  from: '2026-12-20',
  to: '2026-12-28',
  events: { only: true, ids: ['crime', 'courts-and-accountability'] },
  sources: { only: false, ids: ['dawn', 'independent_urdu'] },
  q: 'load shedding',
  subject: 'power_gas',
  days: null,
  level: null,
  lang: 'ur',
  area: 'PAK.004.005',
} satisfies ViewState;
const { ui: _, ...query } = full;
const everything: Query = { ...NO_FILTERS, lang: null, area: null };

describe('address parsing and serialising', () => {
  it('round-trips every filter and the area', () => {
    expect(parseSearch(toSearch(full))).toEqual(full);
  });

  it('writes the portal language first, and reads only known ones', () => {
    expect(toSearch(full)).toMatch(/^\?ui=ur&from=/);
    expect(parseSearch('?ui=ur&lang=all')).toMatchObject({ ui: 'ur', lang: 'all' });
    expect(parseSearch('?ui=fr').ui).toBeNull();
  });

  it('writes nothing for the default view', () => {
    expect(toSearch(EMPTY_STATE)).toBe('');
    expect(parseSearch('')).toEqual(EMPTY_STATE);
  });

  it('uses the API parameter names, repeating the multi-valued ones', () => {
    expect(toParams(query).toString()).toBe(
      'from=2026-12-20&to=2026-12-28&event=crime&event=courts-and-accountability&not_source=dawn&not_source=independent_urdu&q=load+shedding&subject=power_gas&lang=ur&area=PAK.004.005',
    );
  });

  it('adds a cursor to a request without it becoming part of the state', () => {
    const query = toParams(everything, { cursor: 'a+b/=' }).toString();
    expect(new URLSearchParams(query).get('cursor')).toBe('a+b/=');
    expect(parseSearch(`?${query}`)).toEqual(EMPTY_STATE);
  });

  it('has a range that moves on with the news, of 7 days where it names none', () => {
    const asked = (search: string) => toParams(queryOf(parseSearch(search), 'all', meta)).toString();
    expect(meta.last_day).toBe('2026-12-28');
    expect(['', '?days=7', '?days=2', '?days=all'].map(asked)).toEqual(['from=2026-12-22', 'from=2026-12-22', 'from=2026-12-27', '']);
    expect(toSearch(parseSearch('?days=2&event=crime'))).toBe('?days=2&event=crime');
    expect(parseSearch('?days=30').days).toBeNull();
    // Dates of its own take its place.
    expect(asked('?days=2&to=2026-12-20')).toBe('to=2026-12-20');
    expect(parseSearch('?days=2&from=2026-12-20').days).toBeNull();
  });

  it('drops a search that the API would refuse', () => {
    const q = (text: string) => parseSearch(`?q=${encodeURIComponent(text)}`).q;
    for (const text of ['fog', 'M-2', '5.2', 'شدید دھند', 'one two three four five six', "Pakistan's"]) expect(q(text), text).toBe(text);
    for (const text of ['', ' ', 'a', '-', "'", '\u200f', 'one two three four five six seven', 'x'.repeat(101)]) expect(q(text), text).toBeNull();
    expect(q(' fog ')).toBe('fog');
  });

  it('keeps a Subject that the API has and the page has a name for, in place of a word', () => {
    const known = (search: string, of = meta) => toSearch(knownOnly(parseSearch(search), of));
    expect(known('?q=fog&subject=roads')).toBe('?subject=roads');
    expect(known('?q=fog&subject=nope')).toBe('?q=fog');
    expect(known('?q=fog&subject=new', { ...meta, subjects: [{ id: 'new', languages: ['en'] }] })).toBe('?q=fog');
    expect(known('?subject=roads', { ...meta, subjects: undefined })).toBe(''); // an older API
    expect(hasFilters(parseSearch('?subject=roads'))).toBe(true);
    expect(toSearch(clearFilters(parseSearch('?subject=roads&days=all')))).toBe('?days=all');
  });

  it('does not follow an Article dated in the future', () => {
    vi.setSystemTime('2026-12-28T19:30:00Z'); // the 29th in Pakistan
    expect(queryOf(EMPTY_STATE, 'all', { ...meta, last_day: '2027-03-01' }).from).toBe('2026-12-23');
    vi.useRealTimers();
  });

  it('goes back to the usual range with its filters cleared, but not from all days', () => {
    const cleared = (search: string) => toSearch(clearFilters(parseSearch(search)));
    expect(['?days=2', '?from=2026-12-20&event=crime', '?days=all&source=geo&lang=ur'].map(cleared)).toEqual(['', '', '?days=all&lang=ur']);
    expect(['', '?days=7', '?days=all', '?days=2'].map((search) => hasFilters(parseSearch(search)))).toEqual([false, false, false, true]);
  });

  it('drops malformed values', () => {
    const state = parseSearch('?from=2026-13-40&to=0002-12-01&lang=EN%2B&event=&event=crime&event=crime&area=');
    expect(state).toEqual({ ...EMPTY_STATE, events: only('crime') });
  });

  it('reads an address from before there was a box for Articles without an event', () => {
    const events = (search: string) => parseSearch(search).events;
    expect(events('?events_only=true')).toEqual({ only: false, ids: [NO_EVENT] });
    expect(events('?events_only=true&not_event=crime&not_event=NO_EVENT')).toEqual({ only: false, ids: ['crime', NO_EVENT] });
    expect(events('?events_only=true&event=crime')).toEqual(only('crime'));
    expect(toSearch(parseSearch('?events_only=true'))).toBe('?not_event=NO_EVENT');
  });

  it('drops values the API would refuse', () => {
    const state = knownOnly(parseSearch('?event=nope&event=crime&source=nope&area=PAK.999'), meta);
    expect(state).toEqual({ ...EMPTY_STATE, events: only('crime'), sources: ALL }); // or an old link would open an empty page
    const left = knownOnly(parseSearch('?event=NO_EVENT&not_source=nope&not_source=dawn'), meta);
    expect(left).toMatchObject({ events: only(NO_EVENT), sources: { only: false, ids: ['dawn'] } });
    expect(knownOnly(parseSearch('?area=UNPLACED'), meta).area).toBe('UNPLACED');
  });

  it('knows the news languages that the API lists, or the first two where it lists none', () => {
    const lang = (search: string, of = meta) => knownOnly(parseSearch(search), of).lang;
    const { languages: _, ...older } = meta;
    expect(['en', 'sd', 'fr', 'all'].map((id) => lang(`?lang=${id}`))).toEqual(['en', 'sd', null, 'all']);
    expect(['ur', 'sd', 'all'].map((id) => lang(`?lang=${id}`, older))).toEqual(['ur', null, 'all']);
  });
});
