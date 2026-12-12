"""Time the existing Jinja report and replay its yielded chunks separately."""

import argparse
from collections import deque
import gc
import hashlib
import itertools
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import timeit

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent / "compare.py"
MODES = ("baseline", "generator", "join", "both")


def replay(parts):
    for part in parts:
        yield part


def worker(packages, reverse, confirm=False):
    report = runpy.run_path(str(REPORT))
    if confirm:
        for case in report["REPEATS"]:
            report["REPEATS"][case] *= 3
        return report["worker"](packages, reverse)
    result = report["worker"](packages, reverse)
    _, render = report["make_workload"]()
    env = dict(zip(render.__code__.co_freevars, render.__closure__, strict=True))
    template = env["template"].cell_contents
    orders = env["orders"].cell_contents
    parts = tuple(template.root_render_func(template.new_context({"orders": orders})))
    assert "".join(parts) == render()
    assert "".join(replay(parts)) == render()

    # All consumers run in C. The replay generator yields existing objects, so
    # timing it excludes lookups, escaping, formatting and fragment allocation.
    cases = {
        "drain_tuple": (lambda: deque(iter(parts), maxlen=0), 2500),
        "drain_replay": (lambda: deque(replay(parts), maxlen=0), 1000),
        "join_tuple": (lambda: "".join(parts), 1500),
        "join_replay": (lambda: "".join(replay(parts)), 800),
    }
    for name in reversed(cases) if reverse else cases:
        fn, loops = cases[name]
        timer = timeit.Timer(fn)
        timer.timeit(30)
        gc.collect()
        result["us"][name] = timer.timeit(loops) * 1e6 / loops
    result["chunks"] = len(parts)
    result["types"] = {t.__name__: sum(type(p) is t for p in parts)
                       for t in {type(p) for p in parts}}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, required=True)
    parser.add_argument("--confirm", action="store_true",
                        help="repeat just the full report on baseline and combined builds")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("binaries", nargs="*", type=Path,
                        help="baseline, generator-only, join-only and combined")
    args = parser.parse_args()
    packages = args.packages.resolve()
    if args.worker:
        print(json.dumps(worker(packages, args.reverse, args.confirm)))
        return
    modes = ("baseline", "both") if args.confirm else MODES
    if len(args.binaries) != len(modes) or not args.out:
        parser.error("supply the requested binaries and --out")
    binaries = dict(zip(modes, args.binaries, strict=True))
    reference = json.loads((HERE.parent / "upstream-vs-36ff718.json").read_text())["common"]
    common = None
    blocks = []
    with tempfile.TemporaryDirectory() as empty:
        orders = list(itertools.permutations(modes))
        for i in range(24):
            order = orders[i % len(orders)]
            block = []
            env = {**os.environ, "PYTHONHASHSEED": str(i + 1), "PYTHONPATH": ""}
            for mode in (*order, *reversed(order)):
                cmd = [binaries[mode], "-P", "-S", "-B", "-X", "listcomp_range",
                       "-X", f"pycache_prefix={empty}", __file__, "--worker",
                       "--packages", packages]
                if args.confirm:
                    cmd.append("--confirm")
                if i // 2 % 2:
                    cmd.append("--reverse")
                result = json.loads(subprocess.check_output(cmd, env=env))
                block.append([mode, result.pop("us")])
                result.pop("python")
                if any(result[k] != v for k, v in reference.items()):
                    raise ValueError("report output or dependencies changed")
                if common is not None and result != common:
                    raise ValueError("report chunks changed")
                common = result
            blocks.append(block)
    data = {"common": common, "blocks": blocks, "executable_sha256": {
        m: hashlib.sha256(path.read_bytes()).hexdigest() for m, path in binaries.items()
    }}
    args.out.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
