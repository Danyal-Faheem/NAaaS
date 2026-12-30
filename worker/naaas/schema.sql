-- Applied by the worker at the first start after a change to this file, so each statement must be safe to repeat.
create table if not exists meta (key text primary key, value jsonb not null);

create table if not exists sources (
  id text primary key,
  name text not null,
  lang text not null,
  last_collected_at timestamptz,
  state text not null default 'ok',
  note text
);
alter table sources drop constraint if exists sources_lang_check;
alter table sources add constraint sources_lang_check check (lang in ('en', 'ur', 'sd', 'ps', 'pnb', 'bal'));
alter table sources drop constraint if exists sources_state_check;
alter table sources add constraint sources_state_check
  check (state in ('ok', 'quiet', 'limited', 'unreachable', 'blocked', 'stopped', 'paused'));

-- The day from which we hold it properly. A feed's oldest Articles can be much older.
alter table sources add column if not exists first_day date;

-- Hours the collector ran on each day (Pakistan time) against the hours it could have run.
create table if not exists collection_days (day date primary key, hours int not null, possible int not null);

-- Days on which we hold few or none of a Source's Articles, for a cause we know. Counts there are too low.
create table if not exists missing_days (source text not null references sources(id), day date not null, primary key (source, day));

create table if not exists event_types (id text primary key, name text not null unique, position int not null unique);

-- Admin areas of one pinned Boundary version (levels 1 to 4).
create table if not exists areas (
  id text primary key,
  level int not null check (level between 1 and 4),
  name_en text not null,
  name_ur text,
  parent text references areas(id)
);
alter table areas add column if not exists names jsonb not null default '{}';  -- by language, the Urdu one among them
alter table areas add column if not exists counted boolean not null default true;  -- false: its news stays with the larger area
-- The rule in force, by news language: {"ur": {"which": "surest", "cutoff": 0.8, "tested": false}}. Null: not shown in any.
alter table areas add column if not exists shown jsonb;
-- An area that the map no longer has stays here, so that links to it go on to another one. Null: it is on the map.
alter table areas add column if not exists leads_to text references areas(id);

-- One row per Article with usable text. The text itself stays in the collector's file; we keep where to find it.
create table if not exists articles (
  id bigint generated always as identity primary key,
  url text not null unique,
  source text not null references sources(id),
  lang text not null,
  title text not null,
  published_at timestamptz not null,
  day date not null,                 -- Publication date, Pakistan time
  dateline text,
  discovery text not null,           -- poll or archive
  fetched_at timestamptz not null,
  text_sha1 text not null,
  text_offset bigint not null,
  text_length int not null
);
-- False when only the day is known: the Source gave no time, or one later than we fetched the Article.
alter table articles add column if not exists time_known boolean not null default true;
-- Articles with nearly the same text share an entry: one line in a list. Those of one Source in it are versions of one report, and
-- the newest is the one to show. Null: on its own.
alter table articles add column if not exists entry bigint;
alter table articles add column if not exists compared text;  -- version of the comparison that saw its present text. Null: compare it
-- All Articles that similar_pairs connects, also through others: the lowest id among them. Null: no pair. When one of them is of
-- a sensitive kind or not checked yet, no search finds any. An entry is stricter, so a copy can be in another entry.
alter table articles add column if not exists copy_group bigint;
create index if not exists articles_entry on articles (entry) where entry is not null;
create index if not exists articles_source on articles (source, fetched_at desc);
create index if not exists articles_source_day on articles (source, day);

-- Which Articles match which, so that entries can be worked out again when one arrives or changes.
create table if not exists similar_pairs (
  a bigint not null references articles(id) on delete cascade,
  b bigint not null references articles(id) on delete cascade,
  score real not null,
  primary key (a, b),
  check (a < b)
);
create index if not exists similar_pairs_b on similar_pairs (b);

