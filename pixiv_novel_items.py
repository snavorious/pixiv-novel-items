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

The id-existence/frontier-detection logic itself lives in the sibling
[`pixiv-discovery`](https://github.com/snavorious/pixiv-discovery) package
(shared with `pixiv-ugoira-items`, which sweeps pixiv's separate, disjoint
illustration id space the exact same way) -- see that module's own
docstring for the real bug a naive single-probe binary search caused here
first (converged on id `229` as the "frontier" when real novel ids
already reach into the tens of millions -- novel id existence has real,
scattered gaps, e.g. id 230 and the whole 1,000,000-1,000,005 range don't
exist despite surrounding ids existing fine) and why that fix now lives in
one shared place instead of being duplicated across both id-space
seeders.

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

HERE = os.path.dirname(os.path.abspath(__file__))
DISCOVERY_DIR = os.path.join(HERE, os.pardir, "pixiv-discovery")
if os.path.isdir(DISCOVERY_DIR):
    sys.path.insert(0, DISCOVERY_DIR)
try:
    import pixivdiscovery
except ImportError:
    pixivdiscovery = None

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 pixiv-novel-items/0.1")
NOVEL_URL_FMT = "https://www.pixiv.net/ajax/novel/%d"


def novel_exists(novel_id, log=print):
    return pixivdiscovery.id_exists(NOVEL_URL_FMT, novel_id, UA, log=log)


def detect_frontier(log=print, margin=2_000_000, seed=1,
                    coarse_step=5_000_000, max_coarse_steps=200,
                    confirm_run=30):
    return pixivdiscovery.detect_frontier(
        NOVEL_URL_FMT, UA, log=log, margin=margin, seed=seed,
        coarse_step=coarse_step, max_coarse_steps=max_coarse_steps,
        confirm_run=confirm_run)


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

    if pixivdiscovery is None:
        print("error: could not import pixivdiscovery -- run from beside a "
              "checked-out pixiv-discovery, or set PYTHONPATH", file=sys.stderr)
        return 1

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
