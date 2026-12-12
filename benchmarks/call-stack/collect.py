"""Collect profiles, observed call paths and the compiled root of the order report."""

import argparse
from collections import Counter
import cProfile
import dis
import hashlib
import inspect
import io
import json
from pathlib import Path
import pstats
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent
CASES = {"render": 200, "compile-render": 50}


def path_name(filename):
    for marker in ("/benchmarks/", "/jinja2/", "/markupsafe/", "/Lib/"):
        if marker in filename:
            return marker.strip("/") + "/" + filename.split(marker, 1)[1]
    return Path(filename).name


def profile(fn, count):
    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(count):
        fn()
    profiler.disable()
    stats = pstats.Stats(profiler)
    def label(key):
        file, line, name = key
        name = re.sub(r" at 0x[0-9a-fA-F]+", "", name)
        return f"{path_name(file)}:{line} {name}"
    rows = []
    for key, (primitive, calls, own, cumulative, parents) in stats.stats.items():
        rows.append(dict(function=label(key), calls=calls, primitive=primitive,
                         self_ms=own * 1000, cumulative_ms=cumulative * 1000,
                         callers=[dict(function=label(k), calls=v[1],
                                       self_ms=v[2]*1000, cumulative_ms=v[3]*1000)
                                  for k, v in parents.items()]))
    return dict(pages=count, total_ms=stats.total_tt*1000,
                functions=sorted(rows, key=lambda row: -row["self_ms"]))


def call_paths(fn):
    paths = Counter()
    stack = []
    def hook(frame, event, arg):
        if event == "call":
            code = frame.f_code
            name = f"{path_name(code.co_filename)}:{code.co_firstlineno} {code.co_qualname}"
        elif event == "c_call":
            name = f"{arg.__module__ or ''}.{arg.__qualname__}".lstrip(".")
            if name == "sys.setprofile":
                return
        elif event in ("return", "c_return", "c_exception"):
            stack.pop()
            return
        else:
            return
        stack.append(name)
        paths[tuple(stack)] += 1
    sys.setprofile(hook)
    try:
        fn()
    finally:
        sys.setprofile(None)
    assert not stack
    return "\n".join(f"{'  ' * (len(path)-1)}{path[-1]}  [{paths[path]}]"
                     for path in sorted(paths)) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample-loop", choices=CASES)
    args = parser.parse_args()
    sys.path.insert(0, str(args.packages.resolve()))
    report = runpy.run_path(str(REPORT/"compare.py"))
    compile_page, render = report["make_workload"]()
    jobs = {"render": render, "compile-render": compile_page}
    ref = json.loads((REPORT/"upstream-vs-36ff718.json").read_text())["common"]
    assert all(hashlib.sha256(f().encode()).hexdigest() == ref["html_sha256"] for f in jobs.values())
    if args.sample_loop:
        fn = jobs[args.sample_loop]
        for _ in range(25):
            fn()
        print("ready", flush=True)
        while True:
            fn()
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    for _ in range(30):
        render()
    template = inspect.getclosurevars(render).nonlocals["template"]
    source = (REPORT/"orders.html").read_text()
    (out/"generated-root.txt").write_text(template.environment.compile(source, raw=True))
    listing = io.StringIO()
    dis.dis(template.root_render_func, adaptive=True, file=listing)
    (out/"bytecode.txt").write_text(listing.getvalue())
    for case, fn in jobs.items():
        for _ in range(10):
            fn()
        (out/(case+"-profile.json")).write_text(json.dumps(profile(fn, CASES[case]), indent=2)+"\n")
        (out/(case+"-paths.txt")).write_text(call_paths(fn))



if __name__ == "__main__":
    main()