-- Reports of one event, in English and Urdu, share a Story: a number far above any Article's, null when there is none. The worker
-- keeps it while its switch STORIES is on (stories.py), and nothing else uses these yet. A Story can be a minute behind a mark, so
-- whoever shows one looks at `held` and `copy_group` as well.
alter table articles add column if not exists story bigint;
-- How probable it is that two Articles report one event, from the cut-off for a match up. Stories are worked out from this alone.
-- Neither table refers to articles: a row that is left over tells the worker that its Article went.
create table if not exists story_pairs (a bigint not null, b bigint not null, score real not null, primary key (a, b), check (a < b));
create index if not exists story_pairs_b on story_pairs (b);
-- What each Article was when it was last compared for this. Where it differs from the Article, there is something to do.
create table if not exists story_seen (
  article_id bigint primary key,
  text text not null,                -- its text, headline and day
  made text not null,                -- the classifier and the run whose result it used
  entry bigint,
  free boolean not null              -- neither it nor a copy is sensitive or unchecked
);
create index if not exists story_seen_entry on story_seen (entry) where entry is not null;

-- Headlines that a model translated, for languages in which we found no Source. The Article stays as its publisher wrote it.
create table if not exists translations (
  article_id bigint not null references articles(id) on delete cascade,
  lang text not null,
  title text not null,
  title_md5 text not null,           -- the headline it was made from; if the Article's differs, it isn't shown
  primary key (article_id, lang)
);

create table if not exists runs (id text primary key, config jsonb not null, started_at timestamptz not null default now());

-- The current result for each Article. main_id and place_options are what the model said; shown_id is the area that they and
-- its own text lead to. Keeping both lets the display rule change without running the models again. The map counts it at
-- articles.shown_id: the same, or the district in place of a tehsil because of a copy (placement.settle).
create table if not exists extractions (
  article_id bigint primary key references articles(id) on delete cascade,
  run_id text not null references runs(id),
  text_sha1 text not null,
  main_id text not null,
  main_confidence real not null,
  place_options jsonb not null,      -- [[id, probability], ...]
  shown_id text not null,
  event_type text references event_types(id),   -- null: reports no event
  event_confidence real not null,
  event_options jsonb not null,      -- {event type id: probability}
  processed_at timestamptz not null default now()
);
-- With text_sha1, the exact input this result came from.
alter table extractions add column if not exists title_md5 text;
update extractions e set title_md5 = md5(a.title) from articles a where a.id = e.article_id and e.title_md5 is null;
alter table extractions alter column title_md5 set not null;
alter table extractions add column if not exists kind text;  -- report, opinion, preview and so on; null in older results
-- What the text itself says, for tehsils and for untested languages. No model works it out, so it can change on its own.
-- Null: not worked out, so the Article stays at its district.
alter table extractions add column if not exists named text;      -- the smallest area it names beyond doubt as its Main place
alter table extractions drop column if exists named_alone;  -- proof 2 needed it for a lower cut-off
alter table extractions add column if not exists held boolean;    -- what it reports keeps it out of tehsils
alter table extractions add column if not exists proof text;      -- version of the check that said what it names
alter table extractions add column if not exists words text;      -- version of the words that said whether it is held
-- Fingerprints of what each model read for its answer: its files and its exact input. Null in older results.
alter table extractions add column if not exists place_read text;
alter table extractions add column if not exists text_read text;
-- Whether that answer was worked out ahead of the worker and found in `answers`.
alter table extractions add column if not exists place_ahead boolean not null default false;
alter table extractions add column if not exists text_ahead boolean not null default false;
alter table extractions add column if not exists reach jsonb;     -- {"district", "province", "country", "none": probability}; null: the model doesn't say
alter table extractions alter column shown_id drop not null;  -- null: only listed, like Articles without a result
create index if not exists extractions_shown on extractions (shown_id);

