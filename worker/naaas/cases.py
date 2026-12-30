"""Reports on one named case share their mark. A report from the court often gives only the victim's name: nothing in its own
words tells what the case is about, and a search for the name would find it.

The name is the two words that stand before "murder case" and the like in a headline. Its reports are all headlines with these
two words side by side or written as one, whatever else they say."""
import re

# All words here are written as public.fold_title writes them, because it folds the headlines too.
KIND = (r"(?:murder|(?:honou?r )?killing|homicide|assassination|death|suicide|torture|abduction|kidnapping|acid attack|(?:gang ?)?rape"
        r"|(?:sexual |physical )?(?:abuse|assault|harassment)|قتل|موت|ہلاکت|تشدد|اغواء?|خود ?کشی|بدفعلی|ریپ|(?:اجتماعی |جنسی )?زیادتی"
        r"|(?:جنسی )?(?:ہراسانی|ہراسگی))")
CASE = r"(?:cases?|trial|probe|inquiry|investigation|کیس|مقدم[ہے])"
NAMED = re.compile(rf"(?<!\S)([^\W\d_]+ [^\W\d_]+)(?: ک[ےیا])? {KIND} {CASE}(?!\S)")
# What stands there without being a name, as in "four accused in murder case", "police register murder case" and "TikToker murder case".
# Most headlines on TikTokers are marked, so with one case more all of them would have been. The third part is of places: a case can go
# by the name of its town, whose other news has nothing to do with it.
NO_NAME = frozenset("""a after against amid an and are as at before by during for from her his in into is its near of on or over that the their this
 to under was with اور بعد بہی پر خلاف سے مبینہ مین نے والا والی والے وہ کا کر کرنے کو کی کے ہین ہے یہ
 police register registers registered launch launches launched court leader man woman women girl boy child children student tiktoker
 پولیس اہلکار کورٹ ہاییکورٹ لیڈر رہنما ٹاکر شخص خواتین عورت لڑکی لڑکے بچی بچے بچون طالبہ
 city town district village abad اباد پور پورہ گڑہ نگر شہر ضلع تحصیل گاون""".split()) | {"طالب علم"}  # Talib alone is a name


def bare(name):
    """A name as it is compared. "Farzi's" is "farzis" in a folded headline, so a last s never counts."""
    return re.sub(r"(?<=[a-z]{4})s$", "", name)


def as_one(name):
    """The name without its space, or None for one so short that it could be another word."""
    return bare(one) if len(one := name.replace(" ", "")) >= 7 else None


def is_name(two_words):
    first, second = two_words.split()
    return NO_NAME.isdisjoint((two_words, second)) and (first == "شہر" or first not in NO_NAME)  # "... city", but also Shehr Bano


def name_of(headline):
    """The name that a folded headline gives a case, or None."""
    return next((name for m in NAMED.finditer(headline) if is_name(name := bare(m[1]))), None)


def note(conn, articles):
    """Store which cases these Articles tell of, by the headlines they have now. The result of each must be stored already. A name
    that is new is looked for in the headlines of all Articles with a result."""
    if not articles:
        return
    conn.execute("delete from case_reports where article_id = any(%s)", (articles,))
    known = {name for name, in conn.execute("select distinct name from case_reports").fetchall()}
    headlines = dict(conn.execute("select id, public.fold_title(title) from articles where id = any(%s)", (articles,)).fetchall())
    new = {name_of(headline) for headline in headlines.values()} - known - {None}
    for name in new:  # an Article that another worker holds is left to that one
        first, last = name.split()
        one = f" | '{as_one(name)}' | '{as_one(name)}s'" if as_one(name) else ""
        headlines |= conn.execute("select a.id, public.fold_title(a.title) from articles a join extractions e on e.article_id = a.id "
                                  "where public.title_words(a.title) @@ %s::tsquery for key share of a skip locked",
                                  (f"'{first}' & ('{last}' | '{last}s'){one}",)).fetchall()
    names = {name: name for name in known | new} | {as_one(name): name for name in known | new if as_one(name)}
    found = [(name, article, name == name_of(headline)) for article, headline in headlines.items() for words in [headline.split()]
             for name in {names.get(bare(x)) for x in (*words, *map(" ".join, zip(words, words[1:])))} - {None}]
    if found:
        conn.execute("insert into case_reports (name, article_id, says_case) select * from unnest(%s::text[], %s::bigint[], %s::boolean[]) "
                     "on conflict do nothing", tuple(map(list, zip(*found))))


def forget(conn):
    """At the start: drop what an earlier version took for a name, and the marks that this gave. Returns whether there was any."""
    wrong = [name for name, in conn.execute("select distinct name from case_reports").fetchall() if not is_name(name)]
    if wrong:
        conn.execute("with gone as (delete from case_reports where name = any(%s) returning article_id) update articles a set held = held_now(e, a) "
                     "from extractions e where e.article_id = a.id and a.id in (select article_id from gone) and a.held is distinct from held_now(e, a)",
                     (wrong,))
    return bool(wrong)


# At least half of the reports within 30 days must be marked by their own words. The days keep a case apart from a later one that goes
# by the same two words. Two headlines have to speak of a case, or any two words that once stood there would be a name. Leaving out the
# other names first saves two thirds of the reading, after every claim. For that, a case that a corrected headline takes below two keeps
# the marks it gave.
SHARED = """
with reports as (
  select a.id, e.held as own, count(*) filter (where r.says_case) over near >= 2
    and 2 * count(*) filter (where e.held) over near >= count(e.held) over near as marked
  from (select name from case_reports where says_case group by name having count(*) >= 2) n join case_reports r using (name)
    join articles a on a.id = r.article_id join extractions e on e.article_id = a.id
  window near as (partition by r.name order by a.day range between interval '30 days' preceding and interval '30 days' following)
), wrong as (
  select a.id, w.held from (select id, own or bool_or(marked) as held from reports group by id, own) w join articles a using (id)
  where a.held is not null and a.held <> w.held for update of a skip locked
)
update articles a set held = wrong.held from wrong where a.id = wrong.id"""


def settle(conn):
    """Mark the reports of the cases that are marked, and free those of the others. Only what an Article's own words say counts for
    its case, never a mark that came from a case or a copy. So no mark spreads from one case to the next, and the order in which the
    reports arrive changes nothing. An Article whose text wasn't read with the present words stays unmarked and unfound."""
    conn.execute(SHARED)
