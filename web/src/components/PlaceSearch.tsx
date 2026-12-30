import { Fragment, useEffect, useId, useMemo, useState, type KeyboardEvent } from 'react';
import type { Area } from '../api-types.ts';
import { hasTehsils, type AreaTree } from '../areas.ts';
import { AreaLabel, Fill, useText } from '../i18n/Fill.tsx';
import { format, formatCount, isArabic, LANGUAGES, nameLang, ownName, plural, styleOf } from '../i18n/text.ts';
import { findAreas, isSearch, MOST_WORDS, searchIndex, wordsOf, type Suggestion } from '../search.ts';
import { findSubjects } from '../subjects.ts';
import type { Filters } from '../url-state.ts';

const MOST = 10;

/** The area whose page a suggestion opens. */
const leadingTo = ({ area, countedIn }: Pick<Suggestion, 'area' | 'countedIn'>) => (countedIn ?? area).id;

type Words = Pick<Filters, 'q' | 'subject'>;

/**
 * A combobox (WAI-ARIA pattern) over the Admin areas: type a name, pick a suggestion. After the areas come the Subjects that
 * have the words in their names, the search for what is typed in the headlines, which stays in the field while it is on, and the
 * Subjects that only have to do with it.
 * The empty field offers all Subjects, and has the name of the one that is chosen.
 */
