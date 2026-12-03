#!/usr/bin/env python3
"""pixiv_novel_items.py - the seeder half of a two-stage ArchiveTeam
project.

`pixiv-novel-grab`'s `pipeline.py` is stage two: it consumes `novel:<id>`
items a tracker hands it. This is stage one.

Discovery vector: pixiv novel ids are their own flat, sequential integer
space, separate from the illustration id space -- confirmed live:
`/ajax/novel/<id>` answers real content for ids up to the current
frontier and pixiv's own "not yet issued" signature (`error: true` with
an EMPTY `message`) immediately above it, the same shape
pixiv-ugoira-items' sibling seeder found for illustration ids.

Frontier detection: a real bug surfaced during development and is fixed
here (and in pixiv-ugoira-items' sibling implementation) -- novel ids are
NOT densely populated the way a naive "exists below the frontier, doesn't
above" binary search assumes. Confirmed live: id 230 and the whole
1,000,000-1,000,005 range return pixiv's own "not yet issued" signature
even though id 1000 and id 1,000,010 both exist -- real, scattered gaps
(deleted/cancelled novels) wide enough to fool a single-probe binary
search into stopping at a gap instead of the true frontier, which is what
an early version of this script actually did (converged on `229` as the
"frontier" when real novel ids already reach into the tens of millions).
Fixed with `_exists_confirmed`: any position is only treated as "past the
frontier" if an entire RUN of consecutive ids (default 30) all come back
not-yet-issued, which the real, much narrower gaps found during testing
(at most ~100 ids wide) don't survive. A coarse step scan first narrows
to the 5-million-wide window containing the true transition, then a
binary search within that window using the same run-confirmed check
narrows further, before the usual safety margin is added on top.

Unlike ugoira (a subtype mixed into the illustration id space), EVERY
novel id this seeder emits is a real candidate for `pixiv-novel-grab` --
there is no equivalent "not applicable" filtering question here, since
novels have no sub-type split the way illustrations/ugoira do.

Examples:
  python3 pixiv_novel_items.py --survey
  python3 pixiv_novel_items.py --out items.txt --state state.json --limit 5000
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 pixiv-novel-items/0.1")
NOVEL_URL_FMT = "https://www.pixiv.net/ajax/novel/%d"


def fetch(url, retries=4, log=print):
    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Referer": "https://www.pixiv.net/"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except Exception as exc:
            last_exc = exc
            log("retrying %s after %s" % (url, exc))
            time.sleep(2.0 * (attempt + 1))
    raise last_exc


def novel_exists(novel_id, log=print):
    """True if pixiv currently has SOME response for this id (exists or
    was deleted -- either way the id has been issued), False only for the
    "never issued yet" signature (`error: true`, empty `message`)."""
    status, body = fetch(NOVEL_URL_FMT % novel_id, log=log)
    if status != 200:
        return False
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return False
    if not data.get("error"):
        return True
    return bool(data.get("message"))


def _exists_confirmed(exists_fn, start_id, run, log=print):
    """True if ANY id in [start_id, start_id+run) exists -- the id space
    around here is still "issued", a local gap notwithstanding. False only
    if the ENTIRE run comes back not-yet-issued, treated as genuinely past
    the frontier. See module docstring for why a single-probe check isn't
    reliable here."""
    return any(exists_fn(start_id + i, log=log) for i in range(run))


def detect_frontier(log=print, margin=2_000_000, seed=1,
                    coarse_step=5_000_000, max_coarse_steps=200,
                    confirm_run=30):
    """Coarse step scan, then a run-confirmed binary search within the
    5-million-wide window that scan finds, for the current novel id
    ceiling (see module docstring)."""
    if not novel_exists(seed, log=log):
        raise RuntimeError("seed id %d does not exist; cannot detect frontier" % seed)
    lo = seed
    hi = None
    pos = seed
    for _ in range(max_coarse_steps):
        pos += coarse_step
        if _exists_confirmed(novel_exists, pos, confirm_run, log=log):
            lo = pos
        else:
            hi = pos
            break
    else:
        raise RuntimeError("frontier not found after %d coarse steps of %d "
                           "from seed %d" % (max_coarse_steps, coarse_step, seed))

    while hi - lo > confirm_run:
        mid = (lo + hi) // 2
        if _exists_confirmed(novel_exists, mid, confirm_run, log=log):
            lo = mid
        else:
            hi = mid

    frontier = lo + margin
    log("detected novel id frontier: last-confirmed-active-window %d "
       "(+%d margin) = %d" % (lo, margin, frontier))
    return frontier


def load_state(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    else:
        state = {}
    state.setdefault("last_id", 0)
    return state


def save_state(path, state):
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="append novel:<id> lines here")
    ap.add_argument("--state", help="JSON file tracking the last id seeded, "
                    "so a re-run continues instead of starting over")
    ap.add_argument("--start", type=int, help="first id (default: resume "
                    "from --state, or 1)")
    ap.add_argument("--end", type=int, help="last id, inclusive (default: "
                    "auto-detect the current frontier)")
    ap.add_argument("--limit", type=int, default=10000,
                    help="stop after this many ids (default: 10000)")
    ap.add_argument("--order", choices=["index", "shuffle"], default="index")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--survey", action="store_true",
                    help="report the detected frontier and a live existence "
                    "density sample, write nothing")
    ap.add_argument("--survey-sample-size", type=int, default=30)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    log = (lambda *a: None) if args.quiet else (lambda m: print(m, file=sys.stderr))

    state = load_state(args.state)
    start = args.start if args.start is not None else state["last_id"] + 1
    end = args.end if args.end is not None else detect_frontier(log=log)

    if args.survey:
        rng = random.Random(0)
        sample = rng.sample(range(1, end), min(args.survey_sample_size, end - 1))
        existing = 0
        for nid in sample:
            if novel_exists(nid, log=log):
                existing += 1
            time.sleep(0.2)
        density = existing / len(sample)
        print("id range [1, %d]: %d/%d sampled exist (%.1f%% density) "
              "-> estimated ~%.2e real novels"
              % (end, existing, len(sample), density * 100, density * end))
        return 0

    ids = list(range(start, end + 1))
    if args.order == "shuffle":
        random.Random(args.seed).shuffle(ids)
    ids = ids[:args.limit]

    if not ids:
        log("nothing to seed: id range [%d, %d] is empty" % (start, end))
        return 0

    if args.out:
        with open(args.out, "a", encoding="utf-8") as fh:
            for i in ids:
                fh.write("novel:%d\n" % i)
    else:
        for i in ids:
            print("novel:%d" % i)

    if args.order == "index":
        state["last_id"] = max(ids)
        save_state(args.state, state)

    log("seeded %d id(s): novel:%d .. novel:%d"
       % (len(ids), min(ids), max(ids)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