-- What lists and counts need of an Article's result, copied onto the Article by a trigger. They then read one narrow
-- index; joining the two wide tables would take seconds over a year of news. `truncate` doesn't fire the trigger: to
-- process everything again, use `delete from extractions`.
alter table articles add column if not exists processed boolean not null default false;  -- it has a result, of whichever run
alter table articles add column if not exists run_id text;  -- the run of that result; null once its text or headline changed
alter table articles add column if not exists shown_id text;
alter table articles add column if not exists event_type text;
-- What its own words say, or true because it tells of a case whose reports are marked (cases.py). Null: not looked at yet as it is
-- now, so no search finds it.
alter table articles add column if not exists held boolean;
-- What a result says about being held, if it was made from the Article's present headline and text and with the present words.
create or replace function held_now(e extractions, a articles) returns boolean language sql stable as $$
  select case when e.text_sha1 = a.text_sha1 and e.title_md5 = md5(a.title)
               and e.words = (select value ->> a.lang from meta where key = 'words') then e.held end $$;
create or replace function copy_result() returns trigger language plpgsql as $$
begin
  if tg_op = 'DELETE' then
    update articles set processed = false, run_id = null, shown_id = null, event_type = null, held = null where id = old.article_id;
  else
    -- Compared in the update itself, which sees a text that changed while it waited for the row.
    update articles a set processed = true, shown_id = new.shown_id, event_type = new.event_type, held = held_now(new, a),
      run_id = case when a.text_sha1 = new.text_sha1 and md5(a.title) = new.title_md5 then new.run_id end
    where a.id = new.article_id
      and (a.processed, a.shown_id, a.event_type, a.held, a.run_id) is distinct from (true, new.shown_id, new.event_type, held_now(new, a),
           case when a.text_sha1 = new.text_sha1 and md5(a.title) = new.title_md5 then new.run_id end);
  end if;
  return null;
end $$;
create or replace trigger copy_result after insert or delete or update on extractions for each row execute function copy_result();
-- A new text or headline asks for a new result, and for another comparison with the other news. So does another time, which says
-- which version of a report is the newest.
create or replace function text_changed() returns trigger language plpgsql as $$
begin
  if (new.title, new.text_sha1) is distinct from (old.title, old.text_sha1) then
    new.run_id := null;
    new.held := null;
  end if;
  if (new.title, new.text_sha1, new.day, new.dateline, new.published_at, new.time_known)
     is distinct from (old.title, old.text_sha1, old.day, old.dateline, old.published_at, old.time_known)
     or old.compared = 'unreadable' and new.text_offset <> old.text_offset then
    new.compared := null;
  end if;
  return new;
end $$;
create or replace trigger text_changed before update of title, text_sha1, day, dateline, text_offset, published_at, time_known on articles
  for each row execute function text_changed();
update articles a set processed = true, shown_id = e.shown_id, event_type = e.event_type, held = held_now(e, a),
  run_id = case when a.text_sha1 = e.text_sha1 and md5(a.title) = e.title_md5 then e.run_id end
  from extractions e where e.article_id = a.id and not a.processed;
create index if not exists articles_in_order on articles (day desc, published_at desc, id desc)
  include (lang, source, entry, processed, run_id, shown_id, event_type, held, compared);
create index if not exists articles_shown on articles (shown_id, day) include (lang, source, event_type, entry)
  where shown_id is not null;
create index if not exists articles_held_groups on articles (copy_group) where copy_group is not null and held is not false;
create index if not exists articles_waiting on articles (id) where not processed and discovery <> 'archive';
drop index if exists articles_day, articles_listed, articles_held_entries;
-- An index answers on its own only for rows that a vacuum has seen, so one has to come by more often than usual.
alter table articles set (autovacuum_vacuum_scale_factor = 0.02, autovacuum_vacuum_insert_scale_factor = 0.02);