export function PlaceSearch({ tree, q, subject, subjects, onSelect, onSearch }: {
  tree: AreaTree;
  /** The words searched in the headlines. */
  q: string | null;
  /** The chosen Subject, and those to offer. */
  subject: string | null;
  subjects: string[];
  onSelect: (id: string) => void;
  /** For either of them, or neither. */
  onSearch: (words: Words) => void;
}) {
  const { ui, t } = useText();
  const index = useMemo(() => searchIndex(tree), [tree]);
  const texts = useMemo(() => (hasTehsils(tree) ? t.search.withTehsils : t.search), [tree, t]);
  /** What the reader has typed, until it is chosen or left. */
  const [edited, setEdited] = useState<string | null>(null);
  useEffect(() => setEdited(null), [q, subject]);
  const [open, setOpen] = useState(false);
  /** -1 for none: Enter in the empty field chooses no Subject. */
  const [active, setActive] = useState(-1);
  const id = useId();

  const text = edited ?? (subject ? t.subjects[subject]! : (q ?? ''));
  const typed = subject && edited === null ? '' : text.trim(); // nobody typed the name of a Subject
  const { named, related } = useMemo(
    () => (text ? findSubjects(subjects, t.subjects, typed) : { named: subjects, related: [] }),
    [subjects, t, text, typed],
  );
  const matches = useMemo(() => findAreas(index, typed), [index, typed]);
  const shown = matches.slice(0, MOST);
  /** The number of the search in the headlines among the suggestions, and of the first Subject after it. */
  const headlines = shown.length + named.length;
  const firstRelated = headlines + (isSearch(typed) ? 1 : 0);
  const options = firstRelated + related.length;
  const expanded = open && options > 0;
  const rtl = LANGUAGES[ui].dir === 'rtl' || isArabic(text);
  /** In English and in the portal's language, or Urdu in the English one; first in the letters that are typed. */
  const namesFor = (area: Area) => {
    const english = { name: area.name, style: { lang: 'en', dir: 'ltr' } };
    const other =
      ui === 'en'
        ? { name: area.names?.ur, style: styleOf('ur') }
        : { name: ownName(ui, area), style: { lang: nameLang(ui, area) ?? ui, dir: 'rtl' } }; // in the font of the page
    return (rtl ? [other, english] : [english, other]).filter(({ name }) => name);
  };
  const optionId = (i: number) => `${id}-${i}`;

  useEffect(() => {
    if (expanded && active >= 0) document.getElementById(optionId(active))?.scrollIntoView({ block: 'nearest' });
  }, [expanded, active]);

  const choose = (area: string) => {
    setEdited(null);
    setOpen(false);
    onSelect(area);
  };
  const search = (words: Partial<Words>) => {
    if (words.subject) setEdited(null); // it may be the one that is chosen already
    setOpen(false);
    onSearch({ q: null, subject: null, ...words });
  };
  const clear = () => {
    setEdited('');
    if (q || subject) onSearch({ q: null, subject: null });
  };
  const offer = () => {
    if (text) return;
    setActive(-1);
    setOpen(true);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const down = event.key === 'ArrowDown';
      if (!expanded) {
        setOpen(true);
        setActive(down ? 0 : Math.max(options - 1, 0));
      } else if (!event.altKey) {
        setActive(down ? (active + 1) % options : (active > 0 ? active : options) - 1);
      } else if (!down) {
        setOpen(false);
      }
    } else if (event.key === 'Enter' && expanded) {
      event.preventDefault();
      const area = shown[active] && leadingTo(shown[active]);
      const chosen = named[active - shown.length] ?? related[active - firstRelated];
      if (area) choose(area);
      else if (chosen) search({ subject: chosen });
      else if (typed) search({ q: typed });
    } else if (event.key === 'Escape') {
      event.preventDefault(); // a search field would clear itself
      if (expanded) setOpen(false);
      else clear();
    }
  };

  let status = '';
  if (open && typed) {
    const all = matches.length;
    if (wordsOf(typed).length > MOST_WORDS) status = format(t.search.tooMany, { n: formatCount(MOST_WORDS) });
    else if (all === 0) status = texts.none;
    else if (all > MOST) status = format(t.search.first, { n: formatCount(MOST), all: formatCount(all) });
    else status = plural(t.search.found, all);
  }

  const subjectAt = (one: string, at: number) => (
    <li
      key={one}
      id={optionId(at)}
      className={text ? undefined : 'search-subject'}
      role="option"
      aria-selected={at === active}
      onMouseDown={(event) => event.preventDefault()}
      onMouseMove={() => setActive(at)}
      onClick={() => search({ subject: one })}
    >
      {text ? (
        <>
          <span className="search-names">{t.subjects[one]}</span> <span className="search-detail">{t.search.subject}</span>
        </>
      ) : (
        t.subjects[one]
      )}
    </li>
  );

  return (
    <div className="search">
      <label className="visually-hidden" htmlFor={`${id}-input`}>
        {texts.label}
      </label>
      <input
        id={`${id}-input`}
        type="search"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={expanded}
        aria-controls={`${id}-list`}
        aria-activedescendant={expanded && active >= 0 ? optionId(active) : undefined}
        autoComplete="off"
        spellCheck={false}
        dir={text ? 'auto' : undefined}
        placeholder={t.search.placeholder}
        maxLength={100}
        value={text}
        onChange={(event) => {
          const { value } = event.target;
          if (value) setEdited(value);
          else clear();
          setActive(value ? 0 : -1);
          setOpen(true);
        }}
        onKeyDown={onKeyDown}
        onFocus={(event) => {
          if (subject) event.target.select(); // it can only be replaced
          offer();
        }}
        onClick={offer} // it may have the focus already
        onBlur={() => {
          setOpen(false);
          if (q || subject) setEdited(null); // the field says what is searched
        }}
      />
      <div className="search-popup" hidden={!open || !(typed || named.length)}>
        {!text && named.length > 0 && (
          <p className="search-heading" aria-hidden="true">
            {t.search.subjects}
          </p>
        )}
        <ul id={`${id}-list`} role="listbox" aria-label={text ? t.search.results : t.search.subjects} hidden={!expanded}>
          {shown.map(({ area, parent, countedIn }, i) => (
            <li
              key={area.id}
              id={optionId(i)}
              role="option"
              aria-selected={i === active}
              dir={rtl ? 'rtl' : 'ltr'}
              // Keeps the focus in the field, whose blur would close the list before the click.
              onMouseDown={(event) => event.preventDefault()}
              onMouseMove={() => setActive(i)}
              onClick={() => choose(leadingTo({ area, countedIn }))}
            >
              <span className="search-names">
                {namesFor(area).map(({ name, style }, n) => (
                  <Fragment key={style.lang}>
                    {n > 0 && ' '}
                    <bdi {...style}>{name}</bdi>
                  </Fragment>
                ))}
              </span>{' '}
              <bdi className="search-detail" dir={LANGUAGES[ui].dir}>
                {countedIn ? (
                  <Fill text={t.search.pending} values={{ place: <AreaLabel area={area} />, parent: <AreaLabel area={countedIn} /> }} />
                ) : (
                  <Fill text={t.search.level[area.level]} values={{ parent: parent && <AreaLabel area={parent} /> }} />
                )}
              </bdi>
            </li>
          ))}
          {named.map((one, i) => subjectAt(one, shown.length + i))}
          {isSearch(typed) && (
            <li
              id={optionId(headlines)}
              className="search-headlines"
              role="option"
              aria-selected={active === headlines}
              onMouseDown={(event) => event.preventDefault()}
              onMouseMove={() => setActive(headlines)}
              onClick={() => search({ q: typed })}
            >
              <Fill text={t.search.headlines} values={{ q: typed }} />
            </li>
          )}
          {related.map((one, i) => subjectAt(one, firstRelated + i))}
        </ul>
        {(options === 0 || matches.length > MOST) && (
          <p className="search-note" aria-hidden="true">
            {status}
          </p>
        )}
      </div>
      <p className="visually-hidden" role="status">
        {status}
      </p>
    </div>
  );
}
