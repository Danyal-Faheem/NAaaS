"""Turn collected Article text into the exact input the models were trained on.

The dateline rules and the character cut are the ones used to build the training set. Changing any of them changes the
models' input, so retrain and re-measure before touching them. The other rules remove filler that today's pages add and
training text never had: a repeated headline, a "Published ..." line and comment-form text. Links to other stories stay: today's
models were trained with them, and without them they moved as many Articles to a worse place as to a better one.
"""
import html
import re

from .textnorm import fold_phrase

MAX_BODY_CHARS = 8000
MAX_TITLE_CHARS = 200  # some pages put a whole caption in the headline

# APP wire dateline: "CITY, Mon DD (APP):" at the start of the body
P_APP = re.compile(r"^[A-Z][A-Za-z .'\-]{1,40}, [A-Za-z]{3,9}\.? \d{1,2} \(APP\)\s*:\s*")
# City dateline "CAPS -" or "CAPS:" with up to three words before it
P_CAPS = re.compile(r"^(?:[A-Za-z][A-Za-z.'’-]*\s+){0,3}?([A-Z][A-Z .'’-]{2,30}?)\s*[-–—:]\s+")
# Urdu parenthetical opener: stripped only when the bracket names a reporter or desk
P_UR = re.compile(r"^[؀-ۿ\s]{1,40}?\s*\((?P<inner>[^()\n]{1,60})\)\s*[-—–:]?\s*")
UR_TAGS = ("نمائندہ", "نمائندے", "اسٹاف", "سٹاف", "رپورٹر", "ویب", "نامہ نگار", "بیورو", "ایجنسی", "خصوصی", "ڈیسک")
DAWN_FOOTER = re.compile(r"(?:^|\n)[ \t]*Published in Dawn\b[^\n]*\s*\Z")
BOL_DATE_LINE = re.compile(r"^\s*[0-9]{1,2}\s+[A-Za-z][A-Za-z.,]*(\s+[A-Za-z][A-Za-z.,]*){0,3}\s*$")
GEO_DATE_LINE = re.compile(r"^\s*[A-Za-z][A-Za-z .]*\s+[A-Za-z]+\s+[0-9]{1,2},\s*[0-9]{4}\s*$")
TITLE_FILLER = re.compile(r"^روزنامہ دنیا\s*:-\s*[^:]*:-\s*|\s+[-|]\s+(?:Daily Ausaf|Dawn News)$")
TAIL_FILLER = re.compile(r"^(?:Comments / رائے دیں|Comments|\d+ Comments?|No comments yet\..*|Share your thoughts\..*)$")
# "Also Read: <headline of another story>", on a line of its own. A long line goes on with the story, so it stays.
LINK = re.compile(r"^[^\w\n]*(?:a+l?so (?:read|see|watch)|read (?:also|more|next)|related(?: news| stor(?:y|ies)| articles?)?"
                  r"|(?:یہ|اسے|انہیں|خبر) بھی (?:ضرور )?(?:پڑھیں|پڑھیے|پڑھئے|پڑھیئے|پڑھے|دیکھیں|دیکھیے)"
                  r"|مزید (?:پڑھیں|پڑھیے|پڑھئے|پڑھیئے|دیکھیں)|متعلقہ خبر(?:یں)?)\s*[:;|؛۔-]", re.I)
MAX_LINK_CHARS = 200
# Chitral Express closes a page with the headlines of its latest stories.
NEXT_STORIES = re.compile(r"\n\s*Read Next\s*\n(?=\s*\d{1,2}/\d{1,2}/\d{4}).*\Z", re.S)


def clean_title(title):
    title = " ".join(TITLE_FILLER.sub("", html.unescape(title or "").strip()).split())
    if len(title) > MAX_TITLE_CHARS:
        title = title[:MAX_TITLE_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return title


def drop_tail_filler(body):
    lines = body.rstrip().split("\n")
    while len(lines) > 1 and TAIL_FILLER.match(lines[-1].strip()):
        lines.pop()
    return "\n".join(lines)


def drop_links(body):
    """Without the lines that only lead to another story: their places and words belong to that one. For what words alone decide,
    and for the texts of the next training."""
    body = NEXT_STORIES.sub("", body)
    lines = [line for line in body.split("\n") if len(line) > MAX_LINK_CHARS or not LINK.match(line)]
    return "\n".join(lines) if any(line.strip() for line in lines) else body


def drop_repeated_title(title, body):
    first, _, rest = body.lstrip().partition("\n")
    if rest.strip() and title.strip() and fold_phrase(first) == fold_phrase(title):
        return rest
    return body


def strip_dateline(body, dateline):
    b = body.lstrip()
    # The whole APP prefix goes first: the dateline field holds only the city, so stripping the field alone
    # would leave ", Mon DD (APP):" behind.
    m = P_APP.match(b)
    if m:
        b = b[m.end():]
    d = (dateline or "").strip()
    if d and b.startswith(d):
        b = re.sub(r"^[\s,:،\-–—]+", "", b[len(d):])
    m = P_CAPS.match(b)
    if m and len(re.sub(r"[^A-Z]", "", m.group(1))) >= 4:
        b = b[m.end():]
    m = P_UR.match(b)
    if m and any(t in m.group("inner") for t in UR_TAGS):
        b = b[m.end():]
    return b.lstrip()


def truncate(body):
    if len(body) <= MAX_BODY_CHARS:
        return body
    cut = body[:MAX_BODY_CHARS]
    space = cut.rfind(" ")
    if space > MAX_BODY_CHARS - 300:
        cut = cut[:space]
    return cut.rstrip()


def drop_date_line(source, body):
    first, _, rest = body.partition("\n")
    if source == "bol" and len(first) <= 60 and BOL_DATE_LINE.match(first):
        return rest.lstrip()
    if source == "geo" and len(first) <= 80 and GEO_DATE_LINE.match(first):
        return rest.lstrip()
    return body


def read(source, title, body, dateline=None, links=True):
    """(title, body, cut_off): the first two as the models expect them, and what stood before that body, such as the dateline.
    links=False leaves out the links to other stories, which no model has learned to do without yet."""
    title = (title or "").strip()
    whole = drop_tail_filler(body or "")
    if not links:
        whole = drop_links(whole)
    body = drop_date_line(source, drop_repeated_title(title, whole))
    if source == "dawn":
        body = DAWN_FOOTER.sub("", body).rstrip()
    body = truncate(strip_dateline(body, dateline))
    return title, body, whole[:whole.index(body)]


def model_input(source, title, body, dateline=None):
    """(title, body) as the models expect them."""
    return read(source, title, body, dateline)[:2]