-- The words of a headline as the search compares them: no case, accents, diacritics or punctuation, one form for the
-- letters that keyboards write differently (those of web/src/search.ts, but ے stays apart from ی: لڑکے isn't لڑکی), Western
-- digits, and M-2 as M2. An apostrophe goes without a trace (Lahore's is lahores), but beside a letter of the Arabic script it
-- is a quotation mark, often without a space: لاہور’بارش are two words. The index holds what these functions said when a
-- headline was stored, so another rule needs another name and index. They name their schema because an index is built without
-- the usual search_path.
drop index if exists articles_words;  -- of fold_headline and headline_words, which an older worker makes again
create or replace function public.fold_title(t text) returns text language sql immutable parallel safe as $$
  select trim(regexp_replace(regexp_replace(translate(lower(regexp_replace(
      regexp_replace(normalize(t, nfkd), U&'(?<=[\0600-\06FF])[''\2018\2019]+|[''\2018\2019]+(?=[\0600-\06FF])', ' ', 'g'),
      U&'[\0300-\036F\0610-\061A\0640\064B-\065F\0670\06D6-\06ED\200B-\200F\202A-\202E\2060-\2069\FEFF''\2018\2019]', '', 'g')),
      U&'\064A\0649\06D0\06CD\06CE\0754\0643\06AA\06AB\0647\06BE\06C3\0629\06D5\06C6\06CF\06BA\06BB\06BC\0768\067C\067D\0689\068A\0693\0699\06F0\06F1\06F2\06F3\06F4\06F5\06F6\06F7\06F8\06F9\0660\0661\0662\0663\0664\0665\0666\0667\0668\0669',
      U&'\06CC\06CC\06CC\06CC\06CC\06CC\06A9\06A9\06AF\06C1\06C1\06C1\06C1\06C1\0648\0648\0646\0646\0646\0646\0679\0679\0688\0688\0691\069101234567890123456789'),
      '([a-z])-([0-9])', '\1\2', 'g'), '[^[:alnum:]]+', ' ', 'g')) $$;
-- Not in plain SQL, because the planner would look inside and take it for cheap: "fog" over a year then takes 0.8 s, not 0.03.
create or replace function public.title_words(t text) returns tsvector language plpgsql immutable parallel safe cost 5000 as $$
begin
  return array_to_tsvector(array_remove(string_to_array(left(public.fold_title(t), 500), ' '), ''));
end $$;
create index if not exists articles_title_words on articles using gin (public.title_words(title));

-- Every place the Article names, for "also mentioned". Never counted.
create table if not exists mentions (
  article_id bigint not null references articles(id) on delete cascade,
  place_id text not null,
  in_lead int not null,
  in_body int not null,
  primary key (article_id, place_id)
);
create index if not exists mentions_place_article on mentions (place_id, article_id);
drop index if exists mentions_place;

-- Which Articles tell of a named case (cases.py): every one with a result whose headline has the name, which is the two words
-- before "murder case" and the like in some headline.
create table if not exists case_reports (
  name text not null,
  article_id bigint not null references articles(id) on delete cascade,
  says_case boolean not null,        -- its headline is one of those
  primary key (name, article_id)
);
create index if not exists case_reports_article on case_reports (article_id);

create table if not exists feed (path text primary key, position bigint not null);
alter table feed add column if not exists tail text not null default '';

-- Articles the worker could not process. Each is tried again once a day, and when its text moves or the
-- models or code change.
create table if not exists failures (
  article_id bigint primary key references articles(id) on delete cascade,
  run_id text not null,
  text_offset bigint not null,
  error text not null,
  failed_at timestamptz not null default now()
);

-- What a model answered before the worker came to ask it, by the fingerprint of what it read (ahead.py). It refers to nothing
-- else, because it is filled for the next version of the worker while an older one runs.
create table if not exists answers (
  read text primary key,
  model text not null,               -- sha256 of the model's file
  logits real[] not null,            -- its raw answer, of which the worker makes the probabilities as it does with its own
  loaded_at timestamptz not null default now()
);
