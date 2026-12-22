"""Paired synthetic ranking benchmark. Does not read MovieLens or change GC settings."""

import argparse
import json
import math
import platform
import random
import statistics
import time
import tracemalloc

from backend.domains.media import Media, Provenance
from backend.domains.ranking import _rank_general, rank


def catalog(size):
    rng = random.Random(2202 + size)
    provenance = Provenance("prior-performance-v1")
    return tuple(
        Media(
            item_key=f"movie:synthetic:{i}", title=f"样本 {i}", provenance=provenance,
            quality_prior=rng.randrange(101) / 100, minutes=rng.choice((None, 80, 100, 135)),
            themes=("谜题",) if i % 4 == 0 else (),
            genres=("悬疑",) if i % 3 == 0 else ("剧情",),
            tags=("Café",) if i % 5 == 0 else ("雨",),
        )
        for i in range(size)
    )


def peak_bytes(fn, items, options):
    # Separate from timing. The prebuilt immutable catalog is outside the trace.
    tracemalloc.start()
    try:
        fn(items, **options)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def measure(items, options, repeats):
    functions = (_rank_general, rank)
    expected = _rank_general(items, **options)
    samples = [[], []]
    for iteration in range(repeats + 6):
        for index in ((0, 1) if iteration % 2 == 0 else (1, 0)):
            fn = functions[index]
            start = time.perf_counter_ns()
            result = fn(items, **options)
            elapsed = time.perf_counter_ns() - start
            if result != expected:
                raise AssertionError("ranking mismatch")
            del result
            if iteration >= 6:
                samples[index].append(elapsed / 1e6)
    rows = {}
    for name, fn, sample in zip(("original", "optimized"), functions, samples):
        sample.sort()
        rows[name] = {
            **{f"p{p}_ms": sample[math.ceil(p * repeats / 100) - 1] for p in (50, 95, 99)},
            "peak_bytes": statistics.median(peak_bytes(fn, items, options) for _ in range(3)),
        }
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=200)
    parser.add_argument("--sizes", type=int, nargs="+", default=[3, 1000, 10000, 50000])
    args = parser.parse_args()
    if args.repeats < 100 or min(args.sizes) < 1:
        parser.error("use at least 100 repeats and positive sizes")
    print(json.dumps({"python": platform.python_version(), "repeats": args.repeats,
                      "seed": 2202, "limit": 10}), flush=True)
    for size in args.sizes:
        items = catalog(size)
        for case, themes, maximum, excluded in (
            ("all", set(), None, set()),
            ("filtered", {"悬疑", " Cafe\u0301 "}, 120, {i.item_key for i in items[::19]}),
        ):
            options = dict(domain="movie", limit=10, themes=themes,
                           maximum=maximum, excluded=excluded)
            result = measure(items, options, args.repeats)
            print(json.dumps({"size": size, "case": case, **result}), flush=True)


if __name__ == "__main__":
    main()
