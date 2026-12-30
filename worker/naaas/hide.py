"""Switch a level off by hand, or on again, in the running worker. Off takes the smaller levels with it.

python -m naaas.hide                      what is switched off
python -m naaas.hide ur 4 [PAK.004]       no Urdu tehsils, everywhere or in one area; "all" for every language
python -m naaas.hide --undo ur 4 [PAK.004]
python -m naaas.hide sd area              no areas from the looser rule in Sindhi (looser.py); "country" for Pakistan as a whole
"""
import argparse
import os

import psycopg

from . import run


LOOSER = ("area", "country")


def main(conn, args=None):
    ask = argparse.ArgumentParser(prog="python -m naaas.hide")
    ask.add_argument("--undo", action="store_true")
    ask.add_argument("lang", nargs="?")
    ask.add_argument("level", nargs="?", choices=("1", "2", "3", "4", *LOOSER))
    ask.add_argument("area", nargs="?")
    got = ask.parse_args(args)
    units, runs, hidden, looser = run.areas_of(conn), run.setting(conn, "runs", {}), run.setting(conn, "hidden", []), run.setting(conn, "looser_off", [])
    if got.lang:
        if got.lang not in (*runs, "all") or got.level is None or got.area and (got.area not in units or got.level in LOOSER):
            ask.error(f"languages: {', '.join(runs)}, all; levels: 1 to 4, or area or country for the looser rule; area: an id such as PAK.004")
        one, before = ([got.lang, got.level], looser) if got.level in LOOSER else ([got.lang, int(got.level), got.area], hidden)
        if got.undo and one not in before:
            ask.error("that isn't switched off")
        after = [h for h in before if h != one] + [one] * (not got.undo)
        hidden, looser = (hidden, after) if got.level in LOOSER else (after, looser)
        with conn.transaction():
            run.keep(conn, "looser_off", looser)
            moved = run.switch(conn, units, runs, hidden)
        print(moved, "Articles moved")
    print("switched off by hand:", "; ".join(" ".join(str(x) for x in h if x) for h in hidden + looser) or "nothing")


if __name__ == "__main__":
    main(psycopg.connect(os.environ["DATABASE_URL"], autocommit=True))
