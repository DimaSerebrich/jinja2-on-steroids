"""Measure attribute misses and the original 100-order report on two builds."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import timeit

HERE = Path(__file__).resolve().parent
REPORT = runpy.run_path(str(HERE.parent / "compare.py"))
LABELS = ("previous_fork", "fork")
# Microbenchmark timings are microseconds per 500 lookups.
LOOKUPS = 500


def worker(packages, reverse, repeat):
    if repeat:
        for name in REPORT["REPEATS"]:
            REPORT["REPEATS"][name] *= 3
    data = REPORT["worker"](packages, reverse)
    if not repeat:
        class Record:
            pass
        keys = ("id", "id", "customer", "paid", "cents") * 100
        miss = """\
for key in names:
    try:
        getattr(obj, key)
    except AttributeError:
        pass
"""
        cases = {
            "dict_miss": ({}, keys, miss),
            "heap_miss": (Record(), keys, miss),
            "dict_optional": ({}, keys, "for key in names: getattr(obj, key, None)"),
            "dict_hit": ({}, ("items",) * LOOKUPS, "for key in names: getattr(obj, key)"),
        }
        for case in reversed(cases) if reverse else cases:
            obj, names, statement = cases[case]
            timer = timeit.Timer(statement, globals={"obj": obj, "names": names})
            timer.timeit(20)
            data["us"][case] = timer.timeit(400) * 1e6 / 400
    return data


def main(worker_fn=worker, worker_script=__file__, description=__doc__):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--packages", required=True, type=Path)
    p.add_argument("--worker", action="store_true")
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--repeat", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("binaries", nargs="*", type=Path)
    args = p.parse_args()
    if args.worker:
        print(json.dumps(worker_fn(args.packages.resolve(), args.reverse, args.repeat)))
        return
    if not args.out or len(args.binaries) != 2:
        p.error("supply baseline and candidate executables and --out")
    bins = dict(zip(LABELS, args.binaries, strict=True))
    ref = json.loads((HERE.parent/"upstream-vs-36ff718.json").read_text())["common"]
    blocks = []
    with tempfile.TemporaryDirectory() as empty:
        for i in range(20):
            order = LABELS if i % 2 == 0 else LABELS[::-1]
            block = []
            for mode in (*order, *reversed(order)):
                cmd = [bins[mode], "-B", "-P", "-S", "-X", "listcomp_range",
                       "-X", f"pycache_prefix={empty}", worker_script, "--worker",
                       "--packages", args.packages]
                if args.repeat:
                    cmd.append("--repeat")
                if i // 2 % 2:
                    cmd.append("--reverse")
                env = {**os.environ, "PYTHONHASHSEED": str(i+1), "PYTHONPATH": ""}
                data = json.loads(subprocess.check_output(cmd, env=env))
                if any(data[key] != val for key, val in ref.items()):
                    raise ValueError("HTML output or dependencies changed")
                block.append({"build": mode, "us": data["us"]})
            blocks.append(block)
    result = {"common": ref, "repeat": args.repeat, "blocks": blocks,
              "executable_sha256": {m: hashlib.sha256(b.read_bytes()).hexdigest()
                                    for m, b in bins.items()}}
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    for case in blocks[0][0]["us"]:
        a,b,r,lo,hi = REPORT["summary"](blocks, case, LABELS[0])
        print(f"{case} {a:.2f} {b:.2f} {r-1:+.2%} [{lo-1:+.2%}, {hi-1:+.2%}]")


if __name__ == "__main__":
    main()
