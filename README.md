# pixiv-novel-items

The seeder half of a two-stage ArchiveTeam-style project for pixiv
novels. [`pixiv-novel-grab`](https://github.com/snavorious/pixiv-novel-grab)'s
`pipeline.py` is stage two: it consumes `novel:<id>` items a tracker
hands it. This is stage one.

## Discovery vector

pixiv novel ids are their own flat, sequential integer space, separate
from the illustration id space -- confirmed live via `/ajax/novel/<id>`,
which answers real content for ids up to the current frontier and
pixiv's own "not yet issued" signature (an `error: true` response with an
EMPTY `message`) immediately above it.

Unlike ugoira (a subtype mixed into the illustration id space), every
novel id this seeder emits is a real candidate for `pixiv-novel-grab` --
novels have no sub-type split the way illustrations/ugoira do.

## A real bug found, then fixed in shared code (not duplicated)

A first version of this seeder's frontier detection used a plain
single-probe binary search (exists below the frontier, doesn't above) and
converged on `229` as the "current ceiling" -- wrong by many orders of
magnitude; real novel ids reach into the tens of millions. Root cause,
confirmed live: novel id existence has real, scattered gaps (deleted or
cancelled novels) -- id `230` and the entire `1,000,000`-`1,000,005` range
return the "not yet issued" signature even though ids immediately on
either side of those gaps exist fine. A single unlucky probe landing in
one of these gaps makes a naive binary search stop there instead of at
the true frontier.

The fix (a run-confirmed coarse-to-fine search: a position is only
treated as "past the frontier" once an entire run of consecutive ids, not
just one, comes back not-yet-issued) now lives in the shared
[`pixiv-discovery`](https://github.com/snavorious/pixiv-discovery) package,
alongside `pixiv-ugoira-items` (which had the identical bug class
threatening its own, separately-written illustration-id frontier
detection -- the exact duplicated-fix cost that led to extracting this
into one shared place instead of two copies). Re-verified live through
this project's own thin wrapper: detected `29792893` as of 2026-12-03,
confirmed directly against the real site (id 29,792,474 exists, id
29,792,500 does not).

```
python3 pixiv_novel_items.py --survey
python3 pixiv_novel_items.py --out items.txt --state state.json --limit 5000
```

`--state` tracks the last sequentially-seeded id, so a re-run continues
from where it left off. `--order shuffle` exists for broad sampling
without committing to a full sequential sweep (does not advance the
resume mark, matching this warrior family's bowlroll-items/tieba-items
convention for the same reason).
